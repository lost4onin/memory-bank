"""Today: the sealed card, then skip or report."""

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from starlette.responses import Response

from memory_bank.pages.deps import CurrentUser, Db, Now, templates
from memory_bank.today import TodayService

router = APIRouter()


@router.get("/today")
def today_page(request: Request, user: CurrentUser, db: Db, now: Now) -> Response:
    today = TodayService(db, user, now).get()
    return templates.TemplateResponse(request, "today.html", {"today": today})


@router.post("/today/skip")
def skip(user: CurrentUser, db: Db, now: Now) -> Response:
    TodayService(db, user, now).skip()
    return RedirectResponse("/today", status_code=303)


@router.post("/today/report")
def report(user: CurrentUser, db: Db, now: Now) -> Response:
    TodayService(db, user, now).report()
    return RedirectResponse("/today", status_code=303)
