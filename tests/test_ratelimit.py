from datetime import UTC, datetime, timedelta

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select

from memory_bank.db.engine import make_session_factory
from memory_bank.db.models import RateLimit
from memory_bank.main import create_app
from memory_bank.security.ratelimit import Limit, SqlRateLimiter, client_address, limit_by_address
from memory_bank.settings import Settings
from tests.fakes import FakeClock

START = datetime(2026, 12, 1, 9, 0, 0, tzinfo=UTC)
THREE_A_MINUTE = Limit("test", 3, timedelta(minutes=1))


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(START)


@pytest.fixture
def limiter(engine: Engine, clock: FakeClock) -> SqlRateLimiter:
    return SqlRateLimiter(make_session_factory(engine), clock)


def test_allows_up_to_the_limit_then_refuses(limiter: SqlRateLimiter) -> None:
    decisions = [limiter.hit("k", THREE_A_MINUTE) for _ in range(4)]
    assert [d.allowed for d in decisions] == [True, True, True, False]
    assert decisions[-1].retry_after_seconds == 60


def test_a_new_window_starts_fresh(limiter: SqlRateLimiter, clock: FakeClock) -> None:
    for _ in range(4):
        limiter.hit("k", THREE_A_MINUTE)
    clock.advance(timedelta(seconds=45))
    assert limiter.hit("k", THREE_A_MINUTE).retry_after_seconds == 15
    clock.advance(timedelta(seconds=15))
    assert limiter.hit("k", THREE_A_MINUTE).allowed


def test_keys_and_limit_names_do_not_share_counters(limiter: SqlRateLimiter) -> None:
    for _ in range(3):
        limiter.hit("a", THREE_A_MINUTE)
    assert limiter.hit("b", THREE_A_MINUTE).allowed
    assert limiter.hit("a", Limit("other", 3, timedelta(minutes=1))).allowed
    assert not limiter.hit("a", THREE_A_MINUTE).allowed


def test_route_dependency_answers_429_with_retry_after(settings: Settings, engine: Engine) -> None:
    app = create_app(settings)

    @app.get("/limited", dependencies=[Depends(limit_by_address(THREE_A_MINUTE))])
    def limited() -> str:
        return "ok"

    client = TestClient(app)
    statuses = [client.get("/limited").status_code for _ in range(4)]
    assert statuses == [200, 200, 200, 429]
    refused = client.get("/limited")
    assert refused.json()["error"]["kind"] == "rate_limited"
    assert int(refused.headers["Retry-After"]) >= 1
    with engine.connect() as connection:
        keys = connection.scalars(select(RateLimit.key)).all()
    assert keys
    assert all("testclient" not in key and "127.0.0.1" not in key for key in keys)


class _Request:
    def __init__(self, headers: dict[str, str], host: str | None = "10.0.0.1") -> None:
        self.headers = headers
        self.client = type("C", (), {"host": host})() if host else None


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ({"x-real-ip": "203.0.113.9"}, "203.0.113.9"),
        ({"x-real-ip": "2001:db8:1:2:aaaa::1"}, "2001:db8:1:2::/64"),
        ({"x-real-ip": "not an ip"}, "unknown"),
        ({}, "10.0.0.1"),
    ],
)
def test_client_address(headers: dict[str, str], expected: str) -> None:
    assert client_address(_Request(headers)) == expected  # type: ignore[arg-type]
