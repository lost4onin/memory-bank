import uuid
from collections import Counter
from datetime import date, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from memory_bank.questions.picker import Candidate, Seen, pick_question
from memory_bank.questions.tones import Tone, ToneSetting

START = date(2026, 12, 1)
USER = uuid.UUID("00000000-0000-4000-8000-000000000001")


def _pool(per_tone: int) -> list[Candidate]:
    return [
        Candidate(id=i * 1000 + n, tone=tone)
        for i, tone in enumerate(Tone, start=1)
        for n in range(per_tone)
    ]


def _simulate(
    user: uuid.UUID, setting: ToneSetting, pool: list[Candidate], days: int
) -> list[Seen]:
    tones = {c.id: c.tone for c in pool}
    history: list[Seen] = []
    for offset in range(days):
        day = START + timedelta(days=offset)
        qid = pick_question(user_id=user, day=day, setting=setting, pool=pool, history=history)
        assert qid is not None
        history.append(Seen(question_id=qid, tone=tones[qid], assigned_on=day))
    return history


@settings(max_examples=40, deadline=None)
@given(user=st.uuids(), setting=st.sampled_from(ToneSetting), per_tone=st.integers(1, 6))
def test_never_the_same_tone_three_days_in_a_row(
    user: uuid.UUID, setting: ToneSetting, per_tone: int
) -> None:
    history = _simulate(user, setting, _pool(per_tone), days=40)
    for a, b, c in zip(history, history[1:], history[2:], strict=False):
        assert not a.tone == b.tone == c.tone


@settings(max_examples=40, deadline=None)
@given(user=st.uuids(), setting=st.sampled_from(ToneSetting), per_tone=st.integers(1, 6))
def test_no_repeat_until_that_tone_is_exhausted(
    user: uuid.UUID, setting: ToneSetting, per_tone: int
) -> None:
    pool = _pool(per_tone)
    history = _simulate(user, setting, pool, days=30)
    seen: set[int] = set()
    for entry in history:
        if entry.question_id in seen:
            same_tone = {c.id for c in pool if c.tone is entry.tone}
            assert same_tone <= seen
        seen.add(entry.question_id)


@given(user=st.uuids(), offset=st.integers(0, 3650))
def test_same_inputs_give_the_same_question(user: uuid.UUID, offset: int) -> None:
    day = START + timedelta(days=offset)
    pool = _pool(5)
    first = pick_question(user_id=user, day=day, setting=ToneSetting.MIXED, pool=pool, history=[])
    again = pick_question(user_id=user, day=day, setting=ToneSetting.MIXED, pool=pool, history=[])
    assert first == again


def test_gentle_never_serves_horror() -> None:
    history = _simulate(USER, ToneSetting.GENTLE, _pool(10), days=60)
    assert Tone.HORROR not in {entry.tone for entry in history}


def test_unsettling_leans_towards_horror_and_mixed_does_not() -> None:
    def horror_share(setting: ToneSetting) -> float:
        picks = Counter(
            next(c.tone for c in _pool(50) if c.id == qid)
            for n in range(600)
            if (
                qid := pick_question(
                    user_id=uuid.UUID(int=n), day=START, setting=setting, pool=_pool(50), history=[]
                )
            )
            is not None
        )
        return picks[Tone.HORROR] / sum(picks.values())

    assert horror_share(ToneSetting.UNSETTLING) > 0.5
    assert 0.2 < horror_share(ToneSetting.MIXED) < 0.45


def test_exhausted_pool_reuses_the_oldest_seen_question() -> None:
    pool = [Candidate(1, Tone.FUNNY), Candidate(2, Tone.FUNNY)]
    history = [
        Seen(2, Tone.FUNNY, START - timedelta(days=9)),
        Seen(1, Tone.FUNNY, START - timedelta(days=5)),
    ]
    qid = pick_question(
        user_id=USER, day=START, setting=ToneSetting.MIXED, pool=pool, history=history
    )
    assert qid == 2


def test_single_tone_pool_still_answers_despite_a_streak() -> None:
    pool = [Candidate(1, Tone.SINCERE), Candidate(2, Tone.SINCERE), Candidate(3, Tone.SINCERE)]
    history = [
        Seen(1, Tone.SINCERE, START - timedelta(days=2)),
        Seen(2, Tone.SINCERE, START - timedelta(days=1)),
    ]
    qid = pick_question(
        user_id=USER, day=START, setting=ToneSetting.GENTLE, pool=pool, history=history
    )
    assert qid == 3


def test_nothing_to_pick_returns_none() -> None:
    horror_only = [Candidate(1, Tone.HORROR)]
    assert (
        pick_question(
            user_id=USER, day=START, setting=ToneSetting.GENTLE, pool=horror_only, history=[]
        )
        is None
    )
    assert (
        pick_question(user_id=USER, day=START, setting=ToneSetting.MIXED, pool=[], history=[])
        is None
    )


def test_different_users_get_different_questions_on_the_same_day() -> None:
    pool = _pool(40)
    picks = {
        pick_question(
            user_id=uuid.UUID(int=n), day=START, setting=ToneSetting.MIXED, pool=pool, history=[]
        )
        for n in range(30)
    }
    assert len(picks) > 10
