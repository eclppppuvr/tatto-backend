"""Точка входа воркера:
    celery -A app.worker.main:celery worker -Q cpu -l info
    celery -A app.worker.main:celery worker -Q gpu -l info   (try-on, TB-05)
"""
from __future__ import annotations

from ..ai.registry import get_engine
from ..config import Settings
from ..db.session import make_engine, make_session_factory
from ..services.events import NullPublisher, RedisPublisher
from ..db.mongo import build_sketch_repo, build_tryon_repo
from ..storage import build_storage
from .celery_app import make_celery
from .context import WorkerContext
from .handlers import build_handlers
from .tasks import register_tasks

settings = Settings.from_env()
celery = make_celery(settings)

publisher = RedisPublisher(settings.redis_url) if settings.redis_url else NullPublisher()
register_tasks(celery, WorkerContext(
    settings, make_session_factory(make_engine(settings.db_url)), publisher,
    build_handlers(get_engine(settings.ai_engine), build_storage(settings), build_sketch_repo(settings), build_tryon_repo(settings)),
))
