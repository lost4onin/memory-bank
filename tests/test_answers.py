import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from memory_bank.answers import MAX_TEXT, AnswerService, Saved, SaveError
from memory_bank.crypto import CryptoError, EnvelopeCipher
from memory_bank.db.models import Answer, Question, QuestionSource, QuestionStatus, User
from memory_bank.images.pipeline import Rejection
from memory_bank.images.storage import Refusal
from memory_bank.images.store import StoreUnavailable
from memory_bank.questions.tones import Tone
from memory_bank.today import TodayService
from tests.fakes import photos_for, todays_assignment

NOW = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
CIPHER = EnvelopeCipher({1: bytes(range(32))}, current_key_id=1)


def _user(db: Session, name: str) -> User:
    user = User(
        id=uuid.uuid4(), provider="dev", provider_user_id=name, display_name=name, created_at=NOW
    )
    db.add(user)
    db.flush()
    return user


@pytest.fixture
def ada(db: Session) -> User:
    db.add(
        Question(
            text="What was your cat called?",
            tone=Tone.SINCERE,
            source=QuestionSource.SEED,
            status=QuestionStatus.ACTIVE,
            created_at=NOW,
        )
    )
    return _user(db, "ada")


def _service(db: Session, user: User) -> AnswerService:
    return AnswerService(db, user, NOW, CIPHER, photos_for(db, CIPHER))


def _save(
    db: Session, user: User, text: str, key: uuid.UUID | None = None
) -> Saved | SaveError | Rejection | Refusal | StoreUnavailable:
    assignment_id = todays_assignment(db, user, NOW)
    return _service(db, user).save(text, key or uuid.uuid4(), assignment_id)


def _count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Answer)) or 0


def test_an_answer_is_sealed_for_its_owner_only(db: Session, ada: User) -> None:
    saved = _save(db, ada, "  Biscuit  ")
    assert isinstance(saved, Saved)
    row = db.get_one(Answer, saved.answer_id)
    assert row.text_ciphertext is not None
    assert b"Biscuit" not in row.text_ciphertext
    assert CIPHER.decrypt(ada.id, row.text_ciphertext) == b"Biscuit"
    assert CIPHER.decrypt(uuid.uuid4(), row.text_ciphertext) is CryptoError.TAMPERED


def test_an_answer_is_kept_for_366_days(db: Session, ada: User) -> None:
    saved = _save(db, ada, "Biscuit")
    assert isinstance(saved, Saved)
    assert saved.expires_at == NOW + timedelta(days=366)
    today = TodayService(db, ada, NOW).get()
    assert today is not None
    assert today.kept_until == (NOW + timedelta(days=366)).date()


def test_a_retried_save_finds_the_first_one(db: Session, ada: User) -> None:
    key = uuid.uuid4()
    first = _save(db, ada, "Biscuit", key)
    again = _save(db, ada, "Biscuit, edited in a panic", key)
    assert first == again
    assert _count(db) == 1


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("", SaveError.EMPTY),
        (" \n\t ", SaveError.EMPTY),
        ("x" * (MAX_TEXT + 1), SaveError.TOO_LONG),
    ],
)
def test_bad_text_is_refused(db: Session, ada: User, text: str, error: SaveError) -> None:
    assert _save(db, ada, text) is error
    assert _count(db) == 0


def test_the_cap_itself_is_fine(db: Session, ada: User) -> None:
    assert isinstance(_save(db, ada, "x" * MAX_TEXT), Saved)


def test_one_answer_a_day(db: Session, ada: User) -> None:
    _save(db, ada, "Biscuit")
    assert _save(db, ada, "Also Biscuit") is SaveError.ALREADY_DONE
    assert _count(db) == 1


def test_a_skipped_day_takes_no_answer(db: Session, ada: User) -> None:
    TodayService(db, ada, NOW).skip()
    assert _save(db, ada, "Biscuit") is SaveError.ALREADY_DONE


def test_no_question_means_no_answer(db: Session) -> None:
    assert _service(db, _user(db, "eve")).save("hi", uuid.uuid4(), 0) is SaveError.NO_QUESTION


def test_someone_elses_key_never_finds_their_answer(db: Session, ada: User) -> None:
    key = uuid.uuid4()
    mine = _save(db, ada, "Biscuit", key)
    theirs = _save(db, _user(db, "bob"), "Rex", key)
    assert isinstance(mine, Saved)
    assert isinstance(theirs, Saved)
    assert mine.answer_id != theirs.answer_id
    assert _count(db) == 2


def test_an_answer_for_yesterdays_question_stays_out_of_today(db: Session, ada: User) -> None:
    yesterday = todays_assignment(db, ada, NOW - timedelta(days=1))
    assert _service(db, ada).save("Biscuit", uuid.uuid4(), yesterday) is SaveError.PASSED
    assert _count(db) == 0


def test_a_retry_after_midnight_still_finds_the_first_save(db: Session, ada: User) -> None:
    key = uuid.uuid4()
    first = _save(db, ada, "Biscuit", key)
    later = AnswerService(db, ada, NOW + timedelta(days=1), CIPHER, photos_for(db, CIPHER))
    assert later.save("Biscuit", key, todays_assignment(db, ada, NOW)) == first
