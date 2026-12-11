from typing import Any

import pytest
import requests

from memory_bank.auth.mail import API, TIMEOUT_SECONDS, Mail, ResendSender, SendFailed

MAIL = Mail("ada@example.com", "Hello", "Body")


def _reply(status: int) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = b'{"secret": "re_live_key"}'
    return response


def test_send_posts_plain_text_to_resend_with_a_timeout() -> None:
    calls: list[tuple[str, dict[str, Any]]] = []

    def post(url: str, **kwargs: Any) -> requests.Response:
        calls.append((url, kwargs))
        return _reply(200)

    assert ResendSender("re_key", "Cherish it <hi@cherish.test>", post).send(MAIL) is None
    url, kwargs = calls[0]
    assert url == API
    assert kwargs["timeout"] == TIMEOUT_SECONDS
    assert kwargs["headers"] == {"authorization": "Bearer re_key"}
    assert kwargs["json"] == {
        "from": "Cherish it <hi@cherish.test>",
        "to": ["ada@example.com"],
        "subject": "Hello",
        "text": "Body",
    }


@pytest.mark.parametrize("status", [401, 422, 429, 500])
def test_any_other_status_fails_without_the_reply_or_key(status: int) -> None:
    result = ResendSender("re_key", "hi@cherish.test", lambda *_a, **_k: _reply(status)).send(MAIL)
    assert result == SendFailed(f"status {status}")
    assert "re_" not in result.reason


def test_a_timeout_is_a_failure_not_a_crash() -> None:
    def post(*_args: Any, **_kwargs: Any) -> requests.Response:
        raise requests.Timeout("slow")

    assert ResendSender("re_key", "hi@cherish.test", post).send(MAIL) == SendFailed("unreachable")
