"""CSRF protection on top of SameSite=Lax: a signed double-submit token.

The cookie holds `random.signature`; every unsafe request must echo the same value
in the `X-CSRF-Token` header (fetch) or a `csrf_token` form field (plain forms).
Templates read the current token from `request.state.csrf_token`."""

import hashlib
import hmac
import secrets
from collections.abc import Awaitable, Callable

from fastapi import Depends, FastAPI, HTTPException, Request
from starlette.responses import Response

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
HEADER = "x-csrf-token"
FORM_FIELD = "csrf_token"
_FORM_TYPES = ("application/x-www-form-urlencoded", "multipart/form-data")


class CsrfTokens:
    def __init__(self, secret: bytes) -> None:
        self._key = hmac.new(secret, b"memory-bank/csrf", hashlib.sha256).digest()

    def _sign(self, raw: str) -> str:
        return hmac.new(self._key, raw.encode(), hashlib.sha256).hexdigest()

    def issue(self) -> str:
        raw = secrets.token_urlsafe(24)
        return f"{raw}.{self._sign(raw)}"

    def is_valid(self, token: str) -> bool:
        raw, _, signature = token.partition(".")
        return bool(raw) and hmac.compare_digest(signature, self._sign(raw))


def install_csrf(app: FastAPI, secret: bytes, *, secure: bool) -> None:
    """Call before any route is added, so every route gets the check."""
    tokens = CsrfTokens(secret)
    cookie = "__Host-csrf" if secure else "csrf"

    async def issue_cookie(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        current = request.cookies.get(cookie, "")
        fresh = not tokens.is_valid(current)
        request.state.csrf_token = tokens.issue() if fresh else current
        response = await call_next(request)
        if fresh:
            response.set_cookie(
                cookie, request.state.csrf_token, httponly=True, samesite="lax", secure=secure
            )
        return response

    async def verify(request: Request) -> None:
        if request.method in SAFE_METHODS:
            return
        if request.headers.get("sec-fetch-site") == "cross-site":
            raise HTTPException(403)
        sent = request.headers.get(HEADER, "")
        if not sent and request.headers.get("content-type", "").startswith(_FORM_TYPES):
            value = (await request.form()).get(FORM_FIELD, "")
            sent = value if isinstance(value, str) else ""
        expected = request.cookies.get(cookie, "")
        if not (tokens.is_valid(expected) and hmac.compare_digest(sent, expected)):
            raise HTTPException(403)

    app.middleware("http")(issue_cookie)
    app.router.dependencies.append(Depends(verify))
