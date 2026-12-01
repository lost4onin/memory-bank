"""Fixed-window rate limits stored in the `rate_limits` table, so no extra service is needed.

Callers are keyed by a keyed hash of their address (IPv6 grouped by /64): the table never
holds a raw IP address."""

import hashlib
import hmac
import ipaddress
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from fastapi import HTTPException, Request
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session, sessionmaker

from memory_bank.clock import Clock
from memory_bank.db.models import RateLimit


@dataclass(frozen=True)
class Limit:
    name: str
    max_hits: int
    window: timedelta


@dataclass(frozen=True)
class Decision:
    allowed: bool
    retry_after_seconds: int


class RateLimiter(Protocol):
    def hit(self, key: str, limit: Limit) -> Decision: ...


class SqlRateLimiter:
    def __init__(self, sessions: sessionmaker[Session], clock: Clock) -> None:
        self._sessions = sessions
        self._clock = clock

    def hit(self, key: str, limit: Limit) -> Decision:
        now = self._clock.now()
        seconds = int(limit.window.total_seconds())
        window_start = datetime.fromtimestamp(int(now.timestamp()) // seconds * seconds, UTC)
        with self._sessions.begin() as session:
            dialect = postgresql if session.get_bind().dialect.name == "postgresql" else sqlite
            insert = dialect.insert(RateLimit).values(
                key=f"{limit.name}:{key}", window_start=window_start, count=1
            )
            count = session.scalar(
                insert.on_conflict_do_update(
                    index_elements=[RateLimit.key, RateLimit.window_start],
                    set_={"count": RateLimit.count + 1},
                ).returning(RateLimit.count)
            )
        if count is not None and count <= limit.max_hits:
            return Decision(allowed=True, retry_after_seconds=0)
        retry = window_start + limit.window - now
        return Decision(allowed=False, retry_after_seconds=max(1, int(retry.total_seconds())))


def client_address(request: Request) -> str:
    """Vercel sets x-real-ip; elsewhere fall back to the socket peer."""
    raw = request.headers.get("x-real-ip") or (request.client.host if request.client else "")
    try:
        address = ipaddress.ip_address(raw.strip())
    except ValueError:
        return "unknown"
    if address.version == 6:
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return str(address)


class AddressGuard:
    def __init__(self, limiter: RateLimiter, secret: bytes) -> None:
        self._limiter = limiter
        self._key = hmac.new(secret, b"memory-bank/ratelimit", hashlib.sha256).digest()

    def check(self, request: Request, limit: Limit) -> Decision:
        subject = hmac.new(self._key, client_address(request).encode(), hashlib.sha256)
        return self._limiter.hit(subject.hexdigest()[:40], limit)


def limit_by_address(limit: Limit) -> Callable[[Request], None]:
    """A route dependency: 429 with Retry-After once the caller spends the window."""

    def dependency(request: Request) -> None:
        guard: AddressGuard = request.app.state.address_guard
        decision = guard.check(request, limit)
        if not decision.allowed:
            raise HTTPException(429, headers={"Retry-After": str(decision.retry_after_seconds)})

    return dependency
