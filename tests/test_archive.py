import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from memory_bank.answers import AnswerService, Saved
from memory_bank.archive import PREVIEW, Archive
from memory_bank.crypto import EnvelopeCipher
from memory_bank.db.models import Question, QuestionSource, QuestionStatus, User
from memory_bank.questions.tones import Tone
from memory_bank.today import TodayService
from tests.fakes import photos_for, todays_assignment

NOW = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
CIPHER = EnvelopeCipher({1: bytes(range(32))}, current_key_id=1)


def _user(db: Session, name: str) -> User:
    user = User(
        id=uuid.uuid4(),
        provider="dev",
        provider_user_id=name,
        display_name=name,
        created_at=NOW - timedelta(days=400),
    )
    db.add(user)
    db.flush()
    return user


@pytest.fixture
def ada(db: Session) -> User:
    for n, tone in enumerate([Tone.SINCERE, Tone.FUNNY, Tone.HORROR] * 3):
        db.add(
            Question(
                text=f"Question number {n}?",
                tone=tone,
                source=QuestionSource.SEED,
                status=QuestionStatus.ACTIVE,
                created_at=NOW,
            )
        )
    return _user(db, "ada")


def _answer(db: Session, user: User, at: datetime, text: str) -> None:
    saved = AnswerService(db, user, at, CIPHER, photos_for(db, CIPHER)).save(
        text, uuid.uuid4(), todays_assignment(db, user, at)
    )
    assert isinstance(saved, Saved)


def _archive(db: Session, user: User) -> Archive:
    return Archive(db, user, NOW, CIPHER)


def test_months_come_newest_first_with_their_entries(db: Session, ada: User) -> None:
    _answer(db, ada, NOW - timedelta(days=5), "late November")
    _answer(db, ada, NOW - timedelta(days=1), "early December")
    TodayService(db, ada, NOW - timedelta(days=2)).skip()
    months = _archive(db, ada).months()
    assert [m.first_day for m in months] == [date(2026, 12, 1), date(2026, 11, 1)]
    december = months[0].entries
    assert [(e.day, e.skipped, e.text) for e in december] == [
        (date(2026, 12, 2), False, "early December"),
        (date(2026, 12, 1), True, ""),
    ]
    assert [e.text for e in months[1].entries] == ["late November"]


def test_expiry_counts_down_in_days(db: Session, ada: User) -> None:
    _answer(db, ada, NOW - timedelta(days=365), "almost gone")
    _answer(db, ada, NOW, "fresh")
    entries = _archive(db, ada).entries()
    assert [e.expires_in_days for e in entries] == [366, 1]


def test_a_pending_day_is_not_in_the_archive(db: Session, ada: User) -> None:
    TodayService(db, ada, NOW).get()
    assert _archive(db, ada).entries() == []


def test_long_answers_get_a_short_preview(db: Session, ada: User) -> None:
    _answer(db, ada, NOW, "x" * 500)
    entry = _archive(db, ada).entries()[0]
    assert len(entry.preview) == PREVIEW
    assert entry.preview.endswith("…")
    assert entry.text == "x" * 500


def test_nobody_else_is_in_my_archive(db: Session, ada: User) -> None:
    _answer(db, ada, NOW, "mine")
    bob = _user(db, "bob")
    assert _archive(db, bob).entries() == []


def test_a_year_and_a_day_later_it_is_gone(db: Session, ada: User) -> None:
    _answer(db, ada, NOW - timedelta(days=366), "too old")
    assert _archive(db, ada).entries() == []


def test_search_looks_in_questions_and_answers_ignoring_case(db: Session, ada: User) -> None:
    _answer(db, ada, NOW - timedelta(days=1), "The cat was called BISCUIT")
    _answer(db, ada, NOW, "Pancakes")
    archive = _archive(db, ada)
    assert [e.text for m in archive.months("biscuit") for e in m.entries] == [
        "The cat was called BISCUIT"
    ]
    assert len([e for m in archive.months("question number") for e in m.entries]) == 2
    assert archive.months("nowhere") == []


def test_one_entry_by_id_for_its_owner_only(db: Session, ada: User) -> None:
    _answer(db, ada, NOW, "Biscuit")
    answer_id = _archive(db, ada).entries()[0].answer_id
    assert answer_id is not None
    entry = _archive(db, ada).entry(answer_id)
    assert entry is not None
    assert entry.text == "Biscuit"
    assert _archive(db, _user(db, "bob")).entry(answer_id) is None
    assert _archive(db, ada).entry(uuid.uuid4()) is None


def test_a_year_ago_today_finds_last_years_answer(db: Session, ada: User) -> None:
    _answer(db, ada, datetime(2025, 12, 3, 20, 0, tzinfo=UTC), "last year")
    _answer(db, ada, NOW - timedelta(days=1), "yesterday")
    found = _archive(db, ada).year_ago()
    assert found is not None
    assert found.text == "last year"
    assert found.expires_in_days == 1


def test_no_year_ago_without_one(db: Session, ada: User) -> None:
    _answer(db, ada, NOW - timedelta(days=1), "yesterday")
    assert _archive(db, ada).year_ago() is None


def test_a_leap_day_looks_back_to_the_28th(db: Session, ada: User) -> None:
    written = datetime(2027, 2, 28, 9, 0, tzinfo=UTC)
    _answer(db, ada, written, "leap")
    archive = Archive(db, ada, datetime(2028, 2, 29, 8, 0, tzinfo=UTC), CIPHER)
    found = archive.year_ago()
    assert found is not None
    assert found.expires_in_days == 0
