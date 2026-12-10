import io
import json
import zipfile
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from PIL import Image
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
from memory_bank.images.storage import DATABASE, Usage, UsageLedger
from memory_bank.main import create_app
from memory_bank.questions.tones import Tone
from memory_bank.settings import Settings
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
    client = signed_in(create_app(settings))
    page = client.get("/answer").text
    client.post("/answer", data={"text": "Biscuit ✨", **answer_fields(page)})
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
    assert account["signed_in_with"] == ["dev"]
    assert answers[0]["photo"] is None


def test_photos_travel_in_the_export_as_plain_webp(
    settings: Settings, engine: Engine, db: Session
) -> None:
    db.add(
        Question(
            text="Show me your window.",
            tone=Tone.SINCERE,
            source=QuestionSource.SEED,
            status=QuestionStatus.ACTIVE,
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )
    db.commit()
    client = signed_in(create_app(settings), "cy")
    page = client.get("/answer").text
    raw = io.BytesIO()
    Image.new("RGB", (640, 480), "navy").save(raw, "JPEG")
    client.post(
        "/answer",
        data=answer_fields(page),
        files={"photo": ("w.jpg", raw.getvalue(), "image/jpeg")},
    )
    with zipfile.ZipFile(io.BytesIO(client.get("/settings/export").content)) as archive:
        answers = json.loads(archive.read("answers.json"))
        name = answers[0]["photo"]
        assert name.startswith("photos/")
        assert name.endswith(".webp")
        photo = Image.open(io.BytesIO(archive.read(name)))
    assert photo.format == "WEBP"
    assert photo.size == (640, 480)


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


def test_a_deleted_account_gives_its_photo_space_back(
    settings: Settings, engine: Engine, db: Session
) -> None:
    db.add(
        Question(
            text="Show me your shoes.",
            tone=Tone.FUNNY,
            source=QuestionSource.SEED,
            status=QuestionStatus.ACTIVE,
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )
    db.commit()
    client = signed_in(create_app(settings), "di")
    raw = io.BytesIO()
    Image.new("RGB", (640, 480), "olive").save(raw, "JPEG")
    fields = answer_fields(client.get("/answer").text)
    client.post("/answer", data=fields, files={"photo": ("o.jpg", raw.getvalue(), "image/jpeg")})
    assert UsageLedger(db, DATABASE).overall().count == 1
    client.post("/settings/delete", data={"confirm": "delete"})
    db.expire_all()
    assert UsageLedger(db, DATABASE).overall() == Usage(0, 0)
