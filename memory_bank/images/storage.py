"""Photo storage budget: how much one user and everyone together may keep, and the
`storage_usage` ledger that tracks it in the same transaction as each upload and delete."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from memory_bank.db.models import StorageUsage
from memory_bank.images.pipeline import PhotoLimits

MB = 1024 * 1024
GLOBAL_SCOPE = "global"


@dataclass(frozen=True)
class StoragePlan:
    photo: PhotoLimits
    user_quota: int
    global_budget: int
    pause_ratio: float = 0.8

    @property
    def pause_at(self) -> int:
        """New uploads stop for everyone at this many bytes; text keeps working."""
        return int(self.global_budget * self.pause_ratio)


# Photos as encrypted rows in Postgres. Neon's free plan gives 1 GB per project
# (read 2026-12-05); photos may use at most 40% of it so text and system tables never starve.
DATABASE = StoragePlan(
    photo=PhotoLimits(long_edge=800, target_bytes=120 * 1024, cap_bytes=120 * 1024),
    user_quota=8 * MB,
    global_budget=400 * MB,
)

# Photos in a private Vercel Blob store, at the spec's full size. Hobby includes 1 GB of Blob
# storage (read 2026-12-09) and the store holds nothing else; uploads pause at 80% of it.
BLOB = StoragePlan(
    photo=PhotoLimits(long_edge=1280, target_bytes=250 * 1024, cap_bytes=400 * 1024),
    user_quota=25 * MB,
    global_budget=1024 * MB,
)


class Refusal(StrEnum):
    OVER_QUOTA = "over_quota"
    PAUSED = "paused"


@dataclass(frozen=True)
class Usage:
    bytes: int
    count: int


@dataclass(frozen=True)
class Meter:
    """A user's photo space, as the pages show it."""

    used_mb: float
    quota_mb: int
    percent: int


class UsageLedger:
    def __init__(self, db: Session, plan: StoragePlan) -> None:
        self._db = db
        self._plan = plan

    def _row(self, scope: str) -> Usage:
        row = self._db.get(StorageUsage, scope)
        return Usage(0, 0) if row is None else Usage(row.image_bytes, row.image_count)

    def of_user(self, user_id: uuid.UUID) -> Usage:
        return self._row(str(user_id))

    def meter(self, user_id: uuid.UUID) -> Meter:
        used, quota = self.of_user(user_id).bytes, self._plan.user_quota
        return Meter(used / MB, quota // MB, min(100, round(100 * used / quota)))

    def overall(self) -> Usage:
        return self._row(GLOBAL_SCOPE)

    def paused(self) -> bool:
        return self.overall().bytes >= self._plan.pause_at

    def admit(self, user_id: uuid.UUID, size: int) -> Refusal | None:
        """Whether a photo of `size` stored bytes may be added now."""
        if self.overall().bytes + size > self._plan.pause_at:
            return Refusal.PAUSED
        if self.of_user(user_id).bytes + size > self._plan.user_quota:
            return Refusal.OVER_QUOTA
        return None

    def charge(self, user_id: uuid.UUID, size: int, now: datetime) -> None:
        self._add(user_id, size, 1, now)

    def release(self, user_id: uuid.UUID, size: int, now: datetime) -> None:
        self._add(user_id, -size, -1, now)

    def forget(self, user_id: uuid.UUID, now: datetime) -> None:
        """The account is going: everything it held comes off the global total too."""
        held = self.of_user(user_id)
        if held != Usage(0, 0):
            self._add(user_id, -held.bytes, -held.count, now)

    def _add(self, user_id: uuid.UUID, size: int, count: int, now: datetime) -> None:
        for scope, owner in ((str(user_id), user_id), (GLOBAL_SCOPE, None)):
            if not self._bump(scope, size, count, now):
                try:
                    with self._db.begin_nested():
                        self._db.add(
                            StorageUsage(
                                scope=scope,
                                user_id=owner,
                                image_bytes=max(0, size),
                                image_count=max(0, count),
                                updated_at=now,
                            )
                        )
                except IntegrityError:  # a parallel upload created the row first
                    self._bump(scope, size, count, now)

    def _bump(self, scope: str, size: int, count: int, now: datetime) -> bool:
        exists = self._db.scalar(select(StorageUsage.scope).where(StorageUsage.scope == scope))
        if exists is None:
            return False
        self._db.execute(
            update(StorageUsage)
            .where(StorageUsage.scope == scope)
            .values(
                image_bytes=StorageUsage.image_bytes + size,
                image_count=StorageUsage.image_count + count,
                updated_at=now,
            )
            .execution_options(synchronize_session="fetch")
        )
        return True
