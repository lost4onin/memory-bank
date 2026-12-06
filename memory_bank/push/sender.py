"""Sending one push message. `PushSender` is the port; `WebPushSender` speaks VAPID
through pywebpush, with a timeout, and sorts the push service's answer."""

from collections.abc import Mapping
from enum import StrEnum
from typing import Protocol

import requests
from pywebpush import WebPushException, webpush

TIMEOUT_SECONDS = 10.0
# A phone that is off at send time still gets the day's reminder within half a day.
TTL_SECONDS = 12 * 60 * 60


class Delivery(StrEnum):
    SENT = "sent"
    GONE = "gone"  # the browser dropped the subscription; forget it
    FAILED = "failed"  # worth another try later


class PushSender(Protocol):
    def send(self, endpoint: str, keys: Mapping[str, str], payload: str) -> Delivery: ...


class WebPushSender:
    def __init__(self, private_key: str, subject: str) -> None:
        self._private_key = private_key
        self._subject = subject

    def send(self, endpoint: str, keys: Mapping[str, str], payload: str) -> Delivery:
        try:
            webpush(
                {"endpoint": endpoint, "keys": dict(keys)},
                data=payload,
                vapid_private_key=self._private_key,
                vapid_claims={"sub": self._subject},  # a fresh dict: pywebpush writes into it
                timeout=TIMEOUT_SECONDS,
                ttl=TTL_SECONDS,
            )
        except WebPushException as exc:
            return Delivery.GONE if exc.status_code in (404, 410) else Delivery.FAILED
        except requests.RequestException:
            return Delivery.FAILED
        return Delivery.SENT
