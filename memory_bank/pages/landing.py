"""The signed-out front door. Signed-in visitors go straight to Today; a stale cookie is
explained once and cleared."""

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from starlette.responses import Response

from memory_bank.pages.deps import Now, mascot, templates

router = APIRouter()


@router.get("/")
def landing(request: Request, now: Now, signin: str = "") -> Response:
    state = request.app.state
    presented = state.session_cookie.read(request)
    if state.session_store.user_for(presented) is not None:
        return RedirectResponse("/today", status_code=303)
    expired = bool(presented)
    response = templates.TemplateResponse(
        request,
        "landing.html",
        {
            "dev_login": state.development,
            "mascot": mascot(request, now.date(), None),
            "expired": expired,
            "github": "github" in state.oauth_providers,
            "google": "google" in state.oauth_providers,
            "email": state.passwords is not None,
            "signin_failed": signin == "failed",
        },
    )
    if expired:
        state.session_cookie.clear(response)
    return response
