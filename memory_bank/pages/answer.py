"""The answer page: a textarea and a save that is safe to press twice."""

import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from starlette.responses import Response

from memory_bank.answers import MAX_TEXT, AnswerService, SaveError
from memory_bank.pages.deps import CurrentUser, Db, Now, templates
from memory_bank.security.ratelimit import Limit, limit_by_address
from memory_bank.today import TodayService

router = APIRouter()

_MESSAGES = {
    SaveError.EMPTY: "Write something first, even one word.",
    SaveError.TOO_LONG: f"That is longer than {MAX_TEXT} characters.",
}
SAVES = Limit("answer", max_hits=20, window=timedelta(hours=1))


def _form(request: Request, today: object, text: str, error: str, status: int) -> Response:
    return templates.TemplateResponse(
        request,
        "answer.html",
        {
            "today": today,
            "text": text,
            "error": error,
            "client_key": uuid.uuid4(),
            "max_text": MAX_TEXT,
        },
        status_code=status,
    )


@router.get("/answer")
def answer_page(request: Request, user: CurrentUser, db: Db, now: Now) -> Response:
    today = TodayService(db, user, now).get()
    if today is None or today.answered or today.skipped:
        return RedirectResponse("/today", status_code=303)
    return _form(request, today, "", "", 200)


@router.post("/answer", dependencies=[Depends(limit_by_address(SAVES))])
def save_answer(
    request: Request,
    user: CurrentUser,
    db: Db,
    now: Now,
    text: Annotated[str, Form(max_length=MAX_TEXT * 2)],
    client_key: Annotated[uuid.UUID, Form()],
) -> Response:
    result = AnswerService(db, user, now, request.app.state.cipher).save_text(text, client_key)
    if result in _MESSAGES:
        today = TodayService(db, user, now).get()
        return _form(request, today, text, _MESSAGES[SaveError(result)], 400)
    return RedirectResponse("/today", status_code=303)
