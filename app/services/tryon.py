from __future__ import annotations

from uuid import UUID

from ..domain.entities import Job, JobType, TryOn, TryOnParams, TryOnSummary
from ..domain.errors import TryOnForbidden, TryOnNotFound
from ..domain.ports import SketchRepo, TryOnRepo
from ..storage import BlobStorage
from .job_inputs import TryOnInput, encode_tryon_input
from .jobs import JobService
from .sketches import SketchService


class EmptyTryOnRepo:
    def add(self, tryon: TryOn) -> None:
        raise RuntimeError("try-on store unavailable")

    def get(self, tryon_id: str) -> TryOn | None:
        return None

    def list_by_user(self, user_id: UUID, page: int, limit: int) -> tuple[list[TryOnSummary], int]:
        return [], 0


class TryOnService:
    def __init__(self, tryons: TryOnRepo, sketches: SketchRepo, storage: BlobStorage, jobs: JobService):
        self._tryons, self._sketches, self._storage, self._jobs = tryons, sketches, storage, jobs

    def start(self, user_id: UUID, sketch_id: str, body_part: str, params: TryOnParams) -> Job:
        SketchService(self._sketches, self._storage, self._jobs).get_for_user(user_id, sketch_id)
        payload = TryOnInput(sketch_id, body_part, params.__dict__)
        return self._jobs.submit(user_id, JobType.TRY_ON, encode_tryon_input(payload))

    def get_for_user(self, user_id: UUID, tryon_id: str) -> TryOn:
        if not tryon_id.startswith("ty_"):
            raise TryOnNotFound()
        item = self._tryons.get(tryon_id)
        if item is None or item.status == "deleted":
            raise TryOnNotFound()
        if item.user_id != user_id:
            raise TryOnForbidden()
        return item

    def list_for_user(self, user_id: UUID, page: int, limit: int):
        return self._tryons.list_by_user(user_id, page, limit)

    def urls(self, item: TryOn) -> dict[str, str] | None:
        try:
            return {"result_png": self._storage.presigned_url(item.result_png),
                    "mask_png": self._storage.presigned_url(item.mask_png),
                    "thumbnail": self._storage.presigned_url(item.thumbnail)}
        except Exception:
            return None
