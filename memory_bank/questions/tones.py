"""The three tones of a question and the user's dial over them."""

from enum import StrEnum


class Tone(StrEnum):
    SINCERE = "sincere"
    FUNNY = "funny"
    HORROR = "horror"


class ToneSetting(StrEnum):
    GENTLE = "gentle"
    MIXED = "mixed"
    UNSETTLING = "unsettling"
