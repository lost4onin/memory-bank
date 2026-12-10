"""Settings (tone dial, reminders, sign out) and the public privacy page."""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from starlette.responses import Response

from memory_bank.account import delete_account, export_zip
from memory_bank.answers import RETENTION
from memory_bank.archive import Archive
from memory_bank.auth.users import sign_ins
from memory_bank.auth.web import SessionCookie
from memory_bank.db.repos import Answers
from memory_bank.images.storage import MB, StoragePlan, UsageLedger
from memory_bank.images.store import StoreUnavailable
from memory_bank.pages.deps import CurrentUser, Db, Now, PhotoDesk, templates
from memory_bank.push.subscriptions import REMINDER_TIME_UTC
from memory_bank.questions.tones import ToneSetting
from memory_bank.security.ratelimit import Limit, limit_by_address

router = APIRouter()
EXPORTS = Limit("export", max_hits=5, window=timedelta(hours=1))
CONFIRM = "delete"


@router.get("/settings")
def settings_page(request: Request, user: CurrentUser, db: Db) -> Response:
    saved = request.query_params.get("saved") == "1"
    plan: StoragePlan = request.app.state.storage_plan
    ledger = UsageLedger(db, plan)
    return templates.TemplateResponse(
        request,
        "settings.html",
        {
            "tone": user.tone_setting,
            "tones": list(ToneSetting),
            "saved": saved,
            "confirm": CONFIRM,
            "wrong_confirm": request.query_params.get("confirm") == "wrong",
            "photo_mb": ledger.of_user(user.id).bytes / MB,
            "quota_mb": plan.user_quota // MB,
            "uploads_paused": ledger.paused(),
            "push_key": request.app.state.vapid_public_key,
            "push_enabled": user.push_enabled,
            "reminder_time": REMINDER_TIME_UTC.strftime("%H:%M"),
        },
    )


@router.post("/settings/tone")
def save_tone(
    user: CurrentUser, tone: Annotated[ToneSetting, Form()], back: Annotated[str, Form()] = ""
) -> Response:
    user.tone_setting = tone
    target = "/today" if back == "today" else "/settings?saved=1"
    return RedirectResponse(target, status_code=303)


@router.get("/privacy")
def privacy_page(request: Request) -> Response:
    return templates.TemplateResponse(request, "privacy.html", {"retention_days": RETENTION.days})


@router.get("/settings/export", dependencies=[Depends(limit_by_address(EXPORTS))])
def export(request: Request, user: CurrentUser, db: Db, now: Now, photos: PhotoDesk) -> Response:
    entries = Archive(db, user, now, request.app.state.cipher).entries()
    answers = Answers(db, user.id)
    kept = {}
    for entry in entries:
        ref = None if entry.answer_id is None else answers.photo_ref(entry.answer_id, now)
        data = None if ref is None else photos.open(user.id, ref)
        if isinstance(data, StoreUnavailable):  # half an export would look complete
            raise HTTPException(503)
        if entry.answer_id is not None and data is not None:
            kept[entry.answer_id] = data
    return Response(
        export_zip(user, sign_ins(db, user.id), entries, kept, now),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="cherish-it-{now.date()}.zip"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/settings/delete")
def delete(
    request: Request,
    user: CurrentUser,
    db: Db,
    now: Now,
    confirm: Annotated[str, Form(max_length=20)],
) -> Response:
    if confirm.strip().casefold() != CONFIRM:
        return RedirectResponse("/settings?confirm=wrong", status_code=303)
    delete_account(db, UsageLedger(db, request.app.state.storage_plan), user.id, now)
    cookie: SessionCookie = request.app.state.session_cookie
    response = RedirectResponse("/", status_code=303)
    cookie.clear(response)
    return response
