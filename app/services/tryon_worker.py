from __future__ import annotations

import time
from datetime import datetime
from typing import Callable

from ..ai.engine import AIEngine, EngineNotAvailable
from ..ai.imaging import make_thumbnail
from ..domain.entities import TryOn, TryOnParams
from ..domain.errors import JobFailure, StorageUnavailable, TransientJobError
from ..domain.ports import SketchRepo, TryOnRepo
from ..storage import BlobStorage, KeyExists, tryon_key
from .auth import utcnow
from .job_inputs import decode_tryon_input, tryon_id_for_job
from .runner import JobContext


class TryOnHandler:
    def __init__(self, engine: AIEngine, storage: BlobStorage, sketches: SketchRepo, tryons: TryOnRepo,
                 clock: Callable[[], datetime] = utcnow, timer: Callable[[], float] = time.monotonic):
        self.engine, self.storage, self.sketches, self.tryons = engine, storage, sketches, tryons
        self.clock, self.timer = clock, timer

    def __call__(self, ctx: JobContext) -> str:
        data = decode_tryon_input(ctx.input_ref)
        sketch = self.sketches.get(data.sketch_id)
        if sketch is None or sketch.status == "deleted":
            raise JobFailure("Эскиз не найден", "sketch_not_found")
        try:
            source = self.storage.get(sketch.result_png)
        except StorageUnavailable:
            raise TransientJobError("Хранилище временно недоступно", "storage_unavailable") from None
        ctx.report(25)
        started = self.timer()
        try:
            result = self.engine.try_on(source, data.body_part, data.params)
        except EngineNotAvailable as exc:
            raise JobFailure(str(exc), "engine_unavailable") from None
        latency = int((self.timer() - started) * 1000)
        item_id = tryon_id_for_job(ctx.job_id)
        result_key, mask_key, thumb_key = tryon_key(item_id), tryon_key(item_id, mask=True), tryon_key(item_id, thumbnail=True)
        self._put(result_key, result.png, "image/png")
        self._put(mask_key, result.png, "image/png")
        self._put(thumb_key, make_thumbnail(result.png), "image/jpeg")
        self.tryons.add(TryOn(item_id, ctx.user_id, data.sketch_id, data.body_part, TryOnParams(**data.params),
                              "active", result_key, mask_key, thumb_key, result.model, 0.0, latency, self.clock()))
        ctx.report(90)
        return item_id

    def _put(self, key, data, content_type):
        try:
            self.storage.put(key, data, content_type)
        except KeyExists:
            pass
        except StorageUnavailable:
            raise TransientJobError("Хранилище временно недоступно", "storage_unavailable") from None
