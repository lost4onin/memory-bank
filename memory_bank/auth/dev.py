"""Development-only tools: a sign-in so pages can be built before the OAuth apps exist,
and a mascot gallery for visual checks. The composition root never mounts this router
in production. The sign-in stays for local work; production has the real ones."""

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse
from starlette.responses import Response

from memory_bank.auth.oauth import Identity
from memory_bank.auth.users import account_for
from memory_bank.auth.web import SessionCookie
from memory_bank.mascots import load_cycle
from memory_bank.pages.deps import templates

router = APIRouter()

Name = Annotated[str, Form(pattern=r"^[a-z0-9-]{1,32}$")]


@router.post("/dev/login")
def dev_login(request: Request, name: Name) -> Response:
    state = request.app.state
    with state.db_sessions.begin() as db:
        user_id = account_for(db, Identity("dev", name, name), state.email_index, state.clock.now())
    cookie: SessionCookie = state.session_cookie
    response = RedirectResponse("/", status_code=303)
    cookie.attach(response, state.session_store.start(user_id, replacing=cookie.read(request)))
    return response


@router.get("/dev/mascots")
def mascot_gallery(request: Request) -> Response:
    """All fifteen landing mascots on one page, for the 360px check."""
    return templates.TemplateResponse(request, "dev_mascots.html", {"cycle": load_cycle()})
