import json
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from memory_bank.answers import AnswerService
from memory_bank.crypto import EnvelopeCipher
from memory_bank.db.models import PushSubscription, Question, QuestionSource, QuestionStatus, User
from memory_bank.images.storage import DATABASE
from memory_bank.images.store import DatabaseImageStore
from memory_bank.jobs import daily_steps
from memory_bank.push.daily import REMINDER, send_reminders
from memory_bank.push.sender import Delivery
from memory_bank.push.subscriptions import Reminders, Subscription
from memory_bank.questions.tones import Tone
from memory_bank.today import TodayService
from tests.fakes import photos_for, todays_assignment

NOW = datetime(2026, 12, 6, 7, 0, tzinfo=UTC)
CIPHER = EnvelopeCipher({1: bytes(range(32))}, current_key_id=1)
P256DH = "BA" + "A" * 85
AUTH = "AAECAwQFBgcICQoLDA0ODw"


class FakeSender:
    def __init__(self, *script: Delivery) -> None:
        self.script = list(script)
        self.sent: list[tuple[str, dict[str, str], str]] = []

    def send(self, endpoint: str, keys: Mapping[str, str], payload: str) -> Delivery:
        self.sent.append((endpoint, dict(keys), payload))
        return self.script.pop(0) if self.script else Delivery.SENT


@pytest.fixture(autouse=True)
def question(db: Session) -> None:
    db.add(
        Question(
            text="Run or conserve your aura?",
            tone=Tone.FUNNY,
            source=QuestionSource.SEED,
            status=QuestionStatus.ACTIVE,
            created_at=NOW - timedelta(days=1),
        )
    )


def _subscribed(db: Session, name: str, devices: int = 1) -> User:
    user = User(
        id=uuid.uuid4(), provider="dev", provider_user_id=name, display_name=name, created_at=NOW
    )
    db.add(user)
    db.flush()
    for device in range(devices):
        endpoint = f"https://fcm.googleapis.com/fcm/send/{name}-{device}"
        body = {"endpoint": endpoint, "keys": {"p256dh": P256DH, "auth": AUTH}}
        Reminders(db, user, CIPHER).subscribe(Subscription.model_validate(body), NOW)
    db.flush()
    return user


def _run(db: Session, sender: FakeSender, pauses: list[float] | None = None) -> str:
    return send_reminders(sender, CIPHER, (pauses if pauses is not None else []).append)(db, NOW)


def _subscriptions(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(PushSubscription)) or 0


def test_a_waiting_question_gets_one_nudge_per_device(db: Session) -> None:
    _subscribed(db, "ada", devices=2)
    sender = FakeSender()
    assert _run(db, sender) == "sent=2 gone=0 failed=0 quiet=0 held=0"
    assert [s[0].rsplit("/", 1)[1] for s in sender.sent] == ["ada-0", "ada-1"]
    assert sender.sent[0][1] == {"p256dh": P256DH, "auth": AUTH}
    assert json.loads(sender.sent[0][2]) == json.loads(REMINDER)


def test_answered_or_skipped_days_stay_quiet(db: Session) -> None:
    ada, bob = _subscribed(db, "ada"), _subscribed(db, "bob")
    _subscribed(db, "cy")
    service = AnswerService(db, ada, NOW, CIPHER, photos_for(db, CIPHER))
    service.save("Run.", uuid.uuid4(), todays_assignment(db, ada, NOW))
    TodayService(db, bob, NOW).skip()
    sender = FakeSender()
    assert _run(db, sender) == "sent=1 gone=0 failed=0 quiet=2 held=0"
    assert sender.sent[0][0].endswith("/cy-0")


def test_a_gone_subscription_is_forgotten(db: Session) -> None:
    ada = _subscribed(db, "ada")
    assert _run(db, FakeSender(Delivery.GONE)) == "sent=0 gone=1 failed=0 quiet=0 held=0"
    assert _subscriptions(db) == 0
    assert ada.push_enabled is False


def test_keys_that_no_longer_open_count_as_gone(db: Session) -> None:
    _subscribed(db, "ada")
    db.execute(update(PushSubscription).values(keys_ciphertext=b"\x01garbage"))
    sender = FakeSender()
    assert _run(db, sender) == "sent=0 gone=1 failed=0 quiet=0 held=0"
    assert sender.sent == []


def test_a_failure_is_tried_once_more_after_a_pause(db: Session) -> None:
    _subscribed(db, "ada")
    pauses: list[float] = []
    sender = FakeSender(Delivery.FAILED, Delivery.SENT)
    assert _run(db, sender, pauses) == "sent=1 gone=0 failed=0 quiet=0 held=0"
    assert len(sender.sent) == 2
    assert pauses == [2.0]


def test_three_failures_in_a_row_hold_the_rest_until_tomorrow(
    db: Session, caplog: pytest.LogCaptureFixture
) -> None:
    for name in ("ada", "bob", "cy", "dee", "eve"):
        _subscribed(db, name)
    sender = FakeSender(*[Delivery.FAILED] * 6)
    assert _run(db, sender) == "sent=0 gone=0 failed=3 quiet=0 held=2"
    assert len(sender.sent) == 6
    assert _subscriptions(db) == 5
    assert "some reminders did not go out" in caplog.text
    assert "fcm.googleapis.com" not in caplog.text


def test_a_success_resets_the_failure_count(db: Session) -> None:
    for name in ("ada", "bob", "cy", "dee", "eve"):
        _subscribed(db, name)
    script = [Delivery.FAILED] * 4 + [Delivery.SENT] + [Delivery.FAILED] * 4
    assert _run(db, FakeSender(*script)) == "sent=1 gone=0 failed=4 quiet=0 held=0"


def test_reminders_join_the_daily_job_only_with_a_sender() -> None:
    assert "send_reminders" not in daily_steps(DatabaseImageStore, DATABASE, CIPHER, None, None)
    steps = daily_steps(DatabaseImageStore, DATABASE, CIPHER, FakeSender(), None)
    assert next(iter(steps)) == "send_reminders"
