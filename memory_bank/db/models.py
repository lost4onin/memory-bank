"""Tables. Every row of user data carries user_id and cascades on account deletion."""

import uuid
from datetime import UTC, date, datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from memory_bank.questions.tones import Tone, ToneSetting


class UtcDateTime(TypeDecorator[datetime]):
    """Timezone-aware UTC on the way in and out. SQLite drops the offset on storage,
    so values read back are tagged as UTC again; naive values are refused on write."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("naive datetime")
        return None if value is None else value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class Base(DeclarativeBase):
    pass


class QuestionSource(StrEnum):
    SEED = "seed"
    LLM = "llm"


class QuestionStatus(StrEnum):
    ACTIVE = "active"
    PENDING = "pending"
    RETIRED = "retired"


class AnswerKind(StrEnum):
    TEXT = "text"
    IMAGE = "image"
    BOTH = "both"


def _enum[E: StrEnum](enum: type[E]) -> Enum:
    return Enum(
        enum,
        native_enum=False,
        create_constraint=True,
        length=12,
        values_callable=lambda members: [m.value for m in members],
        name=f"{enum.__name__.lower()}_enum",
    )


def _ts() -> Mapped[datetime]:
    return mapped_column(UtcDateTime)


def _owner() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("email_key", name="uq_users_email_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    # HMAC of the verified email (auth.email_index); never the address itself.
    email_key: Mapped[str | None] = mapped_column(String(64))
    display_name: Mapped[str] = mapped_column(String(80))
    time_zone: Mapped[str] = mapped_column(String(64), default="UTC")
    created_at: Mapped[datetime] = _ts()
    tone_setting: Mapped[ToneSetting] = mapped_column(_enum(ToneSetting), default=ToneSetting.MIXED)
    push_enabled: Mapped[bool] = mapped_column(Boolean, default=False)


class LinkedIdentity(Base):
    """A way into an account: a provider and the id it gives the person."""

    __tablename__ = "identities"

    provider: Mapped[str] = mapped_column(String(16), primary_key=True)
    subject: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = _owner()
    created_at: Mapped[datetime] = _ts()


class PasswordLogin(Base):
    """An email and password, keyed by the email's HMAC. It opens nothing until the emailed link
    is followed; then `user_id` names the account it joined. One link is out at a time."""

    __tablename__ = "password_logins"

    email_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    password_hash: Mapped[str] = mapped_column(String(128))
    display_name: Mapped[str] = mapped_column(String(80))
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # SHA-256 of the emailed token; the token itself is only ever in the email.
    link_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    link_expires_at: Mapped[datetime | None] = _ts()
    created_at: Mapped[datetime] = _ts()


class SessionRow(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = _owner()
    expires_at: Mapped[datetime] = _ts()
    created_at: Mapped[datetime] = _ts()


class Question(Base):
    __tablename__ = "questions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    text: Mapped[str] = mapped_column(String(300), unique=True)
    tone: Mapped[Tone] = mapped_column(_enum(Tone))
    source: Mapped[QuestionSource] = mapped_column(_enum(QuestionSource))
    status: Mapped[QuestionStatus] = mapped_column(_enum(QuestionStatus), index=True)
    created_at: Mapped[datetime] = _ts()


class Assignment(Base):
    __tablename__ = "assignments"
    __table_args__ = (UniqueConstraint("user_id", "assigned_on"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = _owner()
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"))
    assigned_on: Mapped[date] = mapped_column(Date)
    skipped_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class Answer(Base):
    __tablename__ = "answers"
    __table_args__ = (
        Index("ix_answers_user_created", "user_id", "created_at"),
        UniqueConstraint("user_id", "client_key", name="uq_answers_user_client_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[uuid.UUID] = _owner()
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"))
    assignment_id: Mapped[int] = mapped_column(
        ForeignKey("assignments.id", ondelete="CASCADE"), unique=True
    )
    kind: Mapped[AnswerKind] = mapped_column(_enum(AnswerKind))
    text_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    image_ref: Mapped[str | None] = mapped_column(String(200))
    # Idempotency key from the page or the offline queue: a retried save finds its answer.
    client_key: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = _ts()
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime, index=True)


class StoredImage(Base):
    """A photo, already re-encoded and encrypted, for the database-backed image store."""

    __tablename__ = "images"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[uuid.UUID] = _owner()
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = _ts()


class TrashedImage(Base):
    """A photo whose answer or owner is gone but whose bytes may still sit in the image store.
    No foreign key: the owner is usually deleted in the same transaction that queues it."""

    __tablename__ = "image_trash"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    ref: Mapped[str] = mapped_column(String(200))
    queued_at: Mapped[datetime] = _ts()


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = _owner()
    endpoint: Mapped[str] = mapped_column(String(1000))
    keys_ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = _ts()


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (UniqueConstraint("user_id", "question_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = _owner()
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"))
    created_at: Mapped[datetime] = _ts()


class StorageUsage(Base):
    """One row per user (scope = user id) plus one row with scope 'global'."""

    __tablename__ = "storage_usage"

    scope: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    image_bytes: Mapped[int] = mapped_column(Integer, default=0)
    image_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = _ts()


class RateLimit(Base):
    __tablename__ = "rate_limits"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(UtcDateTime, primary_key=True)
    count: Mapped[int] = mapped_column(Integer)


class JobRun(Base):
    __tablename__ = "job_runs"

    job: Mapped[str] = mapped_column(String(32), primary_key=True)
    run_date: Mapped[date] = mapped_column(Date, primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    detail: Mapped[str] = mapped_column(String(500), default="")
