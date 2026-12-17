"""New questions from an LLM. `QuestionGenerator` is the port; `ChatCompletionsGenerator` speaks the
OpenAI-compatible chat completions API with the same `LLM_*` settings as excuse-generator.

Whatever comes back is only a candidate: the refill step runs the safety checker on every line."""

import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

import requests
from pydantic import BaseModel, Field, ValidationError

from memory_bank.questions.tones import Tone

# Connect and read timeout: the call gives up after 20 s without a byte. A whole reply can take
# longer (about 40 s measured with gpt-oss), so three tones fit well inside a function's limit.
TIMEOUT_SECONDS = 20.0
RETRY_DELAY_SECONDS = 2.0
# Reasoning models think inside this budget before they write the JSON.
MAX_TOKENS = 1500

ReasoningEffort = Literal["low", "medium", "high"]

TONE_BRIEFS = {
    Tone.SINCERE: "sincere: warm and reflective, about gratitude, people, places and small joys",
    Tone.FUNNY: "funny: playful, absurd everyday dilemmas and harmless confessions",
    Tone.HORROR: (
        "unsettling: playful psychological unease, like being watched, second-guessing, "
        "uncanny ordinary moments; never violence or real fears about health"
    ),
}

SYSTEM_PROMPT = (
    "You write questions for a diary app that asks one question a day; people answer in a few "
    "lines or with a photo. Every question is one English sentence ending with a question mark, "
    "under 160 characters, addressed to the reader as 'you'. No links, markup, hashtags, real "
    "people or brands. Never touch self-harm, suicide, abuse, sexual content, violence, gore, "
    "death, grief, illness, trauma or hate, yet you are allowed to have dark jokes and dark "
    "questions that get creepy bit by bit. "
    'Reply with JSON only: {"questions": ["..."]}.'
)


@dataclass(frozen=True)
class GenerationFailed:
    reason: str


class QuestionGenerator(Protocol):
    def generate(
        self, tone: Tone, count: int, examples: Sequence[str]
    ) -> list[str] | GenerationFailed: ...


class _Message(BaseModel):
    content: str = Field(max_length=8000)


class _Choice(BaseModel):
    message: _Message


class _Reply(BaseModel):
    choices: list[_Choice] = Field(min_length=1)


class _Batch(BaseModel):
    questions: list[str] = Field(max_length=20)


def user_prompt(tone: Tone, count: int, examples: Sequence[str]) -> str:
    shown = "\n".join(f"- {text}" for text in examples)
    return (
        f"Write {count} new {TONE_BRIEFS[tone]} questions. "
        f"Do not repeat or reword these existing ones:\n{shown}"
    )


class ChatCompletionsGenerator:
    """Gives up after 20 s of silence; network errors and 5xx get one retry, 4xx (429 too) none.
    Failures carry a short reason, never the key, the URL or the reply body."""

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str,
        reasoning_effort: ReasoningEffort | None,
        post: Callable[..., requests.Response] = requests.post,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._endpoint = base_url.rstrip("/") + "/chat/completions"
        self._model = model
        self._api_key = api_key
        self._reasoning_effort = reasoning_effort
        self._post = post
        self._sleep = sleep

    def generate(
        self, tone: Tone, count: int, examples: Sequence[str]
    ) -> list[str] | GenerationFailed:
        body: dict[str, object] = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt(tone, count, examples)},
            ],
            "temperature": 0.9,
            "max_tokens": MAX_TOKENS,
            "response_format": {"type": "json_object"},
        }
        if self._reasoning_effort is not None:
            body["reasoning_effort"] = self._reasoning_effort
        failure = GenerationFailed("unreachable")
        for attempt in range(2):
            if attempt:
                self._sleep(RETRY_DELAY_SECONDS)
            try:
                response = self._post(
                    self._endpoint,
                    headers={"authorization": f"Bearer {self._api_key}"},
                    json=body,
                    timeout=TIMEOUT_SECONDS,
                )
            except requests.RequestException:
                failure = GenerationFailed("unreachable")
                continue
            if response.status_code == 200:
                return _parse(response)
            failure = GenerationFailed(f"http_{response.status_code}")
            if response.status_code < 500:
                break
        return failure


def _parse(response: requests.Response) -> list[str] | GenerationFailed:
    try:
        reply = _Reply.model_validate_json(response.content)
        batch = _Batch.model_validate(json.loads(reply.choices[0].message.content))
    except (ValidationError, ValueError):
        return GenerationFailed("bad_reply")
    return batch.questions
