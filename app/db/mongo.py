"""Эскизы в MongoDB (TB-03 §3.2). user_id хранится строкой (UUID), id документа — ObjectId из sk_<24 hex>."""
from __future__ import annotations

import logging
from uuid import UUID

from ..config import Settings
from ..domain.entities import Sketch, SketchSummary, TryOn, TryOnParams, TryOnSummary
from ..domain.errors import SketchStoreUnavailable
from ..services.sketches import EmptySketchRepo

log = logging.getLogger(__name__)

ID_PREFIX = "sk_"


def _oid(sketch_id: str):
    from bson import ObjectId
    from bson.errors import InvalidId

    if not sketch_id.startswith(ID_PREFIX):
        return None
    try:
        return ObjectId(sketch_id[len(ID_PREFIX):])
    except (InvalidId, TypeError):
        return None


def _to_doc(s: Sketch) -> dict:
    return {
        "_id": _oid(s.id), "user_id": str(s.user_id), "source": s.source, "title": s.title,
        "status": s.status, "s3": {"result_png": s.result_png, "thumbnail": s.thumbnail},
        "meta": {"width": s.width, "height": s.height, "model": s.model, "latency_ms": s.latency_ms},
        "generation": {"prompt": s.prompt, "style": s.style, "custom_style": s.custom_style} if s.source == "generation" else None,
        "created_at": s.created_at,
    }


def _from_doc(d: dict) -> Sketch:
    return Sketch(
        id=ID_PREFIX + str(d["_id"]), user_id=UUID(d["user_id"]), source=d["source"], title=d.get("title"),
        status=d.get("status", "active"), result_png=d["s3"]["result_png"], thumbnail=d["s3"]["thumbnail"],
        width=d["meta"]["width"], height=d["meta"]["height"], model=d["meta"]["model"],
        latency_ms=d["meta"]["latency_ms"], created_at=d["created_at"],
        prompt=(d.get("generation") or {}).get("prompt"), style=(d.get("generation") or {}).get("style"),
        custom_style=(d.get("generation") or {}).get("custom_style"),
    )


TRYON_PREFIX = "ty_"


def _tryon_oid(value: str):
    from bson import ObjectId
    from bson.errors import InvalidId
    if not value.startswith(TRYON_PREFIX):
        return None
    try:
        return ObjectId(value[len(TRYON_PREFIX):])
    except (InvalidId, TypeError):
        return None


def _tryon_to_doc(t: TryOn) -> dict:
    return {"_id": _tryon_oid(t.id), "user_id": str(t.user_id), "sketch_id": t.sketch_id,
            "body_part": t.body_part, "params": t.params.__dict__, "status": t.status,
            "s3": {"result_png": t.result_png, "mask_png": t.mask_png, "thumbnail": t.thumbnail},
            "meta": {"model": t.model, "pose_confidence": t.pose_confidence, "latency_ms": t.latency_ms},
            "created_at": t.created_at}


def _tryon_from_doc(d: dict) -> TryOn:
    return TryOn(TRYON_PREFIX + str(d["_id"]), UUID(d["user_id"]), d["sketch_id"], d["body_part"],
                 TryOnParams(**d["params"]), d.get("status", "active"), d["s3"]["result_png"],
                 d["s3"]["mask_png"], d["s3"]["thumbnail"], d["meta"]["model"],
                 d["meta"]["pose_confidence"], d["meta"]["latency_ms"], d["created_at"])


class MongoTryOnRepo:
    def __init__(self, collection): self._c = collection
    def ensure_indexes(self):
        self._c.create_index([("user_id", 1), ("created_at", -1)])
        self._c.create_index([("sketch_id", 1)])
    def add(self, item: TryOn):
        from pymongo.errors import DuplicateKeyError, PyMongoError
        try: self._c.insert_one(_tryon_to_doc(item))
        except DuplicateKeyError: pass
        except PyMongoError as exc: raise SketchStoreUnavailable() from exc
    def get(self, tryon_id: str):
        from pymongo.errors import PyMongoError
        try: doc = self._c.find_one({"_id": _tryon_oid(tryon_id)})
        except PyMongoError as exc: raise SketchStoreUnavailable() from exc
        return _tryon_from_doc(doc) if doc else None
    def list_by_user(self, user_id: UUID, page: int, limit: int):
        query = {"user_id": str(user_id), "status": "active"}
        try:
            total = self._c.count_documents(query)
            docs = self._c.find(query).sort("created_at", -1).skip((page - 1) * limit).limit(limit)
            items = [TryOnSummary(TRYON_PREFIX + str(d["_id"]), d["sketch_id"], d["body_part"], d["s3"]["thumbnail"], d["created_at"]) for d in docs]
            return items, total
        except Exception as exc:
            raise SketchStoreUnavailable() from exc
class MongoSketchRepo:
    def __init__(self, collection):
        self._c = collection

    def ensure_indexes(self) -> None:
        self._c.create_index([("user_id", 1), ("created_at", -1)])
        self._c.create_index([("user_id", 1), ("source", 1)])

    def add(self, sketch: Sketch) -> None:
        from pymongo.errors import DuplicateKeyError, PyMongoError

        try:
            self._c.insert_one(_to_doc(sketch))
        except DuplicateKeyError:
            pass  # повтор задачи: эскиз уже записан предыдущей попыткой
        except PyMongoError as exc:
            log.error("MongoDB недоступна при сохранении эскиза %s", sketch.id, exc_info=True)
            raise SketchStoreUnavailable() from exc

    def get(self, sketch_id: str) -> Sketch | None:
        from pymongo.errors import PyMongoError

        oid = _oid(sketch_id)
        if oid is None:
            return None
        try:
            doc = self._c.find_one({"_id": oid})
        except PyMongoError as exc:
            raise SketchStoreUnavailable() from exc
        return _from_doc(doc) if doc else None

    def list_by_user(self, user_id: UUID, page: int, limit: int) -> tuple[list[SketchSummary], int]:
        from pymongo.errors import PyMongoError

        query = {"user_id": str(user_id), "status": "active"}
        try:
            total = self._c.count_documents(query)
            docs = self._c.find(query).sort("created_at", -1).skip((page - 1) * limit).limit(limit)
            items = [SketchSummary(ID_PREFIX + str(d["_id"]), d.get("title"), d["source"],
                                   d["s3"]["thumbnail"], d["created_at"]) for d in docs]
        except PyMongoError as exc:
            raise SketchStoreUnavailable() from exc
        return items, total


def build_tryon_repo(settings: Settings):
    if not settings.mongo_url:
        from ..services.tryon import EmptyTryOnRepo
        return EmptyTryOnRepo()
    from pymongo import MongoClient
    client = MongoClient(settings.mongo_url, tz_aware=True, serverSelectionTimeoutMS=2000)
    return MongoTryOnRepo(client[settings.mongo_db]["tryons"])
def build_sketch_repo(settings: Settings):
    if not settings.mongo_url:
        return EmptySketchRepo()
    from pymongo import MongoClient
    client = MongoClient(settings.mongo_url, tz_aware=True, serverSelectionTimeoutMS=2000)
    return MongoSketchRepo(client[settings.mongo_db]["sketches"])


    if not settings.mongo_url:
        return EmptySketchRepo()
    from pymongo import MongoClient

    client = MongoClient(settings.mongo_url, tz_aware=True, serverSelectionTimeoutMS=2000)
    return MongoSketchRepo(client[settings.mongo_db]["sketches"])
