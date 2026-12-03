"""The archive list."""

from fastapi import APIRouter, Request
from starlette.responses import Response

from memory_bank.archive import Archive
from memory_bank.pages.deps import CurrentUser, Db, Now, templates

router = APIRouter()


@router.get("/archive")
def archive_page(request: Request, user: CurrentUser, db: Db, now: Now) -> Response:
    months = Archive(db, user, now, request.app.state.cipher).months()
    return templates.TemplateResponse(request, "archive.html", {"months": months})
