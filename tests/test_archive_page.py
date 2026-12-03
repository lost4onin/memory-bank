import re
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from memory_bank.db.models import Question, QuestionSource, QuestionStatus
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


def _save(client: TestClient, text: str) -> None:
    page = client.get("/answer").text
    match = re.search(r'name="client_key" value="([0-9a-f-]{36})"', page)
    assert match is not None
    client.post("/answer", data={"text": text, "client_key": match.group(1)})


def test_an_empty_archive_says_what_to_do(client: TestClient) -> None:
    assert "Nothing kept yet." in client.get("/archive").text


def test_an_answer_shows_up_as_text_with_its_countdown(client: TestClient) -> None:
    _save(client, "<i>Biscuit</i>")
    page = client.get("/archive").text
    assert "&lt;i&gt;Biscuit&lt;/i&gt;" in page
    assert "Kept 366 more days" in page
    assert "What was your cat called?" in page


def test_a_skipped_day_is_marked(client: TestClient) -> None:
    client.post("/today/skip")
    page = client.get("/archive").text
    assert "entry-skipped" in page
    assert "Skipped" in page


def test_other_people_see_their_own_empty_archive(
    client: TestClient, settings: Settings, engine: Engine
) -> None:
    _save(client, "Biscuit")
    other = signed_in(create_app(settings), "bob")
    assert "Biscuit" not in other.get("/archive").text


def test_search_filters_and_explains_a_miss(client: TestClient) -> None:
    _save(client, "Biscuit")
    assert "Biscuit" in client.get("/archive", params={"q": "bisc"}).text
    page = client.get("/archive", params={"q": "<zebra>"}).text
    assert "Nothing matches “&lt;zebra&gt;”." in page
    assert client.get("/archive", params={"q": "x" * 101}).status_code == 422
