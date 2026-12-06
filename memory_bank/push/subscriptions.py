"""A browser's push subscription: checked at the door, its keys sealed like an answer.

The server will later POST to the endpoint, so only the browsers' own push services are
accepted as hosts; anything else could point the daily job at an internal address."""

import base64
import binascii
import json
from datetime import datetime, time
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from memory_bank.crypto import EnvelopeCipher
from memory_bank.db.models import User
from memory_bank.db.repos import PushSubscriptions

# Hobby cron runs once a day, so every reminder leaves at this one time (see vercel.json).
REMINDER_TIME_UTC = time(7, 0)

PUSH_HOSTS = frozenset(
    {"fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com"}
)
PUSH_HOST_SUFFIXES = (".push.apple.com", ".notify.windows.com")


def _raw_length(value: str, size: int, name: str) -> str:
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (binascii.Error, ValueError):
        raise ValueError(f"{name} must be base64url") from None
    if len(raw) != size:
        raise ValueError(f"{name} must decode to {size} bytes")
    return value


class SubscriptionKeys(BaseModel):
    p256dh: str = Field(max_length=100)
    auth: str = Field(max_length=40)

    @field_validator("p256dh")
    @classmethod
    def _point(cls, value: str) -> str:
        return _raw_length(value, 65, "p256dh")

    @field_validator("auth")
    @classmethod
    def _secret(cls, value: str) -> str:
        return _raw_length(value, 16, "auth")


class Endpoint(BaseModel):
    endpoint: str = Field(max_length=1000)

    @field_validator("endpoint")
    @classmethod
    def _push_service(cls, value: str) -> str:
        url = urlsplit(value)
        host = url.hostname or ""
        if url.scheme != "https" or url.port not in (None, 443) or url.username is not None:
            raise ValueError("endpoint must be a plain https URL")
        if host not in PUSH_HOSTS and not host.endswith(PUSH_HOST_SUFFIXES):
            raise ValueError("endpoint must belong to a browser push service")
        return value


class Subscription(Endpoint):
    model_config = ConfigDict(extra="ignore")  # browsers also send expirationTime

    keys: SubscriptionKeys


class Reminders:
    """One user's subscriptions. `users.push_enabled` says whether any device has one."""

    def __init__(self, db: Session, user: User, cipher: EnvelopeCipher) -> None:
        self._user = user
        self._cipher = cipher
        self._subscriptions = PushSubscriptions(db, user.id)

    def subscribe(self, subscription: Subscription, now: datetime) -> None:
        keys = json.dumps(subscription.keys.model_dump()).encode()
        sealed = self._cipher.encrypt(self._user.id, keys)
        self._subscriptions.replace(subscription.endpoint, sealed, now)
        self._user.push_enabled = True

    def unsubscribe(self, endpoint: str) -> None:
        self._subscriptions.remove(endpoint)
        self._user.push_enabled = self._subscriptions.exist()
