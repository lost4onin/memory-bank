"""The reply may only say "saved" once the database has really kept it: the page throws its
draft away on that word."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI, Request
from sqlalchemy import Engine, event, select
from sqlalchemy.orm import Session
from starlette.responses import Response

from memory_bank.db.models import Answer, Question, QuestionSource, QuestionStatus, User
from memory_bank.main import create_app
from memory_bank.questions.tones import Tone, ToneSetting
from memory_bank.settings import Settings
from tests.web import answer_fields, signed_in


@pytest.fixture
def app(settings: Settings, db: Session) -> FastAPI:
    db.add(
        Question(
            text="What was your cat called?",
            tone=Tone.FUNNY,
            source=QuestionSource.SEED,
            status=QuestionStatus.ACTIVE,
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )
    db.commit()
    return create_app(settings)


def test_a_change_is_committed_before_the_reply_leaves(app: FastAPI, engine: Engine) -> None:
    """Watched on the tone dial: an answer is saved inside a savepoint, and releasing that
    commits early on SQLite, which would hide the order there."""
    seen_at_reply: list[ToneSetting | None] = []

    @app.middleware("http")
    async def peek(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        if request.url.path == "/settings/tone":
            with engine.connect() as other:
                seen_at_reply.append(other.scalar(select(User.tone_setting)))
        return response

    assert signed_in(app).post("/settings/tone", data={"tone": "gentle"}).status_code == 303
    assert seen_at_reply == [ToneSetting.GENTLE]


def test_a_commit_that_fails_never_says_saved(app: FastAPI) -> None:
    client = signed_in(app)
    fields = answer_fields(client.get("/answer").text)

    @event.listens_for(app.state.db_sessions, "after_flush")
    def notice(session: Session, _: object) -> None:
        session.info["answered"] = any(isinstance(row, Answer) for row in session.new)

    @event.listens_for(app.state.db_sessions, "before_commit")
    def refuse(session: Session) -> None:
        if session.info.get("answered") and session.get_nested_transaction() is None:
            raise RuntimeError("the database went away")

    assert client.post("/api/answers", data={"text": "Biscuit", **fields}).status_code == 500
