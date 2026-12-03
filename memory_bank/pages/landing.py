"""The signed-out front door. Signed-in visitors go straight to Today."""

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from starlette.responses import Response

from memory_bank.pages.deps import Now, mascot, templates

router = APIRouter()


@router.get("/")
def landing(request: Request, now: Now) -> Response:
    state = request.app.state
    if state.session_store.user_for(state.session_cookie.read(request)) is not None:
        return RedirectResponse("/today", status_code=303)
    return templates.TemplateResponse(
        request,
        "landing.html",
        {"dev_login": state.development, "mascot": mascot(request, now.date(), None)},
    )
