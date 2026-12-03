"""Settings (tone dial, sign out) and the public privacy page."""

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse
from starlette.responses import Response

from memory_bank.answers import RETENTION
from memory_bank.pages.deps import CurrentUser, templates
from memory_bank.questions.tones import ToneSetting

router = APIRouter()


@router.get("/settings")
def settings_page(request: Request, user: CurrentUser) -> Response:
    saved = request.query_params.get("saved") == "1"
    return templates.TemplateResponse(
        request,
        "settings.html",
        {"tone": user.tone_setting, "tones": list(ToneSetting), "saved": saved},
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
