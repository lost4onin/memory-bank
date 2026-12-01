"""Choose today's question for one user. Pure and deterministic: the same user, day,
pool and history always give the same question, so refreshing changes nothing."""

import hashlib
import random
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from memory_bank.questions.tones import Tone, ToneSetting

_WEIGHTS: dict[ToneSetting, dict[Tone, int]] = {
    ToneSetting.GENTLE: {Tone.SINCERE: 1, Tone.FUNNY: 1},
    ToneSetting.MIXED: {Tone.SINCERE: 1, Tone.FUNNY: 1, Tone.HORROR: 1},
    ToneSetting.UNSETTLING: {Tone.SINCERE: 1, Tone.FUNNY: 1, Tone.HORROR: 3},
}


@dataclass(frozen=True)
class Candidate:
    id: int
    tone: Tone


@dataclass(frozen=True)
class Seen:
    question_id: int
    tone: Tone
    assigned_on: date


def _rng(user_id: uuid.UUID, day: date) -> random.Random:
    digest = hashlib.sha256(f"{user_id}:{day.isoformat()}".encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))  # noqa: S311 - not security


def _tone_on_a_streak(day: date, history: Sequence[Seen]) -> Tone | None:
    by_day = {seen.assigned_on: seen.tone for seen in history}
    yesterday, before = by_day.get(day - timedelta(days=1)), by_day.get(day - timedelta(days=2))
    return yesterday if yesterday is not None and yesterday == before else None


def pick_question(
    *,
    user_id: uuid.UUID,
    day: date,
    setting: ToneSetting,
    pool: Sequence[Candidate],
    history: Sequence[Seen],
) -> int | None:
    """Return a question id, or None when no question fits the tone setting."""
    weights = _WEIGHTS[setting]
    by_tone = {
        tone: sorted(c.id for c in pool if c.tone is tone)
        for tone in weights
        if any(c.tone is tone for c in pool)
    }
    streak = _tone_on_a_streak(day, history)
    if streak in by_tone and len(by_tone) > 1:
        del by_tone[streak]
    if not by_tone:
        return None

    rng = _rng(user_id, day)
    tones = sorted(by_tone)
    tone = rng.choices(tones, weights=[weights[t] for t in tones])[0]
    last_seen: dict[int, date] = {}
    for seen in history:
        previous = last_seen.get(seen.question_id, seen.assigned_on)
        last_seen[seen.question_id] = max(seen.assigned_on, previous)
    unseen = [qid for qid in by_tone[tone] if qid not in last_seen]
    if unseen:
        return rng.choice(unseen)
    return min(by_tone[tone], key=lambda qid: (last_seen[qid], qid))
