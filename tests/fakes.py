"""In-memory реализации портов для юнит-тестов сервисов."""
from __future__ import annotations

from dataclasses import replace
from uuid import UUID

from app.domain.entities import Profile, RefreshToken, SketchSummary, User
from app.domain.errors import EmailTaken


class FakeHasher:
    def hash(self, password: str) -> str:
        return "hashed:" + password

    def verify(self, password: str, hashed: str) -> bool:
        return hashed == "hashed:" + password


class FakeUserRepo:
    def __init__(self):
        self.items: dict[UUID, User] = {}

    def get_by_email(self, email):
        return next((u for u in self.items.values() if u.email == email), None)

    def get_by_id(self, user_id):
        return self.items.get(user_id)

    def add(self, user):
        if self.get_by_email(user.email):
            raise EmailTaken()
        self.items[user.id] = user
        return user


class FakeProfileRepo:
    def __init__(self):
        self.items: dict[UUID, Profile] = {}

    def get(self, user_id):
        return self.items.get(user_id)

    def upsert(self, user_id, patch):
        current = self.items.get(user_id) or Profile(user_id=user_id)
        self.items[user_id] = replace(current, **patch)
        return self.items[user_id]


class FakeTokenRepo:
    def __init__(self):
        self.items: dict[UUID, RefreshToken] = {}

    def add(self, token):
        self.items[token.id] = token

    def get_by_hash(self, token_hash):
        return next((t for t in self.items.values() if t.token_hash == token_hash), None)

    def revoke(self, token_id):
        token = self.items[token_id]
        if token.revoked:
            return False
        token.revoked = True
        return True


class FakeSketchRepo:
    def __init__(self, items: list[SketchSummary] | None = None):
        self.items = items or []

    def list_by_user(self, user_id, page, limit):
        start = (page - 1) * limit
        return self.items[start:start + limit], len(self.items)


class FakeJobRepo:
    def __init__(self):
        self.items = {}
        self.saves = 0

    def add(self, job):
        self.items[job.id] = job
        return job

    def get(self, job_id):
        return self.items.get(job_id)

    def save(self, job):
        self.items[job.id] = job
        self.saves += 1
        return job


class RecordingPublisher:
    def __init__(self):
        self.events = []

    def publish(self, job):
        from app.services.events import job_event
        self.events.append(job_event(job))


class RecordingDispatcher:
    def __init__(self, fail=False, log=None):
        self.dispatched = []
        self.fail = fail
        self.log = log if log is not None else []

    def dispatch(self, job):
        self.log.append("dispatch")
        if self.fail:
            raise ConnectionError("broker down")
        self.dispatched.append(job)


class FakeSketchStore:
    """In-memory SketchRepo с add/get/list (для TB-03)."""

    def __init__(self, fail_add=0):
        self.docs = {}
        self.add_calls = 0
        self.fail_add = fail_add          # сколько первых вызовов add() должны упасть

    def add(self, sketch):
        from app.domain.errors import SketchStoreUnavailable
        self.add_calls += 1
        if self.fail_add > 0:
            self.fail_add -= 1
            raise SketchStoreUnavailable()
        self.docs.setdefault(sketch.id, sketch)   # идемпотентно, как в MongoSketchRepo

    def get(self, sketch_id):
        return self.docs.get(sketch_id)

    def list_by_user(self, user_id, page, limit):
        mine = sorted((s for s in self.docs.values() if s.user_id == user_id and s.status == "active"),
                      key=lambda s: s.created_at, reverse=True)
        from app.domain.entities import SketchSummary
        items = [SketchSummary(s.id, s.title, s.source, s.thumbnail, s.created_at)
                 for s in mine[(page - 1) * limit:page * limit]]
        return items, len(mine)
