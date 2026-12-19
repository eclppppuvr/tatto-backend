from __future__ import annotations

import time
from datetime import datetime
from typing import Callable

from ..ai.engine import AIEngine, EngineNotAvailable
from ..ai.imaging import make_thumbnail
from ..domain.entities import Sketch
from ..domain.errors import JobFailure, SketchStoreUnavailable, StorageUnavailable, TransientJobError
from ..domain.ports import SketchRepo
from ..storage import BlobStorage, KeyExists, sketch_key
from .auth import utcnow
from .job_inputs import decode_generation_input, sketch_id_for_job
from .runner import JobContext


class GenerationHandler:
    def __init__(self, engine: AIEngine, storage: BlobStorage, sketches: SketchRepo,
                 clock: Callable[[], datetime] = utcnow, timer: Callable[[], float] = time.monotonic):
        self._engine = engine
        self._storage = storage
        self._sketches = sketches
        self._clock = clock
        self._timer = timer

    def __call__(self, ctx: JobContext) -> str:
        data = decode_generation_input(ctx.input_ref)
        sketch_id = sketch_id_for_job(ctx.job_id)
        ctx.report(10)
        started = self._timer()
        try:
            result = self._engine.generate_design(data.prompt, data.custom_style or data.style)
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
                id=sketch_id, user_id=ctx.user_id, source="generation", title=data.prompt,
                status="active", result_png=png_key, thumbnail=thumb_key,
                width=result.width, height=result.height, model=result.model,
                latency_ms=latency_ms, created_at=self._clock(), prompt=data.prompt,
                style=data.style, custom_style=data.custom_style,
            ))
        except SketchStoreUnavailable:
            raise TransientJobError("Хранилище эскизов временно недоступно", "mongo_unavailable") from None
        return sketch_id

    def _put_once(self, key: str, data: bytes, content_type: str) -> None:
        try:
            self._storage.put(key, data, content_type)
        except KeyExists:
            pass
        except StorageUnavailable:
            raise TransientJobError("Хранилище временно недоступно", "storage_unavailable") from None
