import unittest
from datetime import datetime, timezone
from uuid import uuid4

from app.domain.entities import JobStatus, JobType, Sketch
from app.domain.errors import SketchForbidden, SketchNotFound, StorageUnavailable
from app.services.job_inputs import decode_extract_input
from app.services.jobs import JobService
from app.services.sketches import EmptySketchRepo, SketchService
from app.services.uploads import validate_upload
from app.storage import InMemoryStorage, UnconfiguredStorage
from tests.fakes import FakeJobRepo, FakeSketchStore, RecordingDispatcher

NOW = datetime(2026, 11, 25, tzinfo=timezone.utc)
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
SID = "sk_" + "a" * 24


def make_sketch(owner, status="active", sid=SID):
    return Sketch(sid, owner, "extract", "t", status, f"sketches/{sid}.png", f"sketches/{sid}_thumb.jpg",
                  800, 600, "opencv-extraction", 120, NOW)


class SketchServiceTests(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.store, self.storage = FakeSketchStore(), InMemoryStorage()
        self.jobs, self.dispatcher = FakeJobRepo(), RecordingDispatcher(log=self.log)
        job_service = JobService(self.jobs, self.dispatcher, commit=lambda: self.log.append("commit"))
        self.svc = SketchService(self.store, self.storage, job_service)
        self.user = uuid4()

    def test_start_extract_uploads_raw_then_creates_job(self):
        job = self.svc.start_extract(self.user, validate_upload("a.png", PNG, "Название"))
        self.assertEqual((job.type, job.status), (JobType.EXTRACT_SKETCH, JobStatus.PENDING))
        data = decode_extract_input(job.input_ref)
        self.assertRegex(data.raw_key, r"^raw/[0-9a-f-]{36}\.png$")
        self.assertEqual(data.title, "Название")
        self.assertEqual(self.storage.objects[data.raw_key], (PNG, "image/png"))
        self.assertEqual(self.log, ["commit", "dispatch"])

    def test_s3_down_means_no_job(self):
        svc = SketchService(self.store, UnconfiguredStorage(),
                            JobService(self.jobs, self.dispatcher))
        with self.assertRaises(StorageUnavailable):
            svc.start_extract(self.user, validate_upload("a.png", PNG, None))
        self.assertEqual(self.jobs.items, {})
        self.assertEqual(self.dispatcher.dispatched, [])

    def test_get_for_user(self):
        self.store.add(make_sketch(self.user))
        self.assertEqual(self.svc.get_for_user(self.user, SID).id, SID)

    def test_not_found_forbidden_deleted_and_bad_ids(self):
        other = "sk_" + "b" * 24
        self.store.add(make_sketch(self.user, sid=other, status="deleted"))
        self.store.add(make_sketch(uuid4()))
        with self.assertRaises(SketchForbidden):
            self.svc.get_for_user(self.user, SID)
        for bad in ("sk_" + "c" * 24, other, "nonsense", "sk_short", "../etc/passwd", "SK_" + "a" * 24):
            with self.assertRaises(SketchNotFound, msg=bad):
                self.svc.get_for_user(self.user, bad)

    def test_presigned_urls_degrade_gracefully(self):
        sketch = make_sketch(self.user)
        urls = self.svc.presigned_urls(sketch)
        self.assertEqual(set(urls), {"result_png", "thumbnail"})
        broken = SketchService(self.store, UnconfiguredStorage(), JobService(self.jobs, self.dispatcher))
        self.assertIsNone(broken.presigned_urls(sketch))

    def test_history_lists_newest_first_and_skips_deleted(self):
        for i, (status, day) in enumerate([("active", 1), ("deleted", 2), ("active", 3)]):
            s = make_sketch(self.user, status=status, sid="sk_" + str(i) * 24)
            s.created_at = datetime(2026, 11, day, tzinfo=timezone.utc)
            self.store.add(s)
        items, total = self.store.list_by_user(self.user, 1, 20)
        self.assertEqual((total, [i.id[3] for i in items]), (2, ["2", "0"]))

    def test_empty_repo_fallback(self):
        repo = EmptySketchRepo()
        self.assertEqual(repo.list_by_user(self.user, 1, 20), ([], 0))
        self.assertIsNone(repo.get(SID))


if __name__ == "__main__":
    unittest.main()
