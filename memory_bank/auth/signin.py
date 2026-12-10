"""The browser side of OAuth sign-in. The start route parks a random state and PKCE verifier in
a ten-minute cookie; the callback only trusts a code that comes back with that same state."""

import hmac
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from starlette.responses import Response

from memory_bank.auth.oauth import OAuthProvider, SignInFailed
from memory_bank.auth.users import account_for
from memory_bank.auth.web import SessionCookie
from memory_bank.security.ratelimit import Limit, limit_by_address

FLOW_SECONDS = 600
SIGN_INS = Limit("signin", max_hits=20, window=timedelta(hours=1))
FAILED = "/?signin=failed"

router = APIRouter()


def _provider(request: Request, name: str) -> OAuthProvider:
    provider: OAuthProvider | None = request.app.state.oauth_providers.get(name)
    if provider is None:
        raise HTTPException(404)
    return provider


def _secure(request: Request) -> bool:
    cookie: SessionCookie = request.app.state.session_cookie
    return cookie.secure


def _flow_cookie(request: Request) -> str:
    return "__Host-oauth" if _secure(request) else "oauth"


def _callback_url(request: Request, name: str) -> str:
    url = str(request.url_for("oauth_callback", provider=name))
    # Behind Vercel's proxy the app can see plain http; the registered callback is https.
    if _secure(request) and url.startswith("http://"):
        return "https://" + url.removeprefix("http://")
    return url


def _end_flow(request: Request, response: Response) -> Response:
    response.delete_cookie(
        _flow_cookie(request), httponly=True, samesite="lax", secure=_secure(request)
    )
    return response


@router.get("/auth/{provider}")
def start(request: Request, provider: str) -> Response:
    chosen = _provider(request, provider)
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    url = chosen.authorize_url(_callback_url(request, provider), state, verifier)
    response = RedirectResponse(url, status_code=303)
    response.set_cookie(
        _flow_cookie(request),
        f"{state}.{verifier}",
        max_age=FLOW_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_secure(request),
    )
    return response


@router.get(
    "/auth/{provider}/callback",
    name="oauth_callback",
    dependencies=[Depends(limit_by_address(SIGN_INS))],
)
def callback(request: Request, provider: str, code: str = "", state: str = "") -> Response:
    chosen = _provider(request, provider)
    expected, _, verifier = request.cookies.get(_flow_cookie(request), "").partition(".")
    if not (code and expected and hmac.compare_digest(state.encode(), expected.encode())):
        return _end_flow(request, RedirectResponse(FAILED, status_code=303))
    identity = chosen.identity(_callback_url(request, provider), code, verifier)
    if isinstance(identity, SignInFailed):
        return _end_flow(request, RedirectResponse(FAILED, status_code=303))
    app = request.app.state
    with app.db_sessions.begin() as db:
        user_id = account_for(db, identity, app.email_index, app.clock.now())
    cookie: SessionCookie = app.session_cookie
    response = RedirectResponse("/today", status_code=303)
    cookie.attach(response, app.session_store.start(user_id, replacing=cookie.read(request)))
    return _end_flow(request, response)
