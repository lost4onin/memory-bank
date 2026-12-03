"""Today's question for one user: assigned once per local day, then skipped, reported
or answered. Time comes from the clock handed in."""

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from memory_bank.db.models import Question, QuestionStatus, User
from memory_bank.db.repos import Answers, Assignments, Reports
from memory_bank.questions.picker import Candidate, pick_question
from memory_bank.questions.tones import Tone


def local_day(now: datetime, time_zone: str) -> date:
    try:
        zone = ZoneInfo(time_zone)
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    return now.astimezone(zone).date()


@dataclass(frozen=True)
class Today:
    assignment_id: int
    day: date
    question_id: int
    text: str
    tone: Tone
    skipped: bool
    kept_until: date | None
    reported: bool

    @property
    def answered(self) -> bool:
        return self.kept_until is not None


class TodayService:
    def __init__(self, db: Session, user: User, now: datetime) -> None:
        self._db = db
        self._user = user
        self._now = now
        self._day = local_day(now, user.time_zone)
        self._assignments = Assignments(db, user.id)
        self._reports = Reports(db, user.id)

    def _pick(self) -> int | None:
        reported = self._reports.question_ids()
        pool = [
            Candidate(id=qid, tone=tone)
            for qid, tone in self._db.execute(
                select(Question.id, Question.tone).where(Question.status == QuestionStatus.ACTIVE)
            )
            if qid not in reported
        ]
        return pick_question(
            user_id=self._user.id,
            day=self._day,
            setting=self._user.tone_setting,
            pool=pool,
            history=self._assignments.history(),
        )

    def get(self) -> Today | None:
        """Today's question, assigning one on the first visit of the day.
        None only when no active question fits the user's tone setting."""
        assignment = self._assignments.on(self._day)
        if assignment is None:
            question_id = self._pick()
            if question_id is None:
                return None
            try:
                with self._db.begin_nested():
                    assignment = self._assignments.add(question_id, self._day)
            except IntegrityError:  # a parallel request assigned it first
                assignment = self._assignments.on(self._day)
                if assignment is None:
                    raise
        question = self._db.get_one(Question, assignment.question_id)
        answer = Answers(self._db, self._user.id).for_assignment(assignment.id)
        return Today(
            assignment_id=assignment.id,
            day=self._day,
            question_id=question.id,
            text=question.text,
            tone=question.tone,
            skipped=assignment.skipped_at is not None,
            kept_until=None if answer is None else answer.expires_at.date(),
            reported=question.id in self._reports.question_ids(),
        )

    def skip(self) -> None:
        today = self.get()
        if today is None or today.answered:
            return
        assignment = self._assignments.on(self._day)
        if assignment is not None and assignment.skipped_at is None:
            assignment.skipped_at = self._now

    def report(self) -> None:
        today = self.get()
        if today is not None:
            self._reports.add(today.question_id, self._now)
