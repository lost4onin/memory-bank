import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from memory_bank.auth.sessions import LIFETIME, SessionStore
from memory_bank.db.engine import make_session_factory
from memory_bank.db.models import SessionRow, User
from tests.fakes import FakeClock

NOW = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(NOW)


@pytest.fixture
def store(engine: Engine, clock: FakeClock) -> SessionStore:
    return SessionStore(make_session_factory(engine), clock, b"s" * 32)


@pytest.fixture
def user_id(db: Session) -> uuid.UUID:
    user = User(
        id=uuid.uuid4(), provider="dev", provider_user_id="ada", display_name="Ada", created_at=NOW
    )
    db.add(user)
    db.commit()
    return user.id


def test_a_started_session_resolves_to_its_user(store: SessionStore, user_id: uuid.UUID) -> None:
    assert store.user_for(store.start(user_id)) == user_id


def test_the_table_never_holds_the_raw_token(
    store: SessionStore, user_id: uuid.UUID, db: Session
) -> None:
    token = store.start(user_id).partition(".")[0]
    assert db.scalar(select(SessionRow.id)) != token


@pytest.mark.parametrize("cookie", ["", "nonsense", "abc.def", ".", "abc."])
def test_garbage_cookies_resolve_to_nobody(store: SessionStore, cookie: str) -> None:
    assert store.user_for(cookie) is None


def test_a_forged_signature_is_refused(store: SessionStore, user_id: uuid.UUID) -> None:
    token = store.start(user_id).partition(".")[0]
    assert store.user_for(f"{token}.{'0' * 64}") is None


def test_another_secret_cannot_read_the_cookie(
    engine: Engine, clock: FakeClock, store: SessionStore, user_id: uuid.UUID
) -> None:
    other = SessionStore(make_session_factory(engine), clock, b"t" * 32)
    assert other.user_for(store.start(user_id)) is None


def test_sessions_expire(store: SessionStore, user_id: uuid.UUID, clock: FakeClock) -> None:
    cookie = store.start(user_id)
    clock.advance(LIFETIME - timedelta(seconds=1))
    assert store.user_for(cookie) == user_id
    clock.advance(timedelta(seconds=1))
    assert store.user_for(cookie) is None


def test_login_rotates_the_session(store: SessionStore, user_id: uuid.UUID, db: Session) -> None:
    first = store.start(user_id)
    second = store.start(user_id, replacing=first)
    assert second != first
    assert store.user_for(first) is None
    assert store.user_for(second) == user_id
    assert db.scalar(select(func.count()).select_from(SessionRow)) == 1


def test_ending_a_session_deletes_its_row(
    store: SessionStore, user_id: uuid.UUID, db: Session
) -> None:
    cookie = store.start(user_id)
    store.end(cookie)
    assert store.user_for(cookie) is None
    assert db.scalar(select(func.count()).select_from(SessionRow)) == 0


def test_ending_a_garbage_cookie_is_harmless(store: SessionStore) -> None:
    store.end("nonsense")
