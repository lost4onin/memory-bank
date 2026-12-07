from sqlalchemy import Engine

from memory_bank.main import create_app
from memory_bank.settings import Settings
from tests.web import browser


def test_a_stale_session_is_explained_and_its_cookie_cleared(
    settings: Settings, engine: Engine
) -> None:
    client = browser(create_app(settings))
    client.cookies.set("session", "long-gone")
    response = client.get("/")
    assert "Your session ended." in response.text
    assert 'session=""' in response.headers["set-cookie"]
    assert "Max-Age=0" in response.headers["set-cookie"]


def test_a_first_visit_has_no_session_notice(settings: Settings, engine: Engine) -> None:
    page = browser(create_app(settings)).get("/").text
    assert "Your session ended." not in page


def test_the_landing_page_is_plain_about_encryption(settings: Settings, engine: Engine) -> None:
    page = browser(create_app(settings)).get("/").text
    assert "That is not end-to-end: the server still reads them" in page
    assert '<a class="menu-link" href="#sign-in">Sign in</a>' in page
    assert 'class="footer-icon"' in page
