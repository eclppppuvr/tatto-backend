"""Pydantic-схемы запросов и ответов (контракты INT-1..INT-7 из TB-02)."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, model_validator

from ..ai.engine import DESIGN_STYLES
from ..domain.entities import JobStatus, Role


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class LogoutRequest(BaseModel):
    refresh_token: str | None = None


class RegisterResponse(BaseModel):
    id: UUID
    email: str
    role: Role
    access_token: str
    refresh_token: str


class UserShort(BaseModel):
    id: UUID
    email: str
    role: Role


class LoginResponse(BaseModel):
    access_token: str
    refresh_token: str
    user: UserShort


class TokenPairResponse(BaseModel):
    access_token: str
    refresh_token: str


class ProfileOut(BaseModel):
    display_name: str | None
    avatar_s3_key: str | None
    bio: str | None
    preferences: dict[str, Any]


class MeResponse(BaseModel):
    id: UUID
    email: str
    role: Role
    is_active: bool
    profile: ProfileOut | None
    created_at: datetime


class ProfileUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=100)
    bio: str | None = Field(default=None, max_length=500)
    preferences: dict[str, Any] | None = None


class TryOnParamsRequest(BaseModel):
    scale: float = Field(1.0, ge=0.1, le=5.0)
    rotation: float = Field(0.0, ge=-180, le=180)
    opacity: float = Field(1.0, ge=0, le=1)
    offset_x: float = Field(0.0, ge=-100, le=100)
    offset_y: float = Field(0.0, ge=-100, le=100)


class TryOnRequest(BaseModel):
    sketch_id: str
    body_part: Literal["arm", "leg", "back", "chest", "shoulder", "calf", "wrist", "neck"]
    params: TryOnParamsRequest = TryOnParamsRequest()


class TryOnAccepted(BaseModel):
    job_id: UUID
    status: JobStatus


class TryOnS3(BaseModel):
    result_png: str
    mask_png: str
    thumbnail: str


class TryOnMeta(BaseModel):
    model: str
    pose_confidence: float
    latency_ms: int


class TryOnDetail(BaseModel):
    id: str
    user_id: UUID
    sketch_id: str
    body_part: str
    params: TryOnParamsRequest
    status: str
    s3: TryOnS3
    meta: TryOnMeta
    created_at: datetime
    urls: dict[str, str] | None = None


class TryOnItem(BaseModel):
    id: str
    sketch_id: str
    body_part: str
    thumbnail: str
    created_at: datetime


class TryOnPage(BaseModel):
    items: list[TryOnItem]
    total: int
    page: int
    limit: int


class SketchS3(BaseModel):
    thumbnail: str | None


class SketchItem(BaseModel):
    id: str
    title: str | None
    source: str
    s3: SketchS3
    created_at: datetime


class SketchPage(BaseModel):
    items: list[SketchItem]
    total: int
    page: int
    limit: int


class MessageResponse(BaseModel):
    message: str


class JobOut(BaseModel):
    id: UUID
    status: JobStatus
    progress: int
    output_ref: str | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    finished_at: datetime | None


class GenerationRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=500)
    style: Literal["minimalism", "old_school", "realism", "geometry", "japanese", "custom"]
    custom_style: str | None = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_custom_style(self):
        if (self.style == "custom") != (self.custom_style is not None):
            raise ValueError("custom_style обязателен только для custom")
        return self


class GenerationAccepted(BaseModel):
    job_id: UUID
    status: JobStatus


class ExtractAccepted(BaseModel):
    job_id: UUID
    status: JobStatus


class SketchFullS3(BaseModel):
    result_png: str
    thumbnail: str


class SketchMeta(BaseModel):
    width: int
    height: int
    model: str
    latency_ms: int


class SketchUrls(BaseModel):
    result_png: str
    thumbnail: str


class SketchDetail(BaseModel):
    id: str
    user_id: UUID
    source: str
    title: str | None
    status: str
    s3: SketchFullS3
    meta: SketchMeta
    generation: dict[str, str | None] | None = None
    created_at: datetime
    # Дополнение к контракту ТЗ: presigned-ссылки для превью/скачивания (null, если S3 недоступен)
    urls: SketchUrls | None = None
