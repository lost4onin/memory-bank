"""The archive list, one day in full, and its photo."""

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from starlette.responses import Response

from memory_bank.answers import remove_photo
from memory_bank.archive import Archive
from memory_bank.db.repos import Answers
from memory_bank.images.store import StoreUnavailable
from memory_bank.pages.deps import CurrentUser, Db, Now, PhotoDesk, templates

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


@router.get("/archive/{answer_id}/photo")
def entry_photo(
    answer_id: uuid.UUID, user: CurrentUser, db: Db, now: Now, photos: PhotoDesk
) -> Response:
    """Only ever through this signed-in route, never a public URL, and never in a shared cache."""
    ref = Answers(db, user.id).photo_ref(answer_id, now)
    data = None if ref is None else photos.open(user.id, ref)
    if isinstance(data, StoreUnavailable):
        raise HTTPException(503)
    if data is None:
        raise HTTPException(404)
    return Response(
        data, media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"}
    )


@router.post("/archive/{answer_id}/photo/delete")
def delete_photo(
    request: Request, answer_id: uuid.UUID, user: CurrentUser, db: Db, now: Now, photos: PhotoDesk
) -> Response:
    entry = Archive(db, user, now, request.app.state.cipher).entry(answer_id)
    if entry is None:
        raise HTTPException(404)
    if remove_photo(db, user.id, answer_id, photos, now) is not None:
        context = {"entry": entry, "store_down": True}
        return templates.TemplateResponse(request, "entry.html", context, status_code=503)
    return RedirectResponse(f"/archive/{answer_id}", status_code=303)
