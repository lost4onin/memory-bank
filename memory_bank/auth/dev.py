"""Development-only tools: a sign-in so pages can be built before the OAuth apps exist,
and a mascot gallery for visual checks. The composition root never mounts this router
in production. The sign-in goes away once GitHub sign-in is live."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from starlette.responses import Response

from memory_bank.auth.web import SessionCookie
from memory_bank.db.models import User
from memory_bank.mascots import load_cycle
from memory_bank.pages.deps import templates

router = APIRouter()

Name = Annotated[str, Form(pattern=r"^[a-z0-9-]{1,32}$")]


@router.post("/dev/login")
def dev_login(request: Request, name: Name) -> Response:
    state = request.app.state
    with state.db_sessions.begin() as db:
        user = db.scalar(select(User).where(User.provider == "dev", User.provider_user_id == name))
        if user is None:
            user = User(
                id=uuid.uuid4(),
                provider="dev",
                provider_user_id=name,
                display_name=name,
                created_at=state.clock.now(),
            )
            db.add(user)
        user_id = user.id
    cookie: SessionCookie = state.session_cookie
    response = RedirectResponse("/", status_code=303)
    cookie.attach(response, state.session_store.start(user_id, replacing=cookie.read(request)))
    return response


@router.get("/dev/mascots")
def mascot_gallery(request: Request) -> Response:
    """All fifteen landing mascots on one page, for the 360px check."""
    return templates.TemplateResponse(request, "dev_mascots.html", {"cycle": load_cycle()})
