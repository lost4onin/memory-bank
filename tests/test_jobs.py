import io
import os
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image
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
    StoredImage,
    User,
)
from memory_bank.images.storage import DATABASE, UsageLedger
from memory_bank.images.store import DatabaseImageStore
from memory_bank.jobs import StepResult, daily_steps, run_daily
from memory_bank.main import create_app
from memory_bank.questions.tones import Tone
from memory_bank.settings import Settings
from memory_bank.today import TodayService
from tests.fakes import photos_for, todays_assignment

NOW = datetime(2026, 12, 3, 7, 0, tzinfo=UTC)
CIPHER = EnvelopeCipher({1: bytes(range(32))}, current_key_id=1)
STEPS = daily_steps(DatabaseImageStore, DATABASE, CIPHER, None, None)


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
        display_name="ada",
        created_at=NOW - timedelta(days=500),
    )
    db.add(user)
    db.flush()
    return user


def _answer(db: Session, user: User, at: datetime) -> None:
    assert isinstance(
        AnswerService(db, user, at, CIPHER, photos_for(db, CIPHER)).save(
            "x", uuid.uuid4(), todays_assignment(db, user, at)
        ),
        Saved,
    )


def test_answers_leave_exactly_at_366_days(engine: Engine, db: Session, ada: User) -> None:
    _answer(db, ada, NOW - timedelta(days=366))
    _answer(db, ada, NOW - timedelta(days=365))
    db.commit()
    run_daily(make_session_factory(engine), NOW, STEPS)
    assert _count(db, Answer) == 1


def test_old_days_go_too_but_recent_skips_stay(engine: Engine, db: Session, ada: User) -> None:
    TodayService(db, ada, NOW - timedelta(days=368)).skip()
    TodayService(db, ada, NOW - timedelta(days=2)).skip()
    db.commit()
    run_daily(make_session_factory(engine), NOW, STEPS)
    assert list(db.scalars(select(Assignment.assigned_on))) == [date(2026, 12, 1)]


def test_stale_rate_limit_windows_are_swept(engine: Engine, db: Session) -> None:
    db.add(RateLimit(key="old", window_start=NOW - timedelta(days=2), count=3))
    db.add(RateLimit(key="new", window_start=NOW - timedelta(minutes=5), count=3))
    db.commit()
    run_daily(make_session_factory(engine), NOW, STEPS)
    assert list(db.scalars(select(RateLimit.key))) == ["new"]


def test_a_second_trigger_the_same_day_does_nothing_twice(engine: Engine, db: Session) -> None:
    sessions = make_session_factory(engine)
    first = run_daily(sessions, NOW, STEPS)
    again = run_daily(sessions, NOW + timedelta(hours=1), STEPS)
    assert {r.status for r in first} == {"done"}
    assert {r.status for r in again} == {"skipped"}
    assert _count(db, JobRun) == len(STEPS)


@pytest.mark.postgres
@pytest.mark.skipif("TEST_DATABASE_URL" not in os.environ, reason="SQLite has no row locks")
def test_a_trigger_landing_mid_step_leaves_it_alone(engine: Engine, db: Session) -> None:
    sessions = make_session_factory(engine)
    echoes: list[StepResult] = []

    def nudge(_: Session, now: datetime) -> str:
        if not echoes:  # the cron fires again while the first run is still sending
            echoes.extend(run_daily(sessions, now, {"nudge": nudge}))
        return "sent=1"

    assert run_daily(sessions, NOW, {"nudge": nudge}) == [StepResult("nudge", "done", "sent=1")]
    assert echoes == [StepResult("nudge", "skipped", "already running")]
    assert db.scalar(select(JobRun.status)) == "done"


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


def _photo_answer(db: Session, user: User, at: datetime) -> None:
    out = io.BytesIO()
    Image.new("RGB", (300, 200), "plum").save(out, "PNG")
    service = AnswerService(db, user, at, CIPHER, photos_for(db, CIPHER))
    assert isinstance(
        service.save("", uuid.uuid4(), todays_assignment(db, user, at), out.getvalue()), Saved
    )


def test_expired_photos_leave_and_free_their_space(engine: Engine, db: Session, ada: User) -> None:
    _photo_answer(db, ada, NOW - timedelta(days=366))
    _photo_answer(db, ada, NOW - timedelta(days=365))
    db.commit()
    before = UsageLedger(db, DATABASE).of_user(ada.id)
    assert before.count == 2
    results = run_daily(make_session_factory(engine), NOW, STEPS)
    assert results[0].detail == "photos=1 held=0"
    db.expire_all()
    after = UsageLedger(db, DATABASE).of_user(ada.id)
    assert after.count == 1
    assert 0 < after.bytes < before.bytes
    assert _count(db, StoredImage) == 1
    assert _count(db, Answer) == 1


def test_the_storage_report_warns_once_uploads_have_paused(
    engine: Engine, db: Session, ada: User, caplog: pytest.LogCaptureFixture
) -> None:
    db.commit()
    report = {"report_storage": STEPS["report_storage"]}
    quiet = run_daily(make_session_factory(engine), NOW, report)
    assert quiet[0].detail == f"bytes=0 pause_at={DATABASE.pause_at} photos=0"
    assert "photo uploads paused" not in caplog.text
    UsageLedger(db, DATABASE).charge(ada.id, DATABASE.pause_at, NOW)
    db.commit()
    run_daily(make_session_factory(engine), NOW + timedelta(days=1), report)
    assert "photo uploads paused" in caplog.text
