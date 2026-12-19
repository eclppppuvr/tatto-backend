from __future__ import annotations

from uuid import UUID
from fastapi import APIRouter, Depends, Query
from ..domain.entities import TryOnParams
from ..services.tryon import TryOnService
from .deps import current_user_id, get_tryon_service
from .schemas import TryOnAccepted, TryOnDetail, TryOnItem, TryOnMeta, TryOnPage, TryOnParamsRequest, TryOnRequest, TryOnS3

router = APIRouter(tags=["try-on"])

@router.post("/tryon", status_code=202, response_model=TryOnAccepted)
def start(body: TryOnRequest, user_id: UUID = Depends(current_user_id), svc: TryOnService = Depends(get_tryon_service)):
    job = svc.start(user_id, body.sketch_id, body.body_part, TryOnParams(**body.params.model_dump()))
    return TryOnAccepted(job_id=job.id, status=job.status)

@router.get("/tryons/{tryon_id}", response_model=TryOnDetail)
def get(tryon_id: str, user_id: UUID = Depends(current_user_id), svc: TryOnService = Depends(get_tryon_service)):
    item = svc.get_for_user(user_id, tryon_id)
    return TryOnDetail(id=item.id, user_id=item.user_id, sketch_id=item.sketch_id, body_part=item.body_part,
        params=TryOnParamsRequest(**item.params.__dict__), status=item.status,
        s3=TryOnS3(result_png=item.result_png, mask_png=item.mask_png, thumbnail=item.thumbnail),
        meta=TryOnMeta(model=item.model, pose_confidence=item.pose_confidence, latency_ms=item.latency_ms),
        created_at=item.created_at, urls=svc.urls(item))

@router.get("/users/me/tryons", response_model=TryOnPage)
def history(page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100),
            user_id: UUID = Depends(current_user_id), svc: TryOnService = Depends(get_tryon_service)):
    items, total = svc.list_for_user(user_id, page, limit)
    return TryOnPage(items=[TryOnItem(id=i.id, sketch_id=i.sketch_id, body_part=i.body_part,
                                      thumbnail=i.thumbnail, created_at=i.created_at) for i in items],
                     total=total, page=page, limit=limit)
