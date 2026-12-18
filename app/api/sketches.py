from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile
from starlette.concurrency import run_in_threadpool

from ..services.sketches import SketchService
from ..services.uploads import MAX_UPLOAD_BYTES, validate_upload
from .deps import current_user_id, get_sketch_service
from .schemas import ExtractAccepted, SketchDetail, SketchFullS3, SketchMeta, SketchUrls

router = APIRouter(prefix="/sketches", tags=["sketches"])


@router.post("/extract", status_code=202, response_model=ExtractAccepted)
async def extract(
    file: UploadFile | None = File(None),
    title: str | None = Form(None),
    user_id: UUID = Depends(current_user_id),
    svc: SketchService = Depends(get_sketch_service),
):
    # Читаем не больше лимита + 1 байт: так видно превышение, и память не раздувается.
    data = await file.read(MAX_UPLOAD_BYTES + 1) if file else None
    upload = validate_upload(file.filename if file else None, data, title)
    job = await run_in_threadpool(svc.start_extract, user_id, upload)
    return ExtractAccepted(job_id=job.id, status=job.status)


@router.get("/{sketch_id}", response_model=SketchDetail)
def get_sketch(sketch_id: str, user_id: UUID = Depends(current_user_id),
               svc: SketchService = Depends(get_sketch_service)):
    sketch = svc.get_for_user(user_id, sketch_id)
    urls = svc.presigned_urls(sketch)
    return SketchDetail(
        id=sketch.id, user_id=sketch.user_id, source=sketch.source, title=sketch.title, status=sketch.status,
        s3=SketchFullS3(result_png=sketch.result_png, thumbnail=sketch.thumbnail),
        meta=SketchMeta(width=sketch.width, height=sketch.height, model=sketch.model,
                        latency_ms=sketch.latency_ms),
        created_at=sketch.created_at, urls=SketchUrls(**urls) if urls else None,
    )
