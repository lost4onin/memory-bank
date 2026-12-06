"""The daily reminder step: one nudge per subscribed browser whose owner still has today's
question waiting. Each send gets one retry after a pause; three failures in a row mean the
push service is having a bad day, so the rest wait for tomorrow instead of hanging the job."""

import json
import logging
import time
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from memory_bank.crypto import CryptoError, EnvelopeCipher
from memory_bank.db.models import PushSubscription, User
from memory_bank.db.repos import Answers, Assignments
from memory_bank.push.sender import Delivery, PushSender
from memory_bank.push.subscriptions import Reminders
from memory_bank.today import local_day

log = logging.getLogger(__name__)

REMINDER = json.dumps({"title": "Cherish it", "body": "Today's question is waiting."})
RETRY_PAUSE_SECONDS = 2.0
GIVE_UP_AFTER = 3

Step = Callable[[Session, datetime], str]


def _still_waiting(db: Session, user: User, now: datetime) -> bool:
    assignment = Assignments(db, user.id).on(local_day(now, user.time_zone))
    if assignment is None:
        return True
    if assignment.skipped_at is not None:
        return False
    return Answers(db, user.id).for_assignment(assignment.id) is None


def send_reminders(
    sender: PushSender, cipher: EnvelopeCipher, pause: Callable[[float], None] = time.sleep
) -> Step:
    def step(db: Session, now: datetime) -> str:
        counts = dict.fromkeys(("sent", "gone", "failed", "quiet", "held"), 0)
        failures_in_a_row = 0
        rows = db.execute(
            select(PushSubscription, User)
            .join(User, User.id == PushSubscription.user_id)
            .order_by(PushSubscription.id)
        ).all()
        for subscription, user in rows:
            if failures_in_a_row >= GIVE_UP_AFTER:
                counts["held"] += 1
                continue
            if not _still_waiting(db, user, now):
                counts["quiet"] += 1
                continue
            keys = cipher.decrypt(user.id, subscription.keys_ciphertext)
            result = Delivery.GONE
            if not isinstance(keys, CryptoError):
                result = sender.send(subscription.endpoint, json.loads(keys), REMINDER)
                if result is Delivery.FAILED:
                    pause(RETRY_PAUSE_SECONDS)
                    result = sender.send(subscription.endpoint, json.loads(keys), REMINDER)
            if result is Delivery.GONE:
                Reminders(db, user, cipher).unsubscribe(subscription.endpoint)
            failures_in_a_row = failures_in_a_row + 1 if result is Delivery.FAILED else 0
            counts[result.value] += 1
        if counts["failed"] or counts["held"]:
            log.warning("some reminders did not go out", extra=counts)
        return " ".join(f"{name}={count}" for name, count in counts.items())

    return step
