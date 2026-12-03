"""The 15-day mascot cycle. The art and copy are fixed (`mascots.json`, `static/mascots/`)."""

from collections.abc import Sequence
from datetime import date
from functools import cache
from importlib.resources import files

from pydantic import BaseModel, ConfigDict, Field

EPOCH = date(2026, 1, 1)
CYCLE = 15


class Mascot(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    order: int = Field(ge=1, le=CYCLE)
    id: str = Field(pattern=r"^[a-z]+$")
    file: str = Field(pattern=r"^\d\d-[a-z]+\.svg$")
    big: str = Field(min_length=1, max_length=80)
    small: str = Field(min_length=1, max_length=80)


class _Cycle(BaseModel):
    model_config = ConfigDict(extra="ignore")

    mascots: list[Mascot]


def parse_cycle(raw: bytes) -> tuple[Mascot, ...]:
    mascots = tuple(sorted(_Cycle.model_validate_json(raw).mascots, key=lambda m: m.order))
    if [m.order for m in mascots] != list(range(1, CYCLE + 1)):
        raise ValueError(f"the cycle needs orders 1 to {CYCLE}, once each")
    if len({m.id for m in mascots}) != CYCLE:
        raise ValueError("mascot ids must be unique")
    return mascots


@cache
def load_cycle() -> tuple[Mascot, ...]:
    return parse_cycle(files("memory_bank").joinpath("mascots.json").read_bytes())


def mascot_for(today: date, joined: date | None, cycle: Sequence[Mascot]) -> Mascot:
    """Signed in: day one of the account is the first mascot. Signed out: counted from EPOCH.
    Both dates are local calendar days, so the cycle moves whether or not anyone answered."""
    return cycle[(today - (joined or EPOCH)).days % len(cycle)]
