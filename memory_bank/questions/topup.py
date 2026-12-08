"""The daily refill of the question pool. A tone below its target asks the generator for a few
candidates; each must pass the safety checker and be new before it joins the pool as active."""

import re
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from memory_bank.db.models import Question, QuestionSource, QuestionStatus
from memory_bank.questions.generator import GenerationFailed, QuestionGenerator
from memory_bank.questions.safety import check_question
from memory_bank.questions.tones import Tone

# A year of daily questions fits even when the dial leans on one tone.
POOL_TARGET_PER_TONE = 150
# At most 3 candidates per tone a day (9 in all) protects the free LLM quota.
DAILY_PER_TONE = 3
EXAMPLES_SHOWN = 8


def _key(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def refill_pool(generator: QuestionGenerator, db: Session, now: datetime) -> str:
    added = refused = 0
    failures: list[str] = []
    known = {_key(text) for text in db.scalars(select(Question.text))}
    for tone in Tone:
        active = db.scalars(
            select(Question.text)
            .where(Question.tone == tone, Question.status == QuestionStatus.ACTIVE)
            .order_by(Question.id.desc())
        ).all()
        wanted = min(POOL_TARGET_PER_TONE - len(active), DAILY_PER_TONE)
        if wanted <= 0:
            continue
        result = generator.generate(tone, wanted, active[:EXAMPLES_SHOWN])
        if isinstance(result, GenerationFailed):
            failures.append(f"{tone}:{result.reason}")
            continue
        for text in (candidate.strip() for candidate in result[:wanted]):
            if not check_question(text).ok or _key(text) in known:
                refused += 1
                continue
            known.add(_key(text))
            db.add(
                Question(
                    text=text,
                    tone=tone,
                    source=QuestionSource.LLM,
                    status=QuestionStatus.ACTIVE,
                    created_at=now,
                )
            )
            added += 1
    detail = f"added={added} refused={refused}"
    return detail + (f" failed={','.join(failures)}" if failures else "")
