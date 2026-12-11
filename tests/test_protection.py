"""Every route needs a session unless it is on this explicit allowlist, so a new route
cannot ship unprotected by accident."""

import re

from sqlalchemy import Engine

from memory_bank.main import create_app
from memory_bank.settings import Settings
from tests.web import app_routes, browser

PUBLIC = {
    ("GET", "/healthz"),
    ("GET", "/readyz"),
    ("GET", "/"),
    ("GET", "/privacy"),
    ("POST", "/dev/login"),
    ("GET", "/auth/{provider}"),
    ("GET", "/auth/{provider}/callback"),
    ("GET", "/auth/email/new"),
    ("POST", "/auth/email/new"),
    ("GET", "/auth/email/link"),
    ("POST", "/auth/email/link"),
    ("POST", "/auth/email/signin"),
    ("GET", "/auth/email/reset"),
    ("POST", "/auth/email/reset"),
    ("GET", "/auth/email/reset/link"),
    ("POST", "/auth/email/reset/link"),
    ("GET", "/dev/mascots"),
    ("GET", "/sw.js"),
}


def test_every_route_but_the_allowlist_refuses_strangers(
    settings: Settings, engine: Engine
) -> None:
    app = create_app(settings)
    client = browser(app)
    protected = app_routes(app) - PUBLIC
    assert protected
    for method, path in protected:
        response = client.request(method, re.sub(r"\{[^}]+\}", "1", path))
        assert response.status_code == 401, (method, path)


def test_the_allowlist_has_no_stale_entries(settings: Settings) -> None:
    assert app_routes(create_app(settings)) >= PUBLIC
