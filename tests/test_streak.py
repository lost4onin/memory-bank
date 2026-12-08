import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from memory_bank.db.models import (
    Answer,
    AnswerKind,
    Assignment,
    Question,
    QuestionSource,
    QuestionStatus,
    User,
)
from memory_bank.db.repos import Assignments
from memory_bank.main import create_app
from memory_bank.questions.tones import Tone
from memory_bank.settings import Settings
from memory_bank.streak import HISTORY_DAYS, MAP_WEEKS, Day, Logged, streak
from tests.web import signed_in

TODAY = date(2026, 12, 9)  # a Wednesday


def _days(*marks: str) -> list[Logged]:
    """One mark per day ending today: a answered, s skipped, - nothing logged."""
    start = TODAY - timedelta(days=len(marks) - 1)
    return [
        Logged(start + timedelta(days=n), mark == "a", mark == "s")
        for n, mark in enumerate(marks)
        if mark != "-"
    ]


def test_answered_days_in_a_row_make_the_streak() -> None:
    result = streak(TODAY, TODAY - timedelta(days=9), _days("a", "a", "a"))
    assert result.current == 3
    assert result.longest == 3


def test_today_still_open_does_not_break_the_run() -> None:
    result = streak(TODAY, TODAY - timedelta(days=9), _days("a", "a", "-"))
    assert result.current == 2
    assert result.weeks[-1][TODAY.weekday()].status is Day.OPEN


@pytest.mark.parametrize("breaker", ["s", "-"])
def test_a_skip_or_a_missed_day_starts_again_from_zero(breaker: str) -> None:
    result = streak(TODAY, TODAY - timedelta(days=9), _days("a", "a", "a", breaker, "a"))
    assert result.current == 1
    assert result.longest == 3


def test_skipping_today_ends_the_run_at_once() -> None:
    assert streak(TODAY, TODAY - timedelta(days=9), _days("a", "a", "s")).current == 0


def test_missed_days_count_only_since_joining_and_not_skips_or_today() -> None:
    joined = TODAY - timedelta(days=4)
    result = streak(TODAY, joined, _days("a", "a", "a", "a", "a", "-", "s", "a", "-", "-"))
    # Joined five days ago: missed, skipped, answered, missed, today open.
    assert result.missed == 2


def test_only_the_last_year_counts() -> None:
    joined = TODAY - timedelta(days=HISTORY_DAYS + 30)
    logged = _days(*(["a"] * 40 + ["-"] * (HISTORY_DAYS - 1)))
    result = streak(TODAY, joined, [*logged, *_days("a")])
    # Of the forty answered days only the oldest edge of the window is left, plus today.
    assert result.longest == 1
    assert result.missed == HISTORY_DAYS - 2


def test_the_map_is_twelve_weeks_from_monday_with_the_future_and_the_past_blank() -> None:
    result = streak(TODAY, TODAY - timedelta(days=2), _days("a", "s", "a"))
    assert len(result.weeks) == MAP_WEEKS
    assert all(len(week) == 7 for week in result.weeks)
    assert result.weeks[0][0].day.weekday() == 0
    assert [cell.status for cell in result.weeks[-1]] == [
        Day.ANSWERED,
        Day.SKIPPED,
        Day.ANSWERED,
        *[Day.BLANK] * 4,
    ]
    assert result.weeks[0][0].status is Day.BLANK


def _user(db: Session, name: str, joined: datetime) -> User:
    user = User(
        id=uuid.uuid4(), provider="dev", provider_user_id=name, display_name=name, created_at=joined
    )
    db.add(user)
    db.flush()
    return user


def _assign(db: Session, user: User, day: date, *, answered: bool, skipped: bool = False) -> None:
    question = Question(
        text=f"Question {uuid.uuid4()}?",
        tone=Tone.SINCERE,
        source=QuestionSource.SEED,
        status=QuestionStatus.ACTIVE,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    db.add(question)
    db.flush()
    at = datetime.combine(day, datetime.min.time(), UTC)
    row = Assignment(
        user_id=user.id,
        question_id=question.id,
        assigned_on=day,
        skipped_at=at if skipped else None,
    )
    db.add(row)
    db.flush()
    if answered:
        db.add(
            Answer(
                id=uuid.uuid4(),
                user_id=user.id,
                question_id=question.id,
                assignment_id=row.id,
                kind=AnswerKind.TEXT,
                text_ciphertext=b"x",
                created_at=at,
                expires_at=at + timedelta(days=366),
            )
        )
    db.flush()


def test_the_log_sees_only_its_own_user_and_window(db: Session) -> None:
    joined = datetime(2026, 1, 1, tzinfo=UTC)
    ada, bob = _user(db, "ada", joined), _user(db, "bob", joined)
    _assign(db, ada, TODAY, answered=True)
    _assign(db, ada, TODAY - timedelta(days=1), answered=False, skipped=True)
    _assign(db, ada, TODAY - timedelta(days=30), answered=True)
    _assign(db, bob, TODAY - timedelta(days=2), answered=True)
    logged = Assignments(db, ada.id).log(TODAY - timedelta(days=7))
    assert sorted(logged, key=lambda entry: entry.day) == [
        Logged(TODAY - timedelta(days=1), answered=False, skipped=True),
        Logged(TODAY, answered=True, skipped=False),
    ]


@pytest.mark.usefixtures("engine")
def test_today_wears_the_pill_and_the_streak_page_explains_it(settings: Settings) -> None:
    client = signed_in(create_app(settings))
    today = client.get("/today").text
    assert 'class="streak-pill" href="/streak"' in today
    assert "Streak: 0 days in a row" in today
    page = client.get("/streak")
    assert page.status_code == 200
    assert "Last 12 weeks" in page.text
    assert page.text.count('<li class="day day-') == 7 * MAP_WEEKS
    assert "day-open" in page.text
    assert 'href="/streak"' in client.get("/menu").text
