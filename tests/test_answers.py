import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from memory_bank.answers import MAX_TEXT, AnswerService, Saved, SaveError
from memory_bank.crypto import CryptoError, EnvelopeCipher
from memory_bank.db.models import Answer, Question, QuestionSource, QuestionStatus, User
from memory_bank.questions.tones import Tone
from memory_bank.today import TodayService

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
    return AnswerService(db, user, NOW, CIPHER)


def _count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Answer)) or 0


def test_an_answer_is_sealed_for_its_owner_only(db: Session, ada: User) -> None:
    saved = _service(db, ada).save_text("  Biscuit  ", uuid.uuid4())
    assert isinstance(saved, Saved)
    row = db.get_one(Answer, saved.answer_id)
    assert row.text_ciphertext is not None
    assert b"Biscuit" not in row.text_ciphertext
    assert CIPHER.decrypt(ada.id, row.text_ciphertext) == b"Biscuit"
    assert CIPHER.decrypt(uuid.uuid4(), row.text_ciphertext) is CryptoError.TAMPERED


def test_an_answer_is_kept_for_366_days(db: Session, ada: User) -> None:
    saved = _service(db, ada).save_text("Biscuit", uuid.uuid4())
    assert isinstance(saved, Saved)
    assert saved.expires_at == NOW + timedelta(days=366)
    today = TodayService(db, ada, NOW).get()
    assert today is not None
    assert today.kept_until == (NOW + timedelta(days=366)).date()


def test_a_retried_save_finds_the_first_one(db: Session, ada: User) -> None:
    key = uuid.uuid4()
    first = _service(db, ada).save_text("Biscuit", key)
    again = _service(db, ada).save_text("Biscuit, edited in a panic", key)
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
    assert _service(db, ada).save_text(text, uuid.uuid4()) is error
    assert _count(db) == 0


def test_the_cap_itself_is_fine(db: Session, ada: User) -> None:
    assert isinstance(_service(db, ada).save_text("x" * MAX_TEXT, uuid.uuid4()), Saved)


def test_one_answer_a_day(db: Session, ada: User) -> None:
    _service(db, ada).save_text("Biscuit", uuid.uuid4())
    assert _service(db, ada).save_text("Also Biscuit", uuid.uuid4()) is SaveError.ALREADY_DONE
    assert _count(db) == 1


def test_a_skipped_day_takes_no_answer(db: Session, ada: User) -> None:
    TodayService(db, ada, NOW).skip()
    assert _service(db, ada).save_text("Biscuit", uuid.uuid4()) is SaveError.ALREADY_DONE


def test_no_question_means_no_answer(db: Session) -> None:
    assert _service(db, _user(db, "eve")).save_text("hi", uuid.uuid4()) is SaveError.NO_QUESTION


def test_someone_elses_key_never_finds_their_answer(db: Session, ada: User) -> None:
    key = uuid.uuid4()
    mine = _service(db, ada).save_text("Biscuit", key)
    theirs = _service(db, _user(db, "bob")).save_text("Rex", key)
    assert isinstance(mine, Saved)
    assert isinstance(theirs, Saved)
    assert mine.answer_id != theirs.answer_id
    assert _count(db) == 2
