"""Shared dependencies for server-rendered pages: a database session per request,
the signed-in user and the template renderer."""

from collections.abc import Iterator
from datetime import date, datetime
from importlib.resources import files
from typing import Annotated

from fastapi import Depends, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from memory_bank.auth.web import UserId
from memory_bank.db.models import User
from memory_bank.images.photos import Photos
from memory_bank.mascots import Mascot, load_cycle, mascot_for

templates = Jinja2Templates(directory=str(files("memory_bank").joinpath("templates")))


def db_session(request: Request) -> Iterator[Session]:
    """One transaction per request, committed when the route returns normally."""
    with request.app.state.db_sessions.begin() as session:
        yield session


# "function" scope commits before the reply leaves; the default commits after it, when the page has
# already been told "saved" and a failed commit has nobody left to tell.
Db = Annotated[Session, Depends(db_session, scope="function")]


def current_user(user_id: UserId, db: Db) -> User:
    return db.get_one(User, user_id)


CurrentUser = Annotated[User, Depends(current_user)]


def now(request: Request) -> datetime:
    return request.app.state.clock.now()  # type: ignore[no-any-return]


Now = Annotated[datetime, Depends(now)]


def mascot(request: Request, today: date, joined: date | None) -> Mascot:
    """The day's mascot. Development builds accept `?mascot=<id>` to force one."""
    cycle = load_cycle()
    forced = request.query_params.get("mascot", "")
    if request.app.state.development:
        for candidate in cycle:
            if candidate.id == forced:
                return candidate
    return mascot_for(today, joined, cycle)


def photos(request: Request, db: Db) -> Photos:
    state = request.app.state
    return Photos(db, state.image_store(db), state.storage_plan, state.cipher)


PhotoDesk = Annotated[Photos, Depends(photos)]
