"""Photos in a private Vercel Blob store, spoken to over its HTTP API (version 13).

A reference is the blob's pathname, `photos/<owner id>/<random hex>`, so a read or delete that
names anyone else is refused here, before any request leaves. Private blobs are only readable
with the store's token; the app streams them to their owner and never hands out a URL."""

import re
import uuid
from collections.abc import Callable
from datetime import datetime

import requests

from memory_bank.images.store import StoreUnavailable

API = "https://vercel.com/api/blob"
API_VERSION = "13"
# Connect and read timeout. A 400 KB photo goes up well inside it on a phone-sized function.
TIMEOUT_SECONDS = 10.0
TOKEN_PATTERN = r"^vercel_blob_rw_[A-Za-z0-9]+_\S+$"  # noqa: S105 (a shape, not a secret)

_REF = re.compile(r"^photos/(?P<owner>[0-9a-f-]{36})/[0-9a-f]{32}$")


class BlobImageStore:
    """Every failure, a timeout or any status but the expected ones, is `StoreUnavailable`.
    Failures never carry the token, the URL or the reply body."""

    def __init__(
        self, token: str, request: Callable[..., requests.Response] = requests.request
    ) -> None:
        if re.match(TOKEN_PATTERN, token) is None:
            raise ValueError("not a Vercel Blob read-write token")
        self._store_id = token.split("_")[3]
        self._token = token
        self._request = request

    def _headers(self) -> dict[str, str]:
        return {
            "authorization": f"Bearer {self._token}",
            "x-api-version": API_VERSION,
            "x-vercel-blob-store-id": self._store_id,
        }

    def _url(self, ref: str) -> str:
        return f"https://{self._store_id}.private.blob.vercel-storage.com/{ref}"

    def _call(self, method: str, url: str, **kwargs: object) -> requests.Response | None:
        try:
            return self._request(method, url, timeout=TIMEOUT_SECONDS, **kwargs)
        except requests.RequestException:
            return None

    def put(self, user_id: uuid.UUID, data: bytes, now: datetime) -> str | StoreUnavailable:
        ref = f"photos/{user_id}/{uuid.uuid4().hex}"
        headers = self._headers() | {
            "x-vercel-blob-access": "private",
            "x-add-random-suffix": "0",
            "x-allow-overwrite": "0",
            "x-content-type": "application/octet-stream",
        }
        response = self._call(
            "PUT", f"{API}/", params={"pathname": ref}, headers=headers, data=data
        )
        return ref if response is not None and response.status_code == 200 else StoreUnavailable()

    def get(self, user_id: uuid.UUID, ref: str) -> bytes | StoreUnavailable | None:
        if not _owned_by(user_id, ref):
            return None
        response = self._call("GET", self._url(ref), headers=self._headers())
        if response is None or response.status_code not in (200, 404):
            return StoreUnavailable()
        return response.content if response.status_code == 200 else None

    def delete(self, user_id: uuid.UUID, ref: str) -> StoreUnavailable | None:
        if not _owned_by(user_id, ref):
            return None
        response = self._call(
            "POST", f"{API}/delete", headers=self._headers(), json={"urls": [self._url(ref)]}
        )
        return None if response is not None and response.status_code == 200 else StoreUnavailable()


def _owned_by(user_id: uuid.UUID, ref: str) -> bool:
    match = _REF.match(ref)
    return match is not None and match["owner"] == str(user_id)
