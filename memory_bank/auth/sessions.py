"""Login sessions: a random token in a signed, httpOnly cookie plus a row in `sessions`.

The row id is the token's SHA-256, so a copy of the table cannot be replayed as cookies.
Signing lets a forged cookie fail before it costs a database query. Logout deletes the
row, so a stolen cookie dies with it."""

import hashlib
import hmac
import secrets
import uuid
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from memory_bank.clock import Clock
from memory_bank.db.models import SessionRow

LIFETIME = timedelta(days=30)


class SessionStore:
    def __init__(self, sessions: sessionmaker[Session], clock: Clock, secret: bytes) -> None:
        self._sessions = sessions
        self._clock = clock
        self._key = hmac.new(secret, b"memory-bank/session", hashlib.sha256).digest()

    def _sign(self, token: str) -> str:
        return hmac.new(self._key, token.encode(), hashlib.sha256).hexdigest()

    def _row_id(self, cookie: str) -> str | None:
        token, _, signature = cookie.partition(".")
        if not token or not hmac.compare_digest(signature, self._sign(token)):
            return None
        return hashlib.sha256(token.encode()).hexdigest()

    def start(self, user_id: uuid.UUID, replacing: str = "") -> str:
        """Open a session and return the cookie value. The old session, if any, is
        deleted in the same transaction: the id always rotates on login."""
        token = secrets.token_urlsafe(32)
        now = self._clock.now()
        with self._sessions.begin() as db:
            old = self._row_id(replacing)
            if old is not None:
                db.execute(delete(SessionRow).where(SessionRow.id == old))
            db.add(
                SessionRow(
                    id=hashlib.sha256(token.encode()).hexdigest(),
                    user_id=user_id,
                    created_at=now,
                    expires_at=now + LIFETIME,
                )
            )
        return f"{token}.{self._sign(token)}"

    def user_for(self, cookie: str) -> uuid.UUID | None:
        row_id = self._row_id(cookie)
        if row_id is None:
            return None
        with self._sessions() as db:
            row = db.scalar(select(SessionRow).where(SessionRow.id == row_id))
        if row is None or row.expires_at <= self._clock.now():
            return None
        return row.user_id

    def end(self, cookie: str) -> None:
        row_id = self._row_id(cookie)
        if row_id is not None:
            with self._sessions.begin() as db:
                db.execute(delete(SessionRow).where(SessionRow.id == row_id))
