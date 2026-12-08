from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from memory_bank.crypto import EnvelopeCipher
from memory_bank.db.models import Question, QuestionSource, QuestionStatus
from memory_bank.images.storage import DATABASE
from memory_bank.images.store import DatabaseImageStore
from memory_bank.jobs import daily_steps
from memory_bank.questions.generator import GenerationFailed
from memory_bank.questions.tones import Tone
from memory_bank.questions.topup import DAILY_PER_TONE, POOL_TARGET_PER_TONE, refill_pool

NOW = datetime(2026, 12, 8, 7, 0, tzinfo=UTC)


class FakeGenerator:
    def __init__(self, replies: dict[Tone, list[str] | GenerationFailed]) -> None:
        self.replies = replies
        self.asked: list[tuple[Tone, int, list[str]]] = []

    def generate(
        self, tone: Tone, count: int, examples: Sequence[str]
    ) -> list[str] | GenerationFailed:
        self.asked.append((tone, count, list(examples)))
        return self.replies.get(tone, [])


def _fill(db: Session, tone: Tone, count: int) -> None:
    db.add_all(
        Question(
            text=f"{tone} seed {n}?",
            tone=tone,
            source=QuestionSource.SEED,
            status=QuestionStatus.ACTIVE,
            created_at=NOW,
        )
        for n in range(count)
    )
    db.flush()


def _llm_texts(db: Session) -> list[str]:
    return list(db.scalars(select(Question.text).where(Question.source == QuestionSource.LLM)))


def test_a_low_tone_gets_a_few_checked_questions_a_day(db: Session) -> None:
    _fill(db, Tone.FUNNY, POOL_TARGET_PER_TONE)
    _fill(db, Tone.HORROR, POOL_TARGET_PER_TONE)
    generator = FakeGenerator(
        {Tone.SINCERE: ["What song feels like home?", "Who taught you to ride a bike?", "Why?!"]}
    )
    detail = refill_pool(generator, db, NOW)
    assert generator.asked[0][:2] == (Tone.SINCERE, DAILY_PER_TONE)
    assert len(generator.asked) == 1
    assert sorted(_llm_texts(db)) == [
        "What song feels like home?",
        "Who taught you to ride a bike?",
    ]
    assert detail == "added=2 refused=1"
    added = db.scalar(select(Question).where(Question.text == "What song feels like home?"))
    assert added is not None
    assert (added.tone, added.status) == (Tone.SINCERE, QuestionStatus.ACTIVE)


def test_unsafe_and_repeated_candidates_never_reach_the_pool(db: Session) -> None:
    _fill(db, Tone.HORROR, 2)
    generator = FakeGenerator(
        {
            Tone.HORROR: [
                "What would you do if the blood in the sink was not yours?",
                "  HORROR seed 0?  ",
                "Did the mirror blink first?",
                "did the   mirror blink first?",
            ]
        }
    )
    refill_pool(generator, db, NOW)
    assert _llm_texts(db) == ["Did the mirror blink first?"]


def test_the_generator_sees_the_newest_questions_of_that_tone(db: Session) -> None:
    _fill(db, Tone.SINCERE, 12)
    generator = FakeGenerator({})
    refill_pool(generator, db, NOW)
    tone, _, examples = generator.asked[0]
    assert tone is Tone.SINCERE
    assert examples[0] == "sincere seed 11?"
    assert len(examples) == 8


def test_a_failing_provider_leaves_the_pool_alone_and_says_why(db: Session) -> None:
    generator = FakeGenerator(
        {Tone.SINCERE: GenerationFailed("http_429"), Tone.FUNNY: ["Which chair is plotting?"]}
    )
    detail = refill_pool(generator, db, NOW)
    assert _llm_texts(db) == ["Which chair is plotting?"]
    assert detail == "added=1 refused=0 failed=sincere:http_429"


def test_a_full_pool_asks_for_nothing(db: Session) -> None:
    for tone in Tone:
        _fill(db, tone, POOL_TARGET_PER_TONE)
    generator = FakeGenerator({})
    assert refill_pool(generator, db, NOW) == "added=0 refused=0"
    assert generator.asked == []


def test_the_daily_job_refills_last_and_only_with_a_generator() -> None:
    cipher = EnvelopeCipher({1: bytes(32)}, current_key_id=1)
    assert "refill_questions" not in daily_steps(DatabaseImageStore, DATABASE, cipher, None, None)
    steps = daily_steps(DatabaseImageStore, DATABASE, cipher, None, FakeGenerator({}))
    assert list(steps)[-1] == "refill_questions"
