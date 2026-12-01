from collections import Counter

import pytest
from pydantic import ValidationError

from memory_bank.questions.seed import load_seed, parse_seed
from memory_bank.questions.tones import Tone


def test_bank_has_about_120_questions_balanced_across_tones() -> None:
    counts = Counter(q.tone for q in load_seed())
    assert sum(counts.values()) >= 120
    assert set(counts) == set(Tone)
    assert max(counts.values()) - min(counts.values()) <= 5


def test_every_question_is_a_question_or_an_invitation() -> None:
    for question in load_seed():
        assert question.text[-1] in "?.", question.text


def test_duplicates_are_rejected_ignoring_case() -> None:
    raw = b'[{"text": "Who are you?", "tone": "funny"}, {"text": "who are YOU?", "tone": "horror"}]'
    with pytest.raises(ValueError, match="duplicate"):
        parse_seed(raw)


@pytest.mark.parametrize(
    "raw",
    [
        b'[{"text": "Fine question?", "tone": "spooky"}]',
        b'[{"text": "short", "tone": "funny"}]',
        b'[{"text": "Fine question?", "tone": "funny", "extra": 1}]',
    ],
)
def test_malformed_entries_are_rejected(raw: bytes) -> None:
    with pytest.raises(ValidationError):
        parse_seed(raw)
