import json
from typing import Any

import pytest
import requests

from memory_bank.questions.generator import (
    MAX_TOKENS,
    RETRY_DELAY_SECONDS,
    SYSTEM_PROMPT,
    TIMEOUT_SECONDS,
    ChatCompletionsGenerator,
    GenerationFailed,
    user_prompt,
)
from memory_bank.questions.tones import Tone


def _response(status: int, body: object) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body).encode()
    return response


def _reply(questions: object) -> requests.Response:
    content = json.dumps({"questions": questions})
    return _response(200, {"choices": [{"message": {"content": content}}]})


class Provider:
    """Hands out the queued outcomes in order and records every call."""

    def __init__(self, *outcomes: requests.Response | Exception) -> None:
        self.outcomes = list(outcomes)
        self.calls: list[dict[str, Any]] = []
        self.sleeps: list[float] = []

    def post(self, url: str, **kwargs: Any) -> requests.Response:
        self.calls.append({"url": url, **kwargs})
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def generator(self, effort: Any = None) -> ChatCompletionsGenerator:
        return ChatCompletionsGenerator(
            "https://llm.example/v1/", "model-x", "sk-test", effort, self.post, self.sleeps.append
        )


def test_a_good_reply_gives_the_questions() -> None:
    provider = Provider(_reply(["What made you smile today?"]))
    result = provider.generator().generate(Tone.SINCERE, 1, ["Old one?"])
    assert result == ["What made you smile today?"]
    (call,) = provider.calls
    assert call["url"] == "https://llm.example/v1/chat/completions"
    assert call["headers"] == {"authorization": "Bearer sk-test"}
    assert call["timeout"] == TIMEOUT_SECONDS
    body = call["json"]
    assert body["model"] == "model-x"
    assert body["max_tokens"] == MAX_TOKENS
    assert body["response_format"] == {"type": "json_object"}
    assert "reasoning_effort" not in body
    assert "self-harm" in body["messages"][0]["content"]
    assert body["messages"][1]["content"] == user_prompt(Tone.SINCERE, 1, ["Old one?"])


def test_reasoning_effort_is_sent_only_when_set() -> None:
    provider = Provider(_reply([]))
    provider.generator("low").generate(Tone.FUNNY, 2, [])
    assert provider.calls[0]["json"]["reasoning_effort"] == "low"


def test_the_json_rule_starts_its_own_sentence_so_the_model_cannot_miss_it() -> None:
    assert SYSTEM_PROMPT.endswith('. Reply with JSON only: {"questions": ["..."]}.')


def test_the_prompt_names_the_tone_the_count_and_the_questions_to_avoid() -> None:
    prompt = user_prompt(Tone.HORROR, 3, ["Is someone behind you?"])
    assert prompt.startswith("Write 3 new unsettling:")
    assert "- Is someone behind you?" in prompt


def test_a_server_error_is_retried_once_after_a_pause() -> None:
    provider = Provider(_response(503, {}), _reply(["Which snack would you defend in court?"]))
    result = provider.generator().generate(Tone.FUNNY, 1, [])
    assert result == ["Which snack would you defend in court?"]
    assert provider.sleeps == [RETRY_DELAY_SECONDS]


def test_two_server_errors_give_up_with_the_status() -> None:
    provider = Provider(_response(500, {}), _response(502, {}))
    assert provider.generator().generate(Tone.FUNNY, 1, []) == GenerationFailed("http_502")


@pytest.mark.parametrize("status", [400, 401, 429])
def test_a_client_error_or_rate_limit_is_not_retried(status: int) -> None:
    provider = Provider(_response(status, {"error": "sk-test leaked?"}))
    result = provider.generator().generate(Tone.SINCERE, 1, [])
    assert result == GenerationFailed(f"http_{status}")
    assert len(provider.calls) == 1


def test_a_network_failure_is_retried_then_reported_as_unreachable() -> None:
    provider = Provider(requests.Timeout(), requests.ConnectionError())
    assert provider.generator().generate(Tone.SINCERE, 1, []) == GenerationFailed("unreachable")
    assert len(provider.calls) == 2


@pytest.mark.parametrize(
    "reply",
    [
        _response(200, {"choices": []}),
        _response(200, {"choices": [{"message": {"content": "not json"}}]}),
        _response(200, {"choices": [{"message": {"content": '{"questions": "one"}'}}]}),
        _reply(["Why?"] * 21),
    ],
)
def test_a_malformed_reply_is_a_bad_reply(reply: requests.Response) -> None:
    result = Provider(reply).generator().generate(Tone.SINCERE, 1, [])
    assert result == GenerationFailed("bad_reply")
