"""The archive list."""

from typing import Annotated

from fastapi import APIRouter, Query, Request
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
    months = Archive(db, user, now, request.app.state.cipher).months(q)
    return templates.TemplateResponse(request, "archive.html", {"months": months, "q": q})
