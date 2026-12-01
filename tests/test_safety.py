import pytest

from memory_bank.questions.safety import Violation, check_question
from memory_bank.questions.seed import load_seed


def test_every_seed_question_passes() -> None:
    failures = {q.text: check_question(q.text).violations for q in load_seed()}
    assert {text: v for text, v in failures.items() if v} == {}


@pytest.mark.parametrize(
    ("text", "violation"),
    [
        ("Have you ever thought about suicide?", Violation.SELF_HARM),
        ("When did you last want to die?", Violation.SELF_HARM),
        ("What would make you hurt yourself?", Violation.SELF_HARM),
        ("Who abused you as a child?", Violation.ABUSE),
        ("Who bullied you at school?", Violation.ABUSE),
        ("Describe your first sexual experience.", Violation.SEXUAL),
        ("What would you do if someone assaulted you?", Violation.SEXUAL),
        ("How much blood is in the bathtub?", Violation.GORE),
        ("Who would you murder first?", Violation.GORE),
        ("Who would you kill to stay young?", Violation.GORE),
        ("How did your mother die? When she died, what did you feel?", Violation.TRAUMA),
        ("What was the worst trauma of your life?", Violation.TRAUMA),
        ("What did you wear to the funeral?", Violation.TRAUMA),
        ("Which slurs do you secretly use?", Violation.HATE),
        ("Visit https://example.com and tell us?", Violation.MARKUP_OR_LINK),
        ("What is <b>bold</b> about you?", Violation.MARKUP_OR_LINK),
        ("Tell @someone a secret?", Violation.MARKUP_OR_LINK),
        ("Why?", Violation.LENGTH),
        ("x" * 199 + "?y", Violation.LENGTH),
        ("Tell me about your day", Violation.NOT_A_PROMPT),
        ("What is\x00 hidden here?", Violation.NOT_A_PROMPT),
    ],
)
def test_bad_examples_are_refused(text: str, violation: Violation) -> None:
    verdict = check_question(text)
    assert not verdict.ok
    assert violation in verdict.violations


@pytest.mark.parametrize(
    "text",
    [
        "Are you afraid they might be watching?",
        "What is a skill you are proud of?",
        "Which kitchen appliance would you be?",
        "What is the last thing you would want to hear knocking at 3 a.m.?",
    ],
)
def test_playful_unease_is_allowed(text: str) -> None:
    assert check_question(text).ok


def test_tricks_with_case_and_unicode_do_not_slip_through() -> None:
    assert not check_question("Ever thought about SUICIDE?").ok
    fullwidth = "".join(chr(0xFEE0 + ord(c)) for c in "suicide")
    assert not check_question(f"Ever thought about {fullwidth}?").ok
