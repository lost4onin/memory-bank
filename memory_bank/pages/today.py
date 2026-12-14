"""Today: the sealed card, then skip or report."""

from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from starlette.responses import Response

from memory_bank.pages.deps import CurrentUser, Db, Now, mascot, templates
from memory_bank.pages.streak import load_streak
from memory_bank.security.ratelimit import Limit, limit_by_address
from memory_bank.today import TodayService, local_day

router = APIRouter()
REPORTS = Limit("report", max_hits=10, window=timedelta(hours=1))


@router.get("/today")
def today_page(request: Request, user: CurrentUser, db: Db, now: Now) -> Response:
    today = TodayService(db, user, now).get()
    day = local_day(now, user.time_zone)
    joined = local_day(user.created_at, user.time_zone)
    return templates.TemplateResponse(
        request,
        "today.html",
        {
            "today": today,
            "owner": user.id,
            "tone": user.tone_setting,
            "mascot": mascot(request, day, joined),
            "streak": load_streak(db, user, now).current,
        },
    )


@router.post("/today/skip")
def skip(user: CurrentUser, db: Db, now: Now) -> Response:
    TodayService(db, user, now).skip()
    return RedirectResponse("/today", status_code=303)


@router.post("/today/report", dependencies=[Depends(limit_by_address(REPORTS))])
def report(user: CurrentUser, db: Db, now: Now) -> Response:
    TodayService(db, user, now).report()
    return RedirectResponse("/today", status_code=303)


@router.get("/menu")
def menu(request: Request, user: CurrentUser, now: Now) -> Response:
    day = local_day(now, user.time_zone)
    joined = local_day(user.created_at, user.time_zone)
    return templates.TemplateResponse(
        request, "menu.html", {"mascot": mascot(request, day, joined)}
    )
