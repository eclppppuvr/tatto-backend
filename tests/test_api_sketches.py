"""POST /v1/sketches/extract, GET /v1/sketches/{id}, история в /v1/users/me/sketches.
Хранилище, очередь и MongoDB подменены in-memory. Нужны зависимости из requirements-dev.txt."""
import unittest
from datetime import datetime, timezone
from uuid import UUID

try:
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.pool import StaticPool
    import bcrypt  # noqa: F401
    import multipart  # noqa: F401  (python-multipart)
    HAVE_DEPS = True
except ImportError:
    HAVE_DEPS = False

if HAVE_DEPS:
    from app.config import Settings
    from app.db.models import Base
    from app.db.repos import SqlJobRepo
    from app.domain.entities import JobStatus, JobType, Sketch
    from app.main import create_app
    from app.services.job_inputs import decode_extract_input
    from app.services.uploads import MAX_UPLOAD_BYTES
    from app.storage import InMemoryStorage, UnconfiguredStorage
    from tests.fakes import FakeSketchStore, RecordingDispatcher

PASSWORD = "securePass123"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
SID = "sk_" + "a" * 24
NOW = datetime(2026, 11, 25, 10, 0, tzinfo=timezone.utc)


@unittest.skipUnless(HAVE_DEPS, "не установлены зависимости из requirements-dev.txt")
class SketchApiTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        self.app = create_app(Settings(db_url="sqlite://", jwt_secret="s" * 32, bcrypt_rounds=4), engine)
        self.storage, self.store, self.dispatcher = InMemoryStorage(), FakeSketchStore(), RecordingDispatcher()
        self.app.state.storage, self.app.state.sketches = self.storage, self.store
        self.app.state.dispatcher = self.dispatcher
        self.client = TestClient(self.app)
        self.alice = self.register("alice@example.com")
        self.bob = self.register("bob@example.com")

    def register(self, email):
        return self.client.post("/v1/auth/register", json={"email": email, "password": PASSWORD}).json()

    @staticmethod
    def auth(user):
        return {"Authorization": f"Bearer {user['access_token']}"}

    def extract(self, user=None, **kw):
        files = kw.pop("files", {"file": ("tattoo.png", PNG, "image/png")})
        return self.client.post("/v1/sketches/extract", headers=self.auth(user or self.alice), files=files, **kw)

    def add_sketch(self, owner, sid=SID, title="Эскиз"):
        self.store.add(Sketch(sid, UUID(owner["id"]), "extract", title, "active", f"sketches/{sid}.png",
                              f"sketches/{sid}_thumb.jpg", 800, 600, "opencv-extraction", 120, NOW))

    # --- INT-1 ---
    def test_extract_accepted_creates_pending_job_and_dispatches(self):
        r = self.extract(data={"title": "Мой эскиз"})
        self.assertEqual(r.status_code, 202, r.text)
        body = r.json()
        self.assertEqual(set(body), {"job_id", "status"})
        self.assertEqual(body["status"], "pending")
        with self.app.state.session_factory() as s:
            job = SqlJobRepo(s).get(UUID(body["job_id"]))
        self.assertEqual((job.type, job.status, str(job.user_id)), (JobType.EXTRACT_SKETCH, JobStatus.PENDING, self.alice["id"]))
        data = decode_extract_input(job.input_ref)
        self.assertEqual(data.title, "Мой эскиз")
        self.assertEqual(self.storage.get(data.raw_key), PNG)
        self.assertEqual([j.id for j in self.dispatcher.dispatched], [job.id])

    def test_extract_validation_errors(self):
        self.assertEqual(self.client.post("/v1/sketches/extract", headers=self.auth(self.alice)).status_code, 400)
        r = self.extract(files={"file": ("a.jpg", b"GIF89a....", "image/jpeg")})
        self.assertEqual((r.status_code, r.json()["detail"]), (415, "Неподдерживаемый формат (только JPEG/PNG)"))
        big = PNG + b"0" * MAX_UPLOAD_BYTES
        r = self.extract(files={"file": ("big.png", big, "image/png")})
        self.assertEqual((r.status_code, r.json()["detail"]), (413, "Файл превышает 10 MB"))
        self.assertEqual(self.extract(data={"title": "я" * 101}).status_code, 422)
        self.assertEqual(self.dispatcher.dispatched, [])

    def test_extract_requires_auth(self):
        r = self.client.post("/v1/sketches/extract", files={"file": ("a.png", PNG, "image/png")})
        self.assertEqual(r.status_code, 401)

    def test_extract_when_s3_unavailable_is_503_and_no_job(self):
        self.app.state.storage = UnconfiguredStorage()
        r = self.extract()
        self.assertEqual((r.status_code, r.json()["detail"]), (503, "Хранилище временно недоступно"))
        self.assertEqual(self.dispatcher.dispatched, [])

    def test_extract_survives_broker_outage(self):
        self.dispatcher.fail = True
        r = self.extract()
        self.assertEqual((r.status_code, r.json()["status"]), (202, "pending"))

    # --- INT-4 ---
    def test_get_sketch_contract(self):
        self.add_sketch(self.alice)
        r = self.client.get(f"/v1/sketches/{SID}", headers=self.auth(self.alice))
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(set(body), {"id", "user_id", "source", "title", "status", "s3", "meta", "created_at", "urls"})
        self.assertEqual(body["s3"], {"result_png": f"sketches/{SID}.png", "thumbnail": f"sketches/{SID}_thumb.jpg"})
        self.assertEqual(body["meta"], {"width": 800, "height": 600, "model": "opencv-extraction", "latency_ms": 120})
        self.assertEqual((body["id"], body["user_id"], body["status"]), (SID, self.alice["id"], "active"))
        self.assertEqual(set(body["urls"]), {"result_png", "thumbnail"})

    def test_get_sketch_errors(self):
        self.add_sketch(self.alice)
        self.assertEqual(self.client.get(f"/v1/sketches/{SID}", headers=self.auth(self.bob)).status_code, 403)
        self.assertEqual(self.client.get("/v1/sketches/sk_" + "b" * 24, headers=self.auth(self.alice)).status_code, 404)
        self.assertEqual(self.client.get("/v1/sketches/garbage", headers=self.auth(self.alice)).status_code, 404)
        self.assertEqual(self.client.get(f"/v1/sketches/{SID}").status_code, 401)

    # --- INT-6 (история в кабинете) ---
    def test_history_uses_real_sketch_store(self):
        self.add_sketch(self.alice, SID, "Первый")
        self.add_sketch(self.bob, "sk_" + "b" * 24, "Чужой")
        r = self.client.get("/v1/users/me/sketches?page=1&limit=1", headers=self.auth(self.alice))
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual((body["total"], len(body["items"]), body["page"], body["limit"]), (1, 1, 1, 1))
        item = body["items"][0]
        self.assertEqual((item["id"], item["title"], item["source"]), (SID, "Первый", "extract"))
        self.assertEqual(item["s3"], {"thumbnail": f"sketches/{SID}_thumb.jpg"})
        self.assertEqual(self.client.get("/v1/users/me/sketches").status_code, 401)


if __name__ == "__main__":
    unittest.main()
