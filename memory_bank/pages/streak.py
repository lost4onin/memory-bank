"""The Streak screen: the run of answered days, the best run, days missed and a 12-week map."""

from datetime import datetime, timedelta

from fastapi import APIRouter, Request
from sqlalchemy.orm import Session
from starlette.responses import Response

from memory_bank.db.models import User
from memory_bank.db.repos import Assignments
from memory_bank.pages.deps import CurrentUser, Db, Now, templates
from memory_bank.streak import HISTORY_DAYS, Streak, streak
from memory_bank.today import local_day

router = APIRouter()


def load_streak(db: Session, user: User, now: datetime) -> Streak:
    today = local_day(now, user.time_zone)
    logged = Assignments(db, user.id).log(today - timedelta(days=HISTORY_DAYS - 1))
    return streak(today, local_day(user.created_at, user.time_zone), logged)


@router.get("/streak")
def streak_page(request: Request, user: CurrentUser, db: Db, now: Now) -> Response:
    return templates.TemplateResponse(
        request, "streak.html", {"streak": load_streak(db, user, now)}
    )
