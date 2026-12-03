"""The archive list."""

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from starlette.responses import Response

from memory_bank.archive import Archive
from memory_bank.pages.deps import CurrentUser, Db, Now, templates

router = APIRouter()


@router.get("/archive")
def archive_page(
    request: Request,
    user: CurrentUser,
    db: Db,
    now: Now,
    q: Annotated[str, Query(max_length=100)] = "",
) -> Response:
    archive = Archive(db, user, now, request.app.state.cipher)
    context = {"months": archive.months(q), "q": q, "year_ago": None if q else archive.year_ago()}
    return templates.TemplateResponse(request, "archive.html", context)


@router.get("/archive/{answer_id}")
def entry_page(
    request: Request, answer_id: uuid.UUID, user: CurrentUser, db: Db, now: Now
) -> Response:
    entry = Archive(db, user, now, request.app.state.cipher).entry(answer_id)
    if entry is None:
        raise HTTPException(404)
    return templates.TemplateResponse(request, "entry.html", {"entry": entry})
