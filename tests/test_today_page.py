from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from memory_bank.db.models import LinkedIdentity, Question, QuestionSource, QuestionStatus, User
from memory_bank.main import create_app
from memory_bank.mascots import load_cycle, mascot_for
from memory_bank.pages.today import REPORTS
from memory_bank.questions.tones import Tone
from memory_bank.settings import Settings
from tests.web import browser, signed_in

HTML = {"accept": "text/html"}


@pytest.fixture
def client(settings: Settings, engine: Engine, db: Session) -> TestClient:
    db.add(
        Question(
            text="Is <b>this</b> bold?",
            tone=Tone.HORROR,
            source=QuestionSource.SEED,
            status=QuestionStatus.ACTIVE,
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )
    db.commit()
    return signed_in(create_app(settings))


def test_strangers_are_sent_to_the_landing_page(settings: Settings, engine: Engine) -> None:
    client = browser(create_app(settings))
    response = client.get("/today", headers=HTML)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert client.get("/today").status_code == 401


def test_the_landing_page_offers_dev_sign_in(settings: Settings, engine: Engine) -> None:
    page = browser(create_app(settings)).get("/").text
    assert 'action="/dev/login"' in page
    assert "Cherish it" in page


def test_signed_in_visitors_skip_the_landing_page(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 303
    assert response.headers["location"] == "/today"


def test_today_shows_the_question_as_text(client: TestClient) -> None:
    page = client.get("/today").text
    assert 'Is &lt;b&gt;this&lt;/b&gt; <span class="glitch">bold?</span>' in page
    assert "Unsettling" in page
    assert '<details class="sealed" >' in page


def test_skip_then_the_page_says_so(client: TestClient) -> None:
    response = client.post("/today/skip")
    assert response.headers["location"] == "/today"
    page = client.get("/today").text
    assert "Skipped." in page
    assert 'action="/today/skip"' not in page


def test_report_then_the_page_says_so(client: TestClient) -> None:
    client.post("/today/report")
    page = client.get("/today").text
    assert "Report sent." in page
    assert 'action="/today/report"' not in page


def test_reports_are_rate_limited(client: TestClient) -> None:
    statuses = [client.post("/today/report").status_code for _ in range(REPORTS.max_hits + 1)]
    assert statuses == [303] * REPORTS.max_hits + [429]


def test_an_empty_pool_is_explained(settings: Settings, engine: Engine) -> None:
    page = signed_in(create_app(settings)).get("/today").text
    assert "No question fits your tone setting today." in page


def test_static_css_is_served(client: TestClient) -> None:
    response = client.get("/static/app.css")
    assert response.status_code == 200
    assert "--ink" in response.text


def test_a_new_user_meets_the_diary_on_today(client: TestClient) -> None:
    page = client.get("/today").text
    assert 'src="/static/mascots/01-diary.svg" alt="" aria-hidden="true"' in page
    assert "One a day. Kept for a year." in page


def test_dev_builds_can_force_a_mascot(settings: Settings, engine: Engine) -> None:
    page = browser(create_app(settings)).get("/?mascot=ghost").text
    assert "Write like nobody&#39;s reading." in page
    assert "14-ghost.svg" in page


def test_production_ignores_the_forced_mascot(settings: Settings) -> None:
    production = settings.model_copy(
        update={
            "environment": "production",
            "database_url": "postgresql+psycopg://u:p@localhost/db",
            "session_secret": SecretStr("x" * 40),
        }
    )
    expected = mascot_for(datetime.now(UTC).date(), None, load_cycle())
    page = TestClient(create_app(production)).get("/?mascot=ghost").text
    assert f"{expected.file}" in page
    assert 'action="/dev/login"' not in page


def test_the_menu_lists_the_screens_and_todays_mascot(client: TestClient) -> None:
    assert 'href="/menu"' in client.get("/today").text
    page = client.get("/menu").text
    for target in ('href="/today"', 'href="/archive"', 'href="/settings"', 'action="/auth/logout"'):
        assert target in page
    assert "Dear diary, I have questions." in page


def test_the_dev_gallery_shows_all_fifteen(settings: Settings, engine: Engine) -> None:
    page = browser(create_app(settings)).get("/dev/mascots").text
    assert page.count('class="gallery-day"') == 15
    assert "15-door.svg" in page


def test_the_offline_outbox_is_tagged_with_its_owner(client: TestClient, db: Session) -> None:
    ada = db.scalars(select(User).join(LinkedIdentity).where(LinkedIdentity.subject == "ada")).one()
    today = client.get("/today").text
    assert f'id="outbox" class="stack" data-owner="{ada.id}"' in today
    assert f'data-csrf="{client.cookies["csrf"]}"' in today
    assert "/static/outbox-page.mjs" in today
    assert f'data-owner="{ada.id}"' in client.get("/answer").text


def test_only_unsettling_questions_get_a_glitching_word(
    settings: Settings, engine: Engine, db: Session
) -> None:
    db.add(
        Question(
            text="What are you most grateful for?",
            tone=Tone.SINCERE,
            source=QuestionSource.SEED,
            status=QuestionStatus.ACTIVE,
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )
    db.commit()
    page = signed_in(create_app(settings)).get("/today").text
    assert "What are you most grateful for?</h1>" in page
    assert 'class="glitch"' not in page


def test_today_loads_the_reveal_script(client: TestClient) -> None:
    assert '<script type="module" src="/static/reveal.mjs"></script>' in client.get("/today").text
