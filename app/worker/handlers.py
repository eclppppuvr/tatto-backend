"""Реестр обработчиков задач по типу.

TB-04 добавит JobType.GENERATE_DESIGN, TB-05 — TRY_ON.
Обработчик получает JobContext, при необходимости вызывает ctx.report(0..99) и возвращает output_ref.
Ошибки: TransientJobError — повторить с backoff, JobFailure — окончательный отказ.
"""
from __future__ import annotations

from ..ai.engine import AIEngine
from ..domain.entities import JobType
from ..domain.ports import SketchRepo, TryOnRepo
from ..services.tryon_worker import TryOnHandler
from ..services.extract import ExtractHandler
from ..services.generation import GenerationHandler
from ..services.runner import JobHandler
from ..storage import BlobStorage


def build_handlers(engine: AIEngine, storage: BlobStorage, sketches: SketchRepo, tryons: TryOnRepo) -> dict[JobType, JobHandler]:
    return {
        JobType.EXTRACT_SKETCH: ExtractHandler(engine, storage, sketches),
        JobType.GENERATE_DESIGN: GenerationHandler(engine, storage, sketches),
        JobType.TRY_ON: TryOnHandler(engine, storage, sketches, tryons),
    }
