"""Эскизы: заглушка хранилища, запуск extract, чтение с проверкой владельца."""
from __future__ import annotations

import re
from uuid import UUID

from ..domain.entities import Job, JobType, Sketch, SketchSummary
from ..domain.errors import SketchForbidden, SketchNotFound, SketchStoreUnavailable, StorageUnavailable
from ..domain.ports import SketchRepo
from ..storage import BlobStorage, raw_key
from .job_inputs import ExtractInput, GenerationInput, encode_extract_input, encode_generation_input
from .jobs import JobService
from .uploads import ValidatedUpload

SKETCH_ID_RE = re.compile(r"^sk_[0-9a-f]{24}$")


class EmptySketchRepo:
    """MongoDB не настроена: история пуста, сохранить эскиз нельзя."""

    def add(self, sketch: Sketch) -> None:
        raise SketchStoreUnavailable()

    def get(self, sketch_id: str) -> Sketch | None:
        return None

    def list_by_user(self, user_id: UUID, page: int, limit: int) -> tuple[list[SketchSummary], int]:
        return [], 0


class SketchService:
    def __init__(self, sketches: SketchRepo, storage: BlobStorage, jobs: JobService):
        self._sketches = sketches
        self._storage = storage
        self._jobs = jobs

    def start_extract(self, user_id: UUID, upload: ValidatedUpload) -> Job:
        """INT-1: исходник -> S3, затем job (commit + постановка в очередь).
        Если S3 недоступен, job не создаётся (503), чтобы не плодить задачи без входных данных."""
        key = raw_key(upload.ext)
        self._storage.put(key, upload.data, upload.content_type)
        return self._jobs.submit(user_id, JobType.EXTRACT_SKETCH,
                                 encode_extract_input(ExtractInput(key, upload.title)))

    def start_generation(self, user_id: UUID, prompt: str, style: str, custom_style: str | None) -> Job:
        value = GenerationInput(prompt, style, custom_style)
        encode_generation_input(value)
        return self._jobs.submit(user_id, JobType.GENERATE_DESIGN, encode_generation_input(value))

    def get_for_user(self, user_id: UUID, sketch_id: str) -> Sketch:
        if not SKETCH_ID_RE.match(sketch_id):
            raise SketchNotFound()
        sketch = self._sketches.get(sketch_id)
        if sketch is None or sketch.status == "deleted":
            raise SketchNotFound()
        if sketch.user_id != user_id:
            raise SketchForbidden()
        return sketch

    def presigned_urls(self, sketch: Sketch) -> dict[str, str] | None:
        """Ссылки для превью/скачивания. Если S3 недоступен, эскиз всё равно отдаётся, без ссылок."""
        try:
            return {"result_png": self._storage.presigned_url(sketch.result_png),
                    "thumbnail": self._storage.presigned_url(sketch.thumbnail)}
        except StorageUnavailable:
            return None
