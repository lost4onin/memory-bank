import re

from sqlalchemy import Engine

from memory_bank.main import create_app
from memory_bank.settings import Settings
from tests.web import browser


def test_every_file_the_stylesheet_names_is_served(settings: Settings, engine: Engine) -> None:
    client = browser(create_app(settings))
    css = client.get("/static/app.css").text
    urls = re.findall(r'url\("([^"]+)"\)', css)
    assert len(urls) == 4
    for url in urls:
        response = client.get(f"/static/{url}")
        assert response.status_code == 200, url
        assert response.content[:4] == b"wOF2", url


def test_the_display_face_is_preloaded(settings: Settings, engine: Engine) -> None:
    page = browser(create_app(settings)).get("/").text
    assert '<link rel="preload" href="/static/fonts/alfa-slab-one-latin-400-normal.woff2"' in page


def test_every_page_can_hide_a_broken_mascot(settings: Settings, engine: Engine) -> None:
    page = browser(create_app(settings)).get("/").text
    assert '<script type="module" src="/static/mascot.mjs"></script>' in page
