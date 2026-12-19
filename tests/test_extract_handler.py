"""ExtractHandler вместе с JobRunner: проверяем и результат, и поведение при сбоях."""
import unittest
from datetime import datetime, timezone
from uuid import uuid4

from app.ai.engine import EngineNotAvailable, ImageResult, InvalidImageError
from app.ai.stub import StubEngine, blank_png
from app.domain.entities import Job, JobStatus, JobType
from app.domain.errors import StorageUnavailable
from app.services.extract import ExtractHandler
from app.services.job_inputs import ExtractInput, encode_extract_input, sketch_id_for_job
from app.services.runner import JobRunner
from app.storage import InMemoryStorage
from tests.fakes import FakeJobRepo, FakeSketchStore, RecordingPublisher

NOW = datetime(2026, 11, 25, 10, 0, tzinfo=timezone.utc)

try:
    import PIL  # noqa: F401
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False


class FailingEngine:
    def __init__(self, exc):
        self.exc = exc

    def extract_sketch(self, image, params=None):
        raise self.exc


class FlakyStorage(InMemoryStorage):
    def __init__(self, fail_get=0, fail_put=0):
        super().__init__()
        self.fail_get, self.fail_put = fail_get, fail_put

    def get(self, key):
        if self.fail_get > 0:
            self.fail_get -= 1
            raise StorageUnavailable()
        return super().get(key)

    def put(self, key, data, content_type):
        if self.fail_put > 0:
            self.fail_put -= 1
            raise StorageUnavailable()
        super().put(key, data, content_type)


@unittest.skipUnless(HAVE_PIL, "нужен Pillow для миниатюр")
class ExtractHandlerTests(unittest.TestCase):
    def setUp(self):
        self.storage = FlakyStorage()
        self.sketches = FakeSketchStore()
        self.jobs, self.pub = FakeJobRepo(), RecordingPublisher()
        self.user = uuid4()
        self.storage.objects["raw/in.jpg"] = (b"photo-bytes", "image/jpeg")
        self.job = self.jobs.add(Job(
            uuid4(), self.user, JobType.EXTRACT_SKETCH, JobStatus.PENDING, 0,
            encode_extract_input(ExtractInput("raw/in.jpg", "Мой эскиз")), None, None, None, 0, NOW, NOW))

    def runner(self, engine=None):
        handler = ExtractHandler(engine or StubEngine(), self.storage, self.sketches,
                                 clock=lambda: NOW, timer=iter([0.0, 0.25]).__next__)
        return JobRunner(self.jobs, self.pub, {JobType.EXTRACT_SKETCH: handler}, clock=lambda: NOW)

    def test_success_creates_sketch_and_files(self):
        out = self.runner().run(self.job.id)
        sid = sketch_id_for_job(self.job.id)
        self.assertEqual((out.status, self.job.status, self.job.output_ref), ("done", JobStatus.DONE, sid))
        sketch = self.sketches.docs[sid]
        self.assertEqual((sketch.user_id, sketch.source, sketch.title, sketch.status),
                         (self.user, "extract", "Мой эскиз", "active"))
        self.assertEqual((sketch.result_png, sketch.thumbnail), (f"sketches/{sid}.png", f"sketches/{sid}_thumb.jpg"))
        self.assertEqual((sketch.width, sketch.height, sketch.model, sketch.latency_ms), (256, 256, "stub", 250))
        self.assertEqual(self.storage.objects[sketch.result_png][1], "image/png")
        self.assertEqual(self.storage.objects[sketch.thumbnail][1], "image/jpeg")
        self.assertTrue(self.storage.objects[sketch.thumbnail][0].startswith(b"\xff\xd8\xff"))
        self.assertEqual([e["progress"] for e in self.pub.events], [0, 10, 25, 70, 90, 100])

    def test_invalid_image_fails_without_retry(self):
        out = self.runner(FailingEngine(InvalidImageError("Не удалось прочитать изображение"))).run(self.job.id)
        self.assertEqual((out.status, self.job.error_code, self.job.retry_count), ("failed", "invalid_image", 0))
        self.assertEqual(self.sketches.docs, {})

    def test_engine_without_extract_support_fails(self):
        self.runner(FailingEngine(EngineNotAvailable("нет"))).run(self.job.id)
        self.assertEqual(self.job.error_code, "engine_unavailable")

    def test_missing_raw_object_is_internal_error_not_retry_loop(self):
        del self.storage.objects["raw/in.jpg"]
        with self.assertLogs("app.services.runner", level="ERROR"):
            out = self.runner().run(self.job.id)
        self.assertEqual((out.status, self.job.error_code), ("failed", "internal_error"))

    def test_s3_down_on_read_retries_then_succeeds(self):
        self.storage.fail_get = 1
        runner = self.runner()
        self.assertEqual(runner.run(self.job.id).status, "retry")
        self.assertEqual(self.job.status, JobStatus.PENDING)
        self.assertEqual(runner.run(self.job.id).status, "done")

    def test_mongo_down_retries_and_retry_is_idempotent(self):
        self.sketches.fail_add = 1
        handler = ExtractHandler(StubEngine(), self.storage, self.sketches, clock=lambda: NOW)
        runner = JobRunner(self.jobs, self.pub, {JobType.EXTRACT_SKETCH: handler}, clock=lambda: NOW)
        first = runner.run(self.job.id)
        self.assertEqual((first.status, first.retry_in), ("retry", 10))
        sid = sketch_id_for_job(self.job.id)
        self.assertIn(f"sketches/{sid}.png", self.storage.objects)   # файлы уже загружены
        self.assertEqual(runner.run(self.job.id).status, "done")     # повтор не падает на существующих ключах
        self.assertEqual(len(self.sketches.docs), 1)

    def test_mongo_permanently_down_ends_failed_after_3_retries(self):
        self.sketches.fail_add = 99
        handler = ExtractHandler(StubEngine(), self.storage, self.sketches, clock=lambda: NOW)
        runner = JobRunner(self.jobs, self.pub, {JobType.EXTRACT_SKETCH: handler}, clock=lambda: NOW)
        outcomes = [runner.run(self.job.id).status for _ in range(4)]
        self.assertEqual(outcomes, ["retry", "retry", "retry", "failed"])
        self.assertEqual(self.job.error_code, "mongo_unavailable")

    def test_s3_down_on_write_retries(self):
        self.storage.fail_put = 1
        self.assertEqual(self.runner().run(self.job.id).status, "retry")


if __name__ == "__main__":
    unittest.main()
