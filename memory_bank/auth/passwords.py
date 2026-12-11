"""Email and password accounts. A sign-up is parked in `password_logins` under the email's HMAC
and opens nothing until the emailed link comes back; only then does it join (or open) the account
holding that verified email. A sign-up for an address still waiting simply replaces the wait, so
nobody can squat on someone else's address."""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from argon2 import PasswordHasher
from sqlalchemy import select
from sqlalchemy.orm import Session

from memory_bank.auth.email_index import EmailIndex
from memory_bank.auth.oauth import Identity
from memory_bank.auth.users import account_for_key
from memory_bank.db.models import PasswordLogin

PROVIDER = "password"
LINK_LIFETIME = timedelta(hours=1)


@dataclass(frozen=True)
class NewLink:
    token: str


@dataclass(frozen=True)
class AlreadyOpen:
    """The address already signs in with a password: say so by mail, never on the page."""


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Passwords:
    def __init__(self, hasher: PasswordHasher, emails: EmailIndex) -> None:
        self._hasher = hasher
        self._emails = emails

    def sign_up(
        self, db: Session, email: str, password: str, name: str, now: datetime
    ) -> NewLink | AlreadyOpen:
        password_hash = self._hasher.hash(password)  # always paid, so timing tells nothing
        key = self._emails.key(email)
        login = db.get(PasswordLogin, key)
        if login is not None and login.user_id is not None:
            return AlreadyOpen()
        if login is None:
            login = PasswordLogin(email_key=key, created_at=now)
            db.add(login)
        token = secrets.token_urlsafe(32)
        login.password_hash = password_hash
        login.display_name = name
        login.link_hash = _digest(token)
        login.link_expires_at = now + LINK_LIFETIME
        return NewLink(token)

    def follow_link(self, db: Session, token: str, now: datetime) -> uuid.UUID | None:
        """The account a live sign-up link opens, joined by its now verified email."""
        login = db.scalar(select(PasswordLogin).where(PasswordLogin.link_hash == _digest(token)))
        if login is None or login.link_expires_at is None or login.link_expires_at <= now:
            return None
        identity = Identity(PROVIDER, login.email_key, login.display_name)
        login.user_id = account_for_key(db, identity, login.email_key, now)
        login.link_hash = None
        login.link_expires_at = None
        return login.user_id
