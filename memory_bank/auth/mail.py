"""Sending sign-in mail. `EmailSender` is the port; `ResendSender` speaks to Resend's HTTP API.
Mail is plain text: a sentence and a link, nothing to render or track."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import requests

API = "https://api.resend.com/emails"
TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class Mail:
    to: str
    subject: str
    text: str


@dataclass(frozen=True)
class SendFailed:
    reason: str


class EmailSender(Protocol):
    def send(self, mail: Mail) -> SendFailed | None: ...


class ResendSender:
    """Any timeout or status but 200 is `SendFailed`; it never carries the key or the reply."""

    def __init__(
        self,
        api_key: str,
        sender: str,
        post: Callable[..., requests.Response] = requests.post,
    ) -> None:
        self._api_key = api_key
        self._sender = sender
        self._post = post

    def send(self, mail: Mail) -> SendFailed | None:
        body = {"from": self._sender, "to": [mail.to], "subject": mail.subject, "text": mail.text}
        try:
            response = self._post(
                API,
                json=body,
                headers={"authorization": f"Bearer {self._api_key}"},
                timeout=TIMEOUT_SECONDS,
            )
        except requests.RequestException:
            return SendFailed("unreachable")
        return None if response.status_code == 200 else SendFailed(f"status {response.status_code}")
