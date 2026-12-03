"""Copy the seed bank into the `questions` table. Idempotent: questions already present
(matched by text, whatever their status) are left alone, so a retired question stays retired.

Run after migrations: `python -m memory_bank.questions.sync`."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from memory_bank.clock import SystemClock
from memory_bank.db.engine import make_engine, make_session_factory
from memory_bank.db.models import Question, QuestionSource, QuestionStatus
from memory_bank.questions.seed import SeedQuestion, load_seed
from memory_bank.settings import Settings


def sync_seed(db: Session, seed: Sequence[SeedQuestion], now: datetime) -> int:
    """Insert missing seed questions and return how many were added."""
    known = set(db.scalars(select(Question.text)))
    fresh = [q for q in seed if q.text not in known]
    db.add_all(
        Question(
            text=q.text,
            tone=q.tone,
            source=QuestionSource.SEED,
            status=QuestionStatus.ACTIVE,
            created_at=now,
        )
        for q in fresh
    )
    return len(fresh)


def main() -> None:
    engine = make_engine(Settings().database_url)
    with make_session_factory(engine).begin() as db:
        added = sync_seed(db, load_seed(), SystemClock().now())
    print(f"seed questions added: {added}")


if __name__ == "__main__":
    main()
