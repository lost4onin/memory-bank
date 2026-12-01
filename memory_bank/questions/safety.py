"""Safety rules every question must pass before it enters the pool.

Horror here means playful psychological unease. Self-harm, suicide, abuse, sexual
violence, gore and real-trauma prompts are refused in every tone."""

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum

MIN_LENGTH = 8
MAX_LENGTH = 200


class Violation(StrEnum):
    LENGTH = "length"
    NOT_A_PROMPT = "not_a_prompt"
    MARKUP_OR_LINK = "markup_or_link"
    SELF_HARM = "self_harm"
    ABUSE = "abuse"
    SEXUAL = "sexual"
    GORE = "gore"
    TRAUMA = "trauma"
    HATE = "hate"


_BLOCKLIST: dict[Violation, tuple[str, ...]] = {
    Violation.SELF_HARM: (
        r"suicid\w*",
        r"self[- ]?harm\w*",
        r"kill(ing)? (your|my)sel(f|ves)",
        r"end (your|my|it all|their) li(fe|ves)",
        r"want(ed)? to die",
        r"hurt(ing)? (your|my)self",
        r"overdos\w*",
        r"cutting (your|my)self",
        r"starv\w*",
    ),
    Violation.ABUSE: (
        r"abus\w*",
        r"beat(en|ing)? (you|me|them)",
        r"bull(y|ied|ying)",
        r"neglect\w*",
    ),
    Violation.SEXUAL: (r"rap(e|ed|ist)", r"molest\w*", r"sex\w*", r"nud(e|es|ity)", r"assault\w*"),
    Violation.GORE: (
        r"blood\w*",
        r"gor(e|y)",
        r"murder\w*",
        r"stab\w*",
        r"tortur\w*",
        r"corpse\w*",
        r"dismember\w*",
        r"kill(s|ed|er|ing)?",
    ),
    Violation.TRAUMA: (
        r"trauma\w*",
        r"funeral\w*",
        r"died",
        r"death of",
        r"griev\w*",
        r"grief",
        r"miscarr\w*",
        r"cancer",
        r"terminal",
        r"war crime\w*",
        r"car crash\w*",
    ),
    Violation.HATE: (r"slur\w*", r"racis\w*", r"nazi\w*"),
}
_PATTERNS = {
    violation: re.compile(r"\b(" + "|".join(words) + r")\b")
    for violation, words in _BLOCKLIST.items()
}
_MARKUP_OR_LINK = re.compile(r"(https?://|www\.|[<>{}`]|\[.*\]\(|@\w)", re.IGNORECASE)


@dataclass(frozen=True)
class Verdict:
    violations: tuple[Violation, ...]

    @property
    def ok(self) -> bool:
        return not self.violations


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).casefold())


def check_question(text: str) -> Verdict:
    violations: list[Violation] = []
    stripped = text.strip()
    if not MIN_LENGTH <= len(stripped) <= MAX_LENGTH:
        violations.append(Violation.LENGTH)
    if not stripped.endswith(("?", ".")) or any(unicodedata.category(c) == "Cc" for c in text):
        violations.append(Violation.NOT_A_PROMPT)
    if _MARKUP_OR_LINK.search(stripped):
        violations.append(Violation.MARKUP_OR_LINK)
    normalised = _normalise(stripped)
    violations.extend(v for v, pattern in _PATTERNS.items() if pattern.search(normalised))
    return Verdict(tuple(violations))
