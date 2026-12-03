"""The once-a-day job. Each step runs in its own transaction and records itself in
`job_runs` under (step, date): a second trigger the same day skips finished steps and
retries failed ones."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from memory_bank.answers import RETENTION
from memory_bank.db.models import Answer, Assignment, JobRun, RateLimit

log = logging.getLogger(__name__)

Step = Callable[[Session, datetime], str]


def purge_expired_answers(db: Session, now: datetime) -> str:
    answers = db.execute(delete(Answer).where(Answer.expires_at <= now))
    # A day of slack past retention, so no time zone can still be showing the day.
    cutoff = now.date() - RETENTION - timedelta(days=1)
    days = db.execute(delete(Assignment).where(Assignment.assigned_on < cutoff))
    return f"answers={getattr(answers, 'rowcount', 0)} days={getattr(days, 'rowcount', 0)}"


def purge_rate_limits(db: Session, now: datetime) -> str:
    result = db.execute(delete(RateLimit).where(RateLimit.window_start < now - timedelta(days=1)))
    return f"windows={getattr(result, 'rowcount', 0)}"


STEPS: dict[str, Step] = {
    "purge_answers": purge_expired_answers,
    "purge_rate_limits": purge_rate_limits,
}


@dataclass(frozen=True)
class StepResult:
    name: str
    status: str
    detail: str


def run_daily(
    sessions: sessionmaker[Session], now: datetime, steps: dict[str, Step] = STEPS
) -> list[StepResult]:
    results = []
    for name, step in steps.items():
        with sessions() as db:
            done = db.scalar(
                select(JobRun).where(
                    JobRun.job == name, JobRun.run_date == now.date(), JobRun.status == "done"
                )
            )
        if done is not None:
            results.append(StepResult(name, "skipped", done.detail))
            continue
        try:
            with sessions.begin() as db:
                detail = step(db, now)
                db.merge(JobRun(job=name, run_date=now.date(), status="done", detail=detail))
            results.append(StepResult(name, "done", detail))
        except Exception as exc:  # recorded and reported, then the next step still runs
            log.warning("daily step failed", extra={"step": name, "error": type(exc).__name__})
            with sessions.begin() as db:
                db.merge(
                    JobRun(
                        job=name, run_date=now.date(), status="failed", detail=type(exc).__name__
                    )
                )
            results.append(StepResult(name, "failed", type(exc).__name__))
    return results
