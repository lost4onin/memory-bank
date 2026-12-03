"""Shared dependencies for server-rendered pages: a database session per request,
the signed-in user and the template renderer."""

from collections.abc import Iterator
from datetime import datetime
from importlib.resources import files
from typing import Annotated

from fastapi import Depends, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from memory_bank.auth.web import UserId
from memory_bank.db.models import User

templates = Jinja2Templates(directory=str(files("memory_bank").joinpath("templates")))


def db_session(request: Request) -> Iterator[Session]:
    """One transaction per request, committed when the route returns normally."""
    with request.app.state.db_sessions.begin() as session:
        yield session


Db = Annotated[Session, Depends(db_session)]


def current_user(user_id: UserId, db: Db) -> User:
    return db.get_one(User, user_id)


CurrentUser = Annotated[User, Depends(current_user)]


def now(request: Request) -> datetime:
    return request.app.state.clock.now()  # type: ignore[no-any-return]


Now = Annotated[datetime, Depends(now)]
