"""Обработчик задачи extract_sketch (воркер): исходник из S3 -> AIEngine -> результат в S3 + эскиз в MongoDB."""
from __future__ import annotations

import time
from datetime import datetime
from typing import Callable

from ..ai.engine import AIEngine, EngineNotAvailable, InvalidImageError
from ..ai.imaging import make_thumbnail
from ..domain.entities import Sketch
from ..domain.errors import JobFailure, SketchStoreUnavailable, StorageUnavailable, TransientJobError
from ..domain.ports import SketchRepo
from ..storage import BlobStorage, KeyExists, sketch_key
from .auth import utcnow
from .job_inputs import decode_extract_input, sketch_id_for_job
from .runner import JobContext


class ExtractHandler:
    def __init__(self, engine: AIEngine, storage: BlobStorage, sketches: SketchRepo,
                 clock: Callable[[], datetime] = utcnow, timer: Callable[[], float] = time.monotonic):
        self._engine = engine
        self._storage = storage
        self._sketches = sketches
        self._clock = clock
        self._timer = timer

    def __call__(self, ctx: JobContext) -> str:
        data = decode_extract_input(ctx.input_ref)
        sketch_id = sketch_id_for_job(ctx.job_id)
        ctx.report(10)

        try:
            raw = self._storage.get(data.raw_key)
        except StorageUnavailable:
            raise TransientJobError("Хранилище временно недоступно", "storage_unavailable") from None
        ctx.report(25)

        started = self._timer()
        try:
            result = self._engine.extract_sketch(raw)
        except InvalidImageError as exc:
            raise JobFailure(str(exc) or "Не удалось прочитать изображение", "invalid_image") from None
        except EngineNotAvailable as exc:
            raise JobFailure(str(exc), "engine_unavailable") from None
        latency_ms = int((self._timer() - started) * 1000)
        ctx.report(70)

        thumbnail = make_thumbnail(result.png)
        png_key, thumb_key = sketch_key(sketch_id), sketch_key(sketch_id, thumbnail=True)
        self._put_once(png_key, result.png, "image/png")
        self._put_once(thumb_key, thumbnail, "image/jpeg")
        ctx.report(90)

        try:
            self._sketches.add(Sketch(
                id=sketch_id, user_id=ctx.user_id, source="extract", title=data.title, status="active",
                result_png=png_key, thumbnail=thumb_key, width=result.width, height=result.height,
                model=result.model, latency_ms=latency_ms, created_at=self._clock(),
            ))
        except SketchStoreUnavailable:
            # Файлы уже в S3, но записи нет: повторяем с backoff, после лимита job станет failed (TB-03 §5.2)
            raise TransientJobError("Хранилище эскизов временно недоступно", "mongo_unavailable") from None
        return sketch_id

    def _put_once(self, key: str, data: bytes, content_type: str) -> None:
        """Ключи детерминированы и иммутабельны: существующий ключ значит, что его записала прошлая попытка."""
        try:
            self._storage.put(key, data, content_type)
        except KeyExists:
            pass
        except StorageUnavailable:
            raise TransientJobError("Хранилище временно недоступно", "storage_unavailable") from None
