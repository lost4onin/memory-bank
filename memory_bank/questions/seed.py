"""The hand-written question bank shipped with the app (`seed.json`)."""

from importlib.resources import files

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from memory_bank.questions.tones import Tone


class SeedQuestion(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=8, max_length=200)
    tone: Tone


_BANK = TypeAdapter(list[SeedQuestion])


def parse_seed(raw: bytes) -> list[SeedQuestion]:
    questions = _BANK.validate_json(raw)
    texts = [q.text.casefold() for q in questions]
    if len(set(texts)) != len(texts):
        raise ValueError("the seed bank has duplicate questions")
    return questions


def load_seed() -> list[SeedQuestion]:
    return parse_seed(files("memory_bank.questions").joinpath("seed.json").read_bytes())
