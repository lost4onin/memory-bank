from datetime import datetime, timedelta
from typing import Any

import requests
from sqlalchemy.orm import Session

from memory_bank.crypto import EnvelopeCipher
from memory_bank.db.models import User
from memory_bank.images.photos import Photos
from memory_bank.images.storage import DATABASE
from memory_bank.images.store import DatabaseImageStore
from memory_bank.today import TodayService


class FakeClock:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        self._now += delta


def photos_for(db: Session, cipher: EnvelopeCipher) -> Photos:
    """The real photo path over the database store, as the app wires it."""
    return Photos(db, DatabaseImageStore(db), DATABASE, cipher)


def todays_assignment(db: Session, user: User, at: datetime) -> int:
    """The id an answer form carries: the assignment of the user's day at `at`."""
    today = TodayService(db, user, at).get()
    assert today is not None
    return today.assignment_id


BLOB_TOKEN = "vercel_blob_rw_abc_fake"


class FakeBlobService:
    """The slice of the Vercel Blob HTTP API the adapter uses, kept in a dict. `down` makes
    every call answer 503; `calls` records (method, url, headers) for wire checks."""

    def __init__(self) -> None:
        self.blobs: dict[str, bytes] = {}
        self.calls: list[tuple[str, str, dict[str, str]]] = []
        self.down = False

    def request(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        headers: dict[str, str] = kwargs["headers"]
        self.calls.append((method, url, headers))
        if self.down or headers.get("authorization") != f"Bearer {BLOB_TOKEN}":
            return _response(503)
        host = "https://abc.private.blob.vercel-storage.com/"
        if method == "PUT" and url == "https://vercel.com/api/blob/":
            self.blobs[kwargs["params"]["pathname"]] = kwargs["data"]
            return _response(200, b"{}")
        if method == "GET" and url.startswith(host):
            data = self.blobs.get(url.removeprefix(host))
            return _response(404) if data is None else _response(200, data)
        if method == "POST" and url == "https://vercel.com/api/blob/delete":
            for blob_url in kwargs["json"]["urls"]:
                self.blobs.pop(blob_url.removeprefix(host), None)
            return _response(200)
        return _response(400)


def _response(status: int, content: bytes = b"") -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = content
    return response
