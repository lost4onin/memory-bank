import io
import json
import re
import zipfile
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from memory_bank.db.models import (
    Answer,
    Assignment,
    Base,
    Question,
    QuestionSource,
    QuestionStatus,
    Report,
    SessionRow,
    User,
)
from memory_bank.main import create_app
from memory_bank.questions.tones import Tone
from memory_bank.settings import Settings
from tests.web import signed_in


@pytest.fixture
def client(settings: Settings, engine: Engine, db: Session) -> TestClient:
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
    client = signed_in(create_app(settings))
    page = client.get("/answer").text
    match = re.search(r'name="client_key" value="([0-9a-f-]{36})"', page)
    assert match is not None
    client.post("/answer", data={"text": "Biscuit ✨", "client_key": match.group(1)})
    client.post("/today/report")
    return client


def _count(db: Session, model: type[Base]) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def test_export_is_a_private_zip_of_readable_json(client: TestClient) -> None:
    response = client.get("/settings/export")
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-disposition"].startswith("attachment;")
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        answers = json.loads(archive.read("answers.json"))
        account = json.loads(archive.read("account.json"))
    assert answers[0]["answer"] == "Biscuit ✨"
    assert answers[0]["question"] == "What was your cat called?"
    assert account["display_name"] == "ada"


def test_a_wrong_confirmation_deletes_nothing(client: TestClient, db: Session) -> None:
    response = client.post("/settings/delete", data={"confirm": "nope"})
    assert response.headers["location"] == "/settings?confirm=wrong"
    assert _count(db, User) == 1
    assert "nothing was deleted" in client.get("/settings?confirm=wrong").text


def test_deleting_the_account_removes_everything_and_only_that(
    client: TestClient, settings: Settings, db: Session
) -> None:
    bob = signed_in(create_app(settings), "bob")
    response = client.post("/settings/delete", data={"confirm": " Delete "})
    assert response.headers["location"] == "/"
    assert any(c.startswith('session=""') for c in response.headers.get_list("set-cookie"))
    assert _count(db, User) == 1
    for model in (Answer, Assignment, Report):
        assert _count(db, model) == 0
    assert _count(db, SessionRow) == 1
    assert bob.get("/settings").status_code == 200
    assert client.get("/settings").status_code == 401
