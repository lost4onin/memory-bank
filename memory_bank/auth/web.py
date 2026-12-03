"""The HTTP side of sessions: the cookie, the `current_user_id` guard and logout."""

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from starlette.responses import Response

from memory_bank.auth.sessions import LIFETIME, SessionStore


@dataclass(frozen=True)
class SessionCookie:
    secure: bool

    @property
    def name(self) -> str:
        return "__Host-session" if self.secure else "session"

    def read(self, request: Request) -> str:
        return request.cookies.get(self.name, "")

    def attach(self, response: Response, value: str) -> None:
        response.set_cookie(
            self.name,
            value,
            max_age=int(LIFETIME.total_seconds()),
            httponly=True,
            samesite="lax",
            secure=self.secure,
        )

    def clear(self, response: Response) -> None:
        response.delete_cookie(self.name, httponly=True, samesite="lax", secure=self.secure)


def current_user_id(request: Request) -> uuid.UUID:
    """Route dependency: the signed-in user's id, or 401."""
    store: SessionStore = request.app.state.session_store
    cookie: SessionCookie = request.app.state.session_cookie
    user_id = store.user_for(cookie.read(request))
    if user_id is None:
        raise HTTPException(401)
    return user_id


UserId = Annotated[uuid.UUID, Depends(current_user_id)]
router = APIRouter()


@router.post("/auth/logout")
def logout(request: Request, _: UserId) -> Response:
    cookie: SessionCookie = request.app.state.session_cookie
    request.app.state.session_store.end(cookie.read(request))
    response = RedirectResponse("/", status_code=303)
    cookie.clear(response)
    return response
