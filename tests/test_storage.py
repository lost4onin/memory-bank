import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from memory_bank.db.models import User
from memory_bank.images.pipeline import PhotoLimits
from memory_bank.images.storage import (
    DATABASE,
    MB,
    Meter,
    Refusal,
    StoragePlan,
    Usage,
    UsageLedger,
)

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
PLAN = StoragePlan(
    photo=PhotoLimits(long_edge=800, target_bytes=100, cap_bytes=100),
    user_quota=1_000,
    global_budget=2_500,
)


def _user(db: Session, name: str) -> uuid.UUID:
    user = User(id=uuid.uuid4(), display_name=name, created_at=NOW)
    db.add(user)
    db.flush()
    return user.id


@pytest.fixture
def ledger(db: Session) -> UsageLedger:
    return UsageLedger(db, PLAN)


def test_nobody_has_used_anything_yet(db: Session, ledger: UsageLedger) -> None:
    ada = _user(db, "ada")
    assert ledger.of_user(ada) == Usage(0, 0)
    assert ledger.overall() == Usage(0, 0)
    assert not ledger.paused()


def test_charge_and_release_move_the_user_and_the_global_rows(
    db: Session, ledger: UsageLedger
) -> None:
    ada, bob = _user(db, "ada"), _user(db, "bob")
    ledger.charge(ada, 300, NOW)
    ledger.charge(ada, 200, NOW)
    ledger.charge(bob, 50, NOW)
    ledger.release(ada, 300, NOW)
    assert ledger.of_user(ada) == Usage(200, 1)
    assert ledger.of_user(bob) == Usage(50, 1)
    assert ledger.overall() == Usage(250, 2)


def test_the_meter_fills_up_and_stops_at_full(db: Session) -> None:
    ada, ledger = _user(db, "ada"), UsageLedger(db, DATABASE)
    assert ledger.meter(ada) == Meter(used_mb=0, quota_mb=8, percent=0)
    ledger.charge(ada, 2 * MB, NOW)
    assert ledger.meter(ada) == Meter(used_mb=2, quota_mb=8, percent=25)
    ledger.charge(ada, 7 * MB, NOW)
    assert ledger.meter(ada).percent == 100


def test_a_photo_past_the_user_quota_is_refused(db: Session, ledger: UsageLedger) -> None:
    ada = _user(db, "ada")
    ledger.charge(ada, 900, NOW)
    assert ledger.admit(ada, 100) is None
    assert ledger.admit(ada, 101) is Refusal.OVER_QUOTA


def test_uploads_pause_for_everyone_at_80_percent_of_the_budget(
    db: Session, ledger: UsageLedger
) -> None:
    users = [_user(db, name) for name in ("ada", "bob", "cy")]
    for user in users[:2]:
        ledger.charge(user, 1_000, NOW)
    assert PLAN.pause_at == 2_000
    assert ledger.paused()
    assert ledger.admit(users[2], 1) is Refusal.PAUSED


def test_the_database_plan_keeps_photos_well_inside_the_free_database() -> None:
    assert DATABASE.global_budget <= 0.4 * 1024**3
    assert DATABASE.photo.long_edge == 800
    assert DATABASE.photo.cap_bytes == 120 * 1024
    assert DATABASE.user_quota == 8 * 1024 * 1024
