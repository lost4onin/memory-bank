import json
from datetime import UTC, date, datetime, timedelta

import pytest

from memory_bank.mascots import EPOCH, load_cycle, mascot_for, parse_cycle
from memory_bank.today import local_day

CYCLE = load_cycle()
JOINED = date(2026, 3, 14)


def test_the_shipped_cycle_is_the_approved_one() -> None:
    assert [m.id for m in CYCLE][:3] == ["diary", "hourglass", "jar"]
    assert CYCLE[-1].big == "Knock, knock. It's you."


def test_fifteen_days_fifteen_mascots_then_it_repeats() -> None:
    days = [JOINED + timedelta(days=n) for n in range(16)]
    shown = [mascot_for(day, JOINED, CYCLE).id for day in days]
    assert len(set(shown[:15])) == 15
    assert shown[15] == shown[0]


def test_a_new_user_meets_the_diary_first() -> None:
    assert mascot_for(JOINED, JOINED, CYCLE).id == "diary"


def test_signed_out_visitors_count_from_new_year_2026() -> None:
    assert mascot_for(EPOCH, None, CYCLE).id == "diary"
    assert mascot_for(EPOCH + timedelta(days=16), None, CYCLE).id == "hourglass"


def test_the_cycle_turns_at_local_midnight() -> None:
    joined = local_day(datetime(2026, 3, 14, 12, tzinfo=UTC), "Africa/Lagos")
    before = local_day(datetime(2026, 3, 14, 22, 59, tzinfo=UTC), "Africa/Lagos")
    after = local_day(datetime(2026, 3, 14, 23, 0, tzinfo=UTC), "Africa/Lagos")
    assert mascot_for(before, joined, CYCLE).id == "diary"
    assert mascot_for(after, joined, CYCLE).id == "hourglass"


def _raw(mascots: list[dict[str, object]]) -> bytes:
    return json.dumps({"mascots": mascots}).encode()


def _entry(order: int, mascot_id: str) -> dict[str, object]:
    return {
        "order": order,
        "id": mascot_id,
        "file": f"{order:02}-{mascot_id}.svg",
        "big": "B",
        "small": "S",
    }


def test_a_short_cycle_is_refused() -> None:
    with pytest.raises(ValueError, match="orders"):
        parse_cycle(_raw([_entry(1, "diary")]))


def test_duplicate_ids_are_refused() -> None:
    with pytest.raises(ValueError, match="unique"):
        parse_cycle(_raw([_entry(n, "same") for n in range(1, 16)]))


def test_a_path_in_the_file_name_is_refused() -> None:
    bad = [_entry(n, f"m{chr(96 + n)}") for n in range(1, 16)]
    bad[0]["file"] = "../../secrets.svg"
    with pytest.raises(ValueError, match="file"):
        parse_cycle(_raw(bad))
