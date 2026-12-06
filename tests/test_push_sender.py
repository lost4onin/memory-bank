from collections.abc import Mapping
from typing import Any

import pytest
import requests
from pywebpush import WebPushException

from memory_bank.push import sender as sender_module
from memory_bank.push.sender import TIMEOUT_SECONDS, Delivery, WebPushSender

KEYS = {"p256dh": "p", "auth": "a"}


def _replying(monkeypatch: pytest.MonkeyPatch, outcome: Exception | None) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def fake_webpush(info: Mapping[str, Any], **kwargs: Any) -> None:
        calls.append({"info": info, **kwargs})
        if outcome is not None:
            raise outcome

    monkeypatch.setattr(sender_module, "webpush", fake_webpush)
    return calls


def _failure(status: int) -> WebPushException:
    response = requests.Response()
    response.status_code = status
    return WebPushException("push service said no", response=response)


def test_a_delivered_message_is_sent_with_vapid_and_a_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _replying(monkeypatch, None)
    delivery = WebPushSender("private", "mailto:a@b.example").send("https://e", KEYS, "{}")
    assert delivery is Delivery.SENT
    (call,) = calls
    assert call["info"] == {"endpoint": "https://e", "keys": KEYS}
    assert call["data"] == "{}"
    assert call["vapid_private_key"] == "private"
    assert call["vapid_claims"] == {"sub": "mailto:a@b.example"}
    assert call["timeout"] == TIMEOUT_SECONDS
    assert call["ttl"] > 0


@pytest.mark.parametrize(("status", "delivery"), [(404, Delivery.GONE), (410, Delivery.GONE)])
def test_a_dropped_subscription_is_gone(
    monkeypatch: pytest.MonkeyPatch, status: int, delivery: Delivery
) -> None:
    _replying(monkeypatch, _failure(status))
    assert WebPushSender("k", "mailto:x@y.example").send("https://e", KEYS, "{}") is delivery


@pytest.mark.parametrize(
    "error",
    [
        _failure(429),
        _failure(500),
        WebPushException("no response"),
        requests.Timeout("slow"),
        requests.ConnectionError("down"),
    ],
)
def test_trouble_on_the_way_is_a_failure(monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    _replying(monkeypatch, error)
    assert WebPushSender("k", "mailto:x@y.example").send("https://e", KEYS, "{}") is Delivery.FAILED
