import re
import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from memory_bank.db.models import Answer, Question, QuestionSource, QuestionStatus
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
    return signed_in(create_app(settings))


def _key(page: str) -> str:
    match = re.search(r'name="client_key" value="([0-9a-f-]{36})"', page)
    assert match is not None
    return match.group(1)


def test_answer_then_today_says_how_long_it_is_kept(client: TestClient, db: Session) -> None:
    page = client.get("/answer").text
    assert "What was your cat called?" in page
    response = client.post("/answer", data={"text": "Biscuit", "client_key": _key(page)})
    assert response.status_code == 303
    assert "Kept until" in client.get("/today").text
    assert client.get("/answer").headers["location"] == "/today"


def test_pressing_save_twice_keeps_one_answer(client: TestClient, db: Session) -> None:
    form = {"text": "Biscuit", "client_key": _key(client.get("/answer").text)}
    assert client.post("/answer", data=form).status_code == 303
    assert client.post("/answer", data=form).status_code == 303
    assert db.scalar(select(func.count()).select_from(Answer)) == 1


def test_an_empty_answer_comes_back_with_a_message(client: TestClient) -> None:
    response = client.post("/answer", data={"text": "   ", "client_key": str(uuid.uuid4())})
    assert response.status_code == 400
    assert "Write something first" in response.text
    assert 'role="alert"' in response.text


def test_a_bad_client_key_is_a_validation_error(client: TestClient) -> None:
    response = client.post("/answer", data={"text": "hi", "client_key": "nope"})
    assert response.status_code == 422


def test_a_skipped_day_has_no_answer_page(client: TestClient) -> None:
    client.post("/today/skip")
    assert client.get("/answer").headers["location"] == "/today"


def test_the_database_never_sees_the_words(client: TestClient, engine: Engine) -> None:
    page = client.get("/answer").text
    client.post("/answer", data={"text": "Biscuit the brave", "client_key": _key(page)})
    with engine.connect() as connection:
        rows = connection.exec_driver_sql("SELECT text_ciphertext FROM answers").all()
    assert len(rows) == 1
    assert b"Biscuit" not in bytes(rows[0][0])
