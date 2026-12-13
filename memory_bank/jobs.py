"""The once-a-day job. Each step runs in its own transaction, holding its (step, date) row
in `job_runs`: a second trigger the same day skips finished steps and those another trigger
is still running, and retries failed ones."""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import partial

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from memory_bank.answers import RETENTION
from memory_bank.crypto import EnvelopeCipher
from memory_bank.db.models import Answer, Assignment, JobRun, RateLimit
from memory_bank.images.storage import StoragePlan, UsageLedger
from memory_bank.images.store import ImageStore, StoreUnavailable
from memory_bank.images.trash import empty_trash
from memory_bank.push.daily import send_reminders
from memory_bank.push.sender import PushSender
from memory_bank.questions.generator import QuestionGenerator
from memory_bank.questions.topup import refill_pool

log = logging.getLogger(__name__)

Step = Callable[[Session, datetime], str]


def purge_expired_photos(image_store: Callable[[Session], ImageStore], plan: StoragePlan) -> Step:
    """Photos of expired answers leave first, and their bytes go back to the owner's quota.
    One the store cannot reach keeps its answer for the next run, so no photo is left behind."""

    def step(db: Session, now: datetime) -> str:
        store, ledger = image_store(db), UsageLedger(db, plan)
        expired = db.execute(
            select(Answer.id, Answer.user_id, Answer.image_ref).where(
                Answer.expires_at <= now, Answer.image_ref.is_not(None)
            )
        ).all()
        held = 0
        for answer_id, user_id, ref in expired:
            if ref is not None and not _discard(store, ledger, user_id, ref, now):
                held += 1
                continue
            db.execute(update(Answer).where(Answer.id == answer_id).values(image_ref=None))
        return f"photos={len(expired) - held} held={held}"

    return step


def _discard(
    store: ImageStore, ledger: UsageLedger, user_id: uuid.UUID, ref: str, now: datetime
) -> bool:
    """False when the store did not answer; the photo waits for the next run."""
    sealed = store.get(user_id, ref)
    if isinstance(sealed, StoreUnavailable):
        return False
    if sealed is not None:
        if isinstance(store.delete(user_id, ref), StoreUnavailable):
            return False
        ledger.release(user_id, len(sealed), now)
    return True


def purge_expired_answers(db: Session, now: datetime) -> str:
    answers = db.execute(delete(Answer).where(Answer.expires_at <= now, Answer.image_ref.is_(None)))
    # A day of slack past retention, so no time zone can still be showing the day.
    cutoff = now.date() - RETENTION - timedelta(days=1)
    days = db.execute(delete(Assignment).where(Assignment.assigned_on < cutoff))
    return f"answers={getattr(answers, 'rowcount', 0)} days={getattr(days, 'rowcount', 0)}"


def purge_rate_limits(db: Session, now: datetime) -> str:
    result = db.execute(delete(RateLimit).where(RateLimit.window_start < now - timedelta(days=1)))
    return f"windows={getattr(result, 'rowcount', 0)}"


def report_storage(plan: StoragePlan) -> Step:
    """A warning in the logs, with the numbers, once photo uploads have paused."""

    def step(db: Session, now: datetime) -> str:
        usage = UsageLedger(db, plan).overall()
        if usage.bytes >= plan.pause_at:
            log.warning(
                "photo uploads paused",
                extra={"bytes": usage.bytes, "pause_at": plan.pause_at, "photos": usage.count},
            )
        return f"bytes={usage.bytes} pause_at={plan.pause_at} photos={usage.count}"

    return step


def daily_steps(
    image_store: Callable[[Session], ImageStore],
    plan: StoragePlan,
    cipher: EnvelopeCipher,
    push: PushSender | None,
    generator: QuestionGenerator | None,
) -> dict[str, Step]:
    """Reminders go first, while the day is young; without a push sender there are none.
    The LLM refill goes last, so a slow provider never holds up the clean-up."""
    reminders = {} if push is None else {"send_reminders": send_reminders(push, cipher)}
    refill = {} if generator is None else {"refill_questions": partial(refill_pool, generator)}
    return (
        reminders
        | {
            "purge_photos": purge_expired_photos(image_store, plan),
            "empty_trash": empty_trash(image_store),
            "purge_answers": purge_expired_answers,
            "purge_rate_limits": purge_rate_limits,
            "report_storage": report_storage(plan),
        }
        | refill
    )


@dataclass(frozen=True)
class StepResult:
    name: str
    status: str
    detail: str


def _open_run(sessions: sessionmaker[Session], name: str, day: date) -> None:
    """Make sure the day's row is there for `_claim` to lock."""
    try:
        with sessions.begin() as db:
            if db.get(JobRun, (name, day)) is None:
                db.add(JobRun(job=name, run_date=day, status="pending"))
    except IntegrityError:
        log.info("another trigger opened the step first", extra={"step": name})


def _claim(db: Session, name: str, day: date) -> JobRun | None:
    """The row, locked until the transaction ends; None while another trigger holds it."""
    return db.scalar(
        select(JobRun)
        .where(JobRun.job == name, JobRun.run_date == day)
        .with_for_update(skip_locked=True)
    )


def run_daily(
    sessions: sessionmaker[Session], now: datetime, steps: dict[str, Step]
) -> list[StepResult]:
    results = []
    for name, step in steps.items():
        _open_run(sessions, name, now.date())
        try:
            with sessions.begin() as db:
                run = _claim(db, name, now.date())
                if run is None:
                    results.append(StepResult(name, "skipped", "already running"))
                    continue
                if run.status == "done":
                    results.append(StepResult(name, "skipped", run.detail))
                    continue
                run.detail = step(db, now)
                run.status = "done"
            results.append(StepResult(name, "done", run.detail))
        except Exception as exc:  # recorded and reported, then the next step still runs
            error = type(exc).__name__
            log.warning("daily step failed", extra={"step": name, "error": error})
            with sessions.begin() as db:
                db.merge(JobRun(job=name, run_date=now.date(), status="failed", detail=error))
            results.append(StepResult(name, "failed", error))
    return results
