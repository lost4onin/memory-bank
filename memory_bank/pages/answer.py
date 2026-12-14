"""The answer page: words, a photo or both, and a save that is safe to press twice.
The page's script saves through `/api/answers`; the plain form is the no-script path."""

import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from starlette.responses import Response

from memory_bank.answers import MAX_TEXT, AnswerService, Saved, SaveError
from memory_bank.db.models import User
from memory_bank.errors import ErrorKind, error_response
from memory_bank.images.pipeline import MAX_INPUT_BYTES, Rejection
from memory_bank.images.storage import MB, Refusal, StoragePlan, UsageLedger
from memory_bank.images.store import StoreUnavailable
from memory_bank.pages.deps import CurrentUser, Db, Now, PhotoDesk, templates
from memory_bank.security.ratelimit import Limit, limit_by_address
from memory_bank.today import TodayService

router = APIRouter()

SAVES = Limit("answer", max_hits=20, window=timedelta(hours=1))
_MESSAGES: dict[str, str] = {
    SaveError.EMPTY: "Write something or add a photo first.",
    SaveError.TOO_LONG: f"That is longer than {MAX_TEXT} characters.",
    SaveError.PASSED: "That question's day ended before your answer arrived. "
    "Your words are still here, under today's question.",
    Refusal.PAUSED: "Photo uploads are paused for everyone while storage is nearly full. "
    "Text answers still work.",
    **{r: r.value for r in Rejection},
}
STORE_DOWN = "The photo store did not answer. Nothing was saved; try again in a moment."


def _photo_block(request: Request, db: Session, user: User) -> str:
    """Why the photo picker is off, or an empty string when it is on."""
    plan: StoragePlan = request.app.state.storage_plan
    ledger = UsageLedger(db, plan)
    if ledger.paused():
        return _MESSAGES[Refusal.PAUSED]
    if ledger.of_user(user.id).bytes >= plan.user_quota:
        return _quota_message(plan)
    return ""


def _quota_message(plan: StoragePlan) -> str:
    return (
        f"Your {plan.user_quota // MB} MB of photo space is full. Text answers still work, and "
        "deleting an old photo from its day in the archive makes room."
    )


def _form(
    request: Request, db: Session, user: User, today: object, text: str, error: str, status: int
) -> Response:
    return templates.TemplateResponse(
        request,
        "answer.html",
        {
            "today": today,
            "owner": user.id,
            "text": text,
            "error": error,
            "client_key": uuid.uuid4(),
            "max_text": MAX_TEXT,
            "photo_block": _photo_block(request, db, user),
            "photo_space": UsageLedger(db, request.app.state.storage_plan).meter(user.id),
            "max_photo_mb": MAX_INPUT_BYTES // MB,
            "max_photo_bytes": MAX_INPUT_BYTES,
            "photo_limits": request.app.state.storage_plan.photo,
            "too_large": Rejection.TOO_LARGE.value,
        },
        status_code=status,
    )


@router.get("/answer")
def answer_page(request: Request, user: CurrentUser, db: Db, now: Now) -> Response:
    today = TodayService(db, user, now).get()
    if today is None or today.answered or today.skipped:
        return RedirectResponse("/today", status_code=303)
    return _form(request, db, user, today, "", "", 200)


Outcome = Saved | SaveError | Rejection | Refusal | StoreUnavailable
_CONTENT_ERRORS: frozenset[Outcome] = frozenset({SaveError.EMPTY, SaveError.TOO_LONG, *Rejection})


@dataclass(frozen=True)
class Submission:
    text: str
    outcome: Outcome


def submit(
    request: Request,
    user: CurrentUser,
    db: Db,
    now: Now,
    photos: PhotoDesk,
    client_key: Annotated[uuid.UUID, Form()],
    assignment_id: Annotated[int, Form()],
    text: Annotated[str, Form(max_length=MAX_TEXT * 2)] = "",
    photo: Annotated[UploadFile | None, File()] = None,
) -> Submission:
    raw = photo.file.read(MAX_INPUT_BYTES + 1) if photo is not None else b""
    service = AnswerService(db, user, now, request.app.state.cipher, photos)
    return Submission(text, service.save(text, client_key, assignment_id, raw or None))


Submitted = Annotated[Submission, Depends(submit)]


def _message(request: Request, outcome: SaveError | Rejection | Refusal | StoreUnavailable) -> str:
    if isinstance(outcome, StoreUnavailable):
        return STORE_DOWN
    if outcome is Refusal.OVER_QUOTA:
        return _quota_message(request.app.state.storage_plan)
    if outcome is SaveError.ALREADY_DONE:
        return "Today's question already has an answer, or was skipped."
    if outcome is SaveError.NO_QUESTION:
        return "There is no question to answer today."
    return _MESSAGES[outcome]


@router.post("/answer", dependencies=[Depends(limit_by_address(SAVES))])
def save_answer(
    request: Request, user: CurrentUser, db: Db, now: Now, submission: Submitted
) -> Response:
    outcome = submission.outcome
    if isinstance(outcome, Saved):
        return RedirectResponse("/today#answered", status_code=303)
    if outcome in (SaveError.ALREADY_DONE, SaveError.NO_QUESTION):
        return RedirectResponse("/today", status_code=303)
    today = TodayService(db, user, now).get()
    status = 503 if isinstance(outcome, StoreUnavailable) else 400
    return _form(request, db, user, today, submission.text, _message(request, outcome), status)


@router.post("/api/answers", dependencies=[Depends(limit_by_address(SAVES))])
def save_answer_api(request: Request, submission: Submitted) -> Response:
    """The page script's save: 204 when kept, otherwise the error shape with the reason."""
    outcome = submission.outcome
    if isinstance(outcome, Saved):
        return Response(status_code=204)
    if isinstance(outcome, StoreUnavailable):  # the page keeps it in the outbox and tries later
        return error_response(503, ErrorKind.UNAVAILABLE, message=STORE_DOWN)
    if outcome in _CONTENT_ERRORS:
        return error_response(400, ErrorKind.VALIDATION, message=_message(request, outcome))
    return error_response(409, ErrorKind.CONFLICT, message=_message(request, outcome))
