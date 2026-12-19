"""Доменные сущности, не зависящие от ORM и веб-фреймворка."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from uuid import UUID


class Role(str, Enum):
    CLIENT = "client"
    MASTER = "master"
    ADMIN = "admin"


@dataclass
class User:
    id: UUID
    email: str
    hashed_password: str
    role: Role
    is_active: bool
    created_at: datetime
    updated_at: datetime


@dataclass
class Profile:
    user_id: UUID
    display_name: str | None = None
    avatar_s3_key: str | None = None
    bio: str | None = None
    preferences: dict = field(default_factory=dict)


@dataclass
class RefreshToken:
    id: UUID
    user_id: UUID
    token_hash: str
    expires_at: datetime
    revoked: bool
    created_at: datetime


@dataclass
class SketchSummary:
    id: str
    title: str | None
    source: str            # extract | generation
    thumbnail: str | None  # s3-ключ миниатюры
    created_at: datetime


class JobType(str, Enum):
    EXTRACT_SKETCH = "extract_sketch"
    GENERATE_DESIGN = "generate_design"
    TRY_ON = "try_on"

@dataclass(frozen=True)
class TryOnParams:
    scale: float = 1.0
    rotation: float = 0.0
    opacity: float = 1.0
    offset_x: float = 0.0
    offset_y: float = 0.0


@dataclass
class TryOn:
    id: str
    user_id: UUID
    sketch_id: str
    body_part: str
    params: TryOnParams
    status: str
    result_png: str
    mask_png: str
    thumbnail: str
    model: str
    pose_confidence: float
    latency_ms: int
    created_at: datetime


@dataclass
class TryOnSummary:
    id: str
    sketch_id: str
    body_part: str
    thumbnail: str
    created_at: datetime

class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_STATUSES = frozenset({JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELLED})


@dataclass
class Job:
    id: UUID
    user_id: UUID
    type: JobType
    status: JobStatus
    progress: int
    input_ref: str
    output_ref: str | None
    error_code: str | None
    error_message: str | None
    retry_count: int
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


@dataclass
class Sketch:
    """Эскиз (коллекция sketches в MongoDB). id имеет вид sk_<24 hex>."""
    id: str
    user_id: UUID
    source: str                 # extract | generation
    title: str | None
    status: str                 # active | deleted
    result_png: str             # S3-ключ
    thumbnail: str              # S3-ключ
    width: int
    height: int
    model: str
    latency_ms: int
    created_at: datetime
    prompt: str | None = None
    style: str | None = None
    custom_style: str | None = None
