import io
import re
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from memory_bank.db.models import Question, QuestionSource, QuestionStatus
from memory_bank.main import create_app
from memory_bank.questions.tones import Tone
from memory_bank.settings import Settings
from tests.fakes import FakeClock
from tests.web import answer_fields, signed_in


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
    client.post("/answer", data={"text": text, **answer_fields(page)})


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


def test_last_years_answer_comes_with_a_way_to_keep_it(
    client: TestClient, settings: Settings
) -> None:
    app = create_app(settings)
    clock = app.state.clock = FakeClock(datetime(2025, 12, 14, 9, 0, tzinfo=UTC))
    later = signed_in(app, "bob")
    _save(later, "Biscuit")
    assert "A year ago today" not in later.get("/archive").text
    clock.advance(timedelta(days=365))
    page = later.get("/archive").text
    assert "A year ago today" in page
    assert "Expires tomorrow" in page
    assert 'href="/settings/export">Export before it goes</a>' in page


def test_search_filters_and_explains_a_miss(client: TestClient) -> None:
    _save(client, "Biscuit")
    assert "Biscuit" in client.get("/archive", params={"q": "bisc"}).text
    page = client.get("/archive", params={"q": "<zebra>"}).text
    assert "Nothing matches “&lt;zebra&gt;”." in page
    assert client.get("/archive", params={"q": "x" * 101}).status_code == 422


def _answer_id(client: TestClient) -> str:
    match = re.search(r'href="/archive/([0-9a-f-]{36})"', client.get("/archive").text)
    assert match is not None
    return match.group(1)


def test_an_entry_opens_in_full(client: TestClient) -> None:
    _save(client, "Biscuit\nthe brave")
    page = client.get(f"/archive/{_answer_id(client)}").text
    assert "Biscuit\nthe brave" in page
    assert "Kept 366 more days, then deleted." in page


def test_someone_elses_entry_is_simply_not_there(
    client: TestClient, settings: Settings, engine: Engine
) -> None:
    _save(client, "Biscuit")
    answer_id = _answer_id(client)
    other = signed_in(create_app(settings), "bob")
    response = other.get(f"/archive/{answer_id}")
    assert response.status_code == 404
    assert "Biscuit" not in response.text
    assert client.get("/archive/not-a-uuid").status_code == 422


def _save_photo(client: TestClient) -> None:
    page = client.get("/answer").text
    out = io.BytesIO()
    Image.new("RGB", (1200, 900), "orange").save(out, "JPEG")
    client.post(
        "/answer",
        data=answer_fields(page),
        files={"photo": ("cat.jpg", out.getvalue(), "image/jpeg")},
    )


def test_a_photo_entry_shows_its_photo_to_its_owner(client: TestClient) -> None:
    _save_photo(client)
    assert "A photo" in client.get("/archive").text
    answer_id = _answer_id(client)
    assert f'src="/archive/{answer_id}/photo"' in client.get(f"/archive/{answer_id}").text
    response = client.get(f"/archive/{answer_id}/photo")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"
    assert response.headers["cache-control"] == "private, max-age=86400"
    assert Image.open(io.BytesIO(response.content)).size == (800, 600)


def test_someone_elses_photo_is_not_there(
    client: TestClient, settings: Settings, engine: Engine
) -> None:
    _save_photo(client)
    answer_id = _answer_id(client)
    response = signed_in(create_app(settings), "bob").get(f"/archive/{answer_id}/photo")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")


def test_a_text_answer_has_no_photo(client: TestClient) -> None:
    _save(client, "Biscuit")
    assert client.get(f"/archive/{_answer_id(client)}/photo").status_code == 404
