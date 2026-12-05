import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from memory_bank.answers import AnswerService, Saved
from memory_bank.crypto import EnvelopeCipher
from memory_bank.db.engine import make_session_factory
from memory_bank.db.models import (
    Answer,
    Assignment,
    Base,
    JobRun,
    Question,
    QuestionSource,
    QuestionStatus,
    RateLimit,
    User,
)
from memory_bank.jobs import STEPS, run_daily
from memory_bank.main import create_app
from memory_bank.questions.tones import Tone
from memory_bank.settings import Settings
from memory_bank.today import TodayService
from tests.fakes import photos_for

NOW = datetime(2026, 12, 3, 7, 0, tzinfo=UTC)
CIPHER = EnvelopeCipher({1: bytes(range(32))}, current_key_id=1)


def _count(db: Session, model: type[Base]) -> int:
    db.expire_all()
    return db.scalar(select(func.count()).select_from(model)) or 0


@pytest.fixture
def ada(db: Session) -> User:
    for n in range(3):
        db.add(
            Question(
                text=f"Question {n}?",
                tone=Tone.SINCERE,
                source=QuestionSource.SEED,
                status=QuestionStatus.ACTIVE,
                created_at=NOW,
            )
        )
    user = User(
        id=uuid.uuid4(),
        provider="dev",
        provider_user_id="ada",
        display_name="ada",
        created_at=NOW - timedelta(days=500),
    )
    db.add(user)
    db.flush()
    return user


def _answer(db: Session, user: User, at: datetime) -> None:
    assert isinstance(
        AnswerService(db, user, at, CIPHER, photos_for(db, CIPHER)).save("x", uuid.uuid4()), Saved
    )


def test_answers_leave_exactly_at_366_days(engine: Engine, db: Session, ada: User) -> None:
    _answer(db, ada, NOW - timedelta(days=366))
    _answer(db, ada, NOW - timedelta(days=365))
    db.commit()
    run_daily(make_session_factory(engine), NOW)
    assert _count(db, Answer) == 1


def test_old_days_go_too_but_recent_skips_stay(engine: Engine, db: Session, ada: User) -> None:
    TodayService(db, ada, NOW - timedelta(days=368)).skip()
    TodayService(db, ada, NOW - timedelta(days=2)).skip()
    db.commit()
    run_daily(make_session_factory(engine), NOW)
    assert list(db.scalars(select(Assignment.assigned_on))) == [date(2026, 12, 1)]


def test_stale_rate_limit_windows_are_swept(engine: Engine, db: Session) -> None:
    db.add(RateLimit(key="old", window_start=NOW - timedelta(days=2), count=3))
    db.add(RateLimit(key="new", window_start=NOW - timedelta(minutes=5), count=3))
    db.commit()
    run_daily(make_session_factory(engine), NOW)
    assert list(db.scalars(select(RateLimit.key))) == ["new"]


def test_a_second_trigger_the_same_day_does_nothing_twice(engine: Engine, db: Session) -> None:
    sessions = make_session_factory(engine)
    first = run_daily(sessions, NOW)
    again = run_daily(sessions, NOW + timedelta(hours=1))
    assert {r.status for r in first} == {"done"}
    assert {r.status for r in again} == {"skipped"}
    assert _count(db, JobRun) == len(STEPS)


def test_a_failed_step_is_recorded_and_retried(engine: Engine, db: Session) -> None:
    calls: list[str] = []

    def flaky(_: Session, __: datetime) -> str:
        calls.append("x")
        if len(calls) == 1:
            raise RuntimeError("upstream napping")
        return "ok"

    sessions = make_session_factory(engine)
    steps = {"flaky": flaky, "purge_rate_limits": STEPS["purge_rate_limits"]}
    first = run_daily(sessions, NOW, steps)
    assert [r.status for r in first] == ["failed", "done"]
    assert db.scalar(select(JobRun.status).where(JobRun.job == "flaky")) == "failed"
    second = run_daily(sessions, NOW, steps)
    assert [r.status for r in second] == ["done", "skipped"]


def _cron_app(settings: Settings) -> TestClient:
    return TestClient(create_app(settings.model_copy(update={"cron_secret": SecretStr("c" * 20)})))


def test_the_endpoint_wants_the_exact_bearer(settings: Settings, engine: Engine) -> None:
    client = _cron_app(settings)
    assert client.get("/cron/daily").status_code == 401
    assert client.get("/cron/daily", headers={"authorization": "Bearer nope"}).status_code == 401
    response = client.get("/cron/daily", headers={"authorization": "Bearer " + "c" * 20})
    assert response.status_code == 200
    assert [s["name"] for s in response.json()["steps"]] == list(STEPS)


def test_without_a_secret_the_endpoint_stays_shut(settings: Settings, engine: Engine) -> None:
    response = TestClient(create_app(settings)).get(
        "/cron/daily", headers={"authorization": "Bearer None"}
    )
    assert response.status_code == 401
