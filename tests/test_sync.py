from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from memory_bank.db.models import Question, QuestionSource, QuestionStatus
from memory_bank.questions.seed import SeedQuestion, load_seed
from memory_bank.questions.sync import sync_seed
from memory_bank.questions.tones import Tone

NOW = datetime(2026, 12, 3, tzinfo=UTC)


def _count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Question)) or 0


def test_the_whole_bank_lands_active_and_tagged_as_seed(db: Session) -> None:
    assert sync_seed(db, load_seed(), NOW) == len(load_seed())
    db.flush()
    statuses = set(db.scalars(select(Question.status)))
    sources = set(db.scalars(select(Question.source)))
    assert statuses == {QuestionStatus.ACTIVE}
    assert sources == {QuestionSource.SEED}


def test_running_twice_adds_nothing_the_second_time(db: Session) -> None:
    sync_seed(db, load_seed(), NOW)
    db.flush()
    assert sync_seed(db, load_seed(), NOW) == 0
    assert _count(db) == len(load_seed())


def test_a_retired_question_stays_retired(db: Session) -> None:
    seed = [SeedQuestion(text="What did the attic sound like?", tone=Tone.HORROR)]
    sync_seed(db, seed, NOW)
    db.execute(update(Question).values(status=QuestionStatus.RETIRED))
    sync_seed(db, seed, NOW)
    db.flush()
    assert list(db.scalars(select(Question.status))) == [QuestionStatus.RETIRED]
