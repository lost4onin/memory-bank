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
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from memory_bank.auth.email_index import EmailIndex
from memory_bank.auth.oauth import Identity
from memory_bank.auth.users import account_for_key
from memory_bank.db.models import PasswordLogin, SessionRow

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
        # Checked when the address has no open password, so a miss costs the same time as a hit.
        self._decoy = hasher.hash(secrets.token_urlsafe(16))

    def sign_in(self, db: Session, email: str, password: str) -> uuid.UUID | None:
        """The account this email and password open; a sign-up still waiting opens nothing."""
        login = db.get(PasswordLogin, self._emails.key(email))
        if login is None or login.user_id is None:
            self._matches(self._decoy, password)
            return None
        if not self._matches(login.password_hash, password):
            return None
        if self._hasher.check_needs_rehash(login.password_hash):
            login.password_hash = self._hasher.hash(password)
        return login.user_id

    def _matches(self, stored: str, password: str) -> bool:
        try:
            return self._hasher.verify(stored, password)
        except (VerificationError, InvalidHashError):
            return False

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
        login.password_hash = password_hash
        login.display_name = name
        return _new_link(login, now)

    def follow_link(self, db: Session, token: str, now: datetime) -> uuid.UUID | None:
        """The account a live sign-up link opens, joined by its now verified email."""
        login = _take_link(db, token, now)
        if login is None or login.user_id is not None:
            return None
        identity = Identity(PROVIDER, login.email_key, login.display_name)
        login.user_id = account_for_key(db, identity, login.email_key, now)
        return login.user_id

    def ask_reset(self, db: Session, email: str, now: datetime) -> NewLink | None:
        """A reset link for an open password; nothing for an address without one."""
        login = db.get(PasswordLogin, self._emails.key(email))
        if login is None or login.user_id is None:
            return None
        return _new_link(login, now)

    def reset(self, db: Session, token: str, password: str, now: datetime) -> uuid.UUID | None:
        """Sets the new password and signs the account out everywhere else."""
        login = _take_link(db, token, now)
        if login is None or login.user_id is None:
            return None
        login.password_hash = self._hasher.hash(password)
        db.execute(delete(SessionRow).where(SessionRow.user_id == login.user_id))
        return login.user_id


def _new_link(login: PasswordLogin, now: datetime) -> NewLink:
    token = secrets.token_urlsafe(32)
    login.link_hash = _digest(token)
    login.link_expires_at = now + LINK_LIFETIME
    return NewLink(token)


def _take_link(db: Session, token: str, now: datetime) -> PasswordLogin | None:
    """The login a live link belongs to. A link works once, whatever it was for."""
    login = db.scalar(select(PasswordLogin).where(PasswordLogin.link_hash == _digest(token)))
    if login is None or login.link_expires_at is None or login.link_expires_at <= now:
        return None
    login.link_hash = None
    login.link_expires_at = None
    return login
