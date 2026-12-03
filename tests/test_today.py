import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from memory_bank.db.models import (
    Answer,
    AnswerKind,
    Question,
    QuestionSource,
    QuestionStatus,
    Report,
    User,
)
from memory_bank.questions.tones import Tone
from memory_bank.today import TodayService, local_day

NOW = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)


def _question(db: Session, text: str, tone: Tone = Tone.SINCERE) -> Question:
    question = Question(
        text=text,
        tone=tone,
        source=QuestionSource.SEED,
        status=QuestionStatus.ACTIVE,
        created_at=NOW,
    )
    db.add(question)
    db.flush()
    return question


@pytest.fixture
def user(db: Session) -> User:
    user = User(
        id=uuid.uuid4(), provider="dev", provider_user_id="ada", display_name="Ada", created_at=NOW
    )
    db.add(user)
    db.flush()
    return user


@pytest.fixture
def two_questions(db: Session) -> list[Question]:
    return [_question(db, "What made you laugh?"), _question(db, "Who taught you to cook?")]


def test_the_first_visit_assigns_and_a_refresh_changes_nothing(
    db: Session, user: User, two_questions: list[Question]
) -> None:
    first = TodayService(db, user, NOW).get()
    again = TodayService(db, user, NOW + timedelta(hours=3)).get()
    assert first is not None
    assert first == again
    assert first.day == date(2026, 12, 3)
    assert (first.skipped, first.answered, first.reported) == (False, False, False)


def test_the_next_day_brings_a_new_question(
    db: Session, user: User, two_questions: list[Question]
) -> None:
    first = TodayService(db, user, NOW).get()
    second = TodayService(db, user, NOW + timedelta(days=1)).get()
    assert first is not None
    assert second is not None
    assert first.question_id != second.question_id


def test_no_question_fits_means_none(db: Session, user: User) -> None:
    _question(db, "Is the hallway longer at night?", Tone.HORROR)
    user.tone_setting = user.tone_setting.GENTLE
    assert TodayService(db, user, NOW).get() is None


def test_skip_marks_the_day_once(db: Session, user: User, two_questions: list[Question]) -> None:
    TodayService(db, user, NOW).skip()
    later = TodayService(db, user, NOW + timedelta(hours=1))
    later.skip()
    today = later.get()
    assert today is not None
    assert today.skipped


def test_an_answered_day_cannot_be_skipped(
    db: Session, user: User, two_questions: list[Question]
) -> None:
    service = TodayService(db, user, NOW)
    today = service.get()
    assert today is not None
    db.add(
        Answer(
            id=uuid.uuid4(),
            user_id=user.id,
            question_id=today.question_id,
            assignment_id=today.assignment_id,
            kind=AnswerKind.TEXT,
            text_ciphertext=b"x",
            created_at=NOW,
            expires_at=NOW + timedelta(days=366),
        )
    )
    service.skip()
    after = service.get()
    assert after is not None
    assert after.answered
    assert not after.skipped


def test_a_report_is_recorded_once_and_the_question_never_returns(
    db: Session, user: User, two_questions: list[Question]
) -> None:
    service = TodayService(db, user, NOW)
    service.report()
    service.report()
    reported = service.get()
    assert reported is not None
    assert reported.reported
    assert db.scalar(select(func.count()).select_from(Report)) == 1
    for days in range(1, 4):
        later = TodayService(db, user, NOW + timedelta(days=days)).get()
        assert later is not None
        assert later.question_id != reported.question_id


@pytest.mark.parametrize(
    ("moment", "zone", "expected"),
    [
        (datetime(2026, 12, 3, 23, 59, tzinfo=UTC), "UTC", date(2026, 12, 3)),
        (datetime(2026, 12, 3, 22, 59, tzinfo=UTC), "Africa/Lagos", date(2026, 12, 3)),
        (datetime(2026, 12, 3, 23, 0, tzinfo=UTC), "Africa/Lagos", date(2026, 12, 4)),
        (datetime(2026, 12, 3, 9, 0, tzinfo=UTC), "Pacific/Kiritimati", date(2026, 12, 3)),
        (datetime(2026, 12, 3, 10, 0, tzinfo=UTC), "Pacific/Kiritimati", date(2026, 12, 4)),
        (datetime(2026, 12, 3, 23, 30, tzinfo=UTC), "Not/AZone", date(2026, 12, 3)),
        (datetime(2026, 12, 3, 23, 30, tzinfo=UTC), "../etc", date(2026, 12, 3)),
    ],
)
def test_the_day_is_the_users_local_day(moment: datetime, zone: str, expected: date) -> None:
    assert local_day(moment, zone) == expected
