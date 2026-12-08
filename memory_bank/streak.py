"""Streaks: days answered in a row. A skip or a day with no answer resets the count; today stays
open until midnight, so an unanswered today does not break it yet.

Only the last 365 days count, because older days are deleted with their answers."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

HISTORY_DAYS = 365
MAP_WEEKS = 12


class Day(StrEnum):
    ANSWERED = "answered"
    SKIPPED = "skipped"
    MISSED = "missed"
    OPEN = "open"  # today, not answered yet
    BLANK = "blank"  # before joining, or still to come


@dataclass(frozen=True)
class Logged:
    day: date
    answered: bool
    skipped: bool


@dataclass(frozen=True)
class MapDay:
    day: date
    status: Day


@dataclass(frozen=True)
class Streak:
    current: int
    longest: int
    missed: int
    weeks: list[list[MapDay]]  # oldest first, each Monday to Sunday


def streak(today: date, joined: date, logged: Iterable[Logged]) -> Streak:
    by_day = {entry.day: entry for entry in logged}

    def status(day: date) -> Day:
        entry = by_day.get(day)
        if day < joined or day > today:
            return Day.BLANK
        if entry is not None and entry.answered:
            return Day.ANSWERED
        if entry is not None and entry.skipped:
            return Day.SKIPPED
        return Day.OPEN if day == today else Day.MISSED

    start = max(joined, today - timedelta(days=HISTORY_DAYS - 1))
    days = [start + timedelta(days=n) for n in range((today - start).days + 1)]
    statuses = [status(day) for day in days]

    longest = run = 0
    for value in statuses:
        run = run + 1 if value is Day.ANSWERED else 0
        longest = max(longest, run)
    current = 0
    for value in reversed(statuses[:-1] if statuses[-1] is Day.OPEN else statuses):
        if value is not Day.ANSWERED:
            break
        current += 1

    first = today - timedelta(days=today.weekday() + 7 * (MAP_WEEKS - 1))
    weeks = [
        [
            MapDay(day, status(day))
            for day in (first + timedelta(days=7 * week + weekday) for weekday in range(7))
        ]
        for week in range(MAP_WEEKS)
    ]
    return Streak(current, longest, statuses.count(Day.MISSED), weeks)
