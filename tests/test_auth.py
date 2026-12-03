from pydantic import SecretStr
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from memory_bank.db.models import SessionRow, User
from memory_bank.main import create_app
from memory_bank.settings import Settings
from tests.web import app_routes, browser, signed_in


def _count(db: Session, model: type[User] | type[SessionRow]) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def test_dev_login_sets_a_strict_session_cookie(settings: Settings, engine: Engine) -> None:
    client = browser(create_app(settings))
    response = client.post("/dev/login", data={"name": "ada"})
    assert response.headers["location"] == "/"
    cookie = next(c for c in response.headers.get_list("set-cookie") if c.startswith("session="))
    assert "HttpOnly" in cookie
    assert "samesite=lax" in cookie.lower()
    assert "Max-Age=2592000" in cookie


def test_logging_in_twice_reuses_the_user_and_rotates_the_session(
    settings: Settings, engine: Engine, db: Session
) -> None:
    client = signed_in(create_app(settings))
    first = client.cookies["session"]
    client.post("/dev/login", data={"name": "ada"})
    assert client.cookies["session"] != first
    assert _count(db, User) == 1
    assert _count(db, SessionRow) == 1


def test_dev_login_rejects_odd_names(settings: Settings, engine: Engine) -> None:
    client = browser(create_app(settings))
    assert client.post("/dev/login", data={"name": "<script>"}).status_code == 422


def test_logout_ends_the_session_for_real(settings: Settings, engine: Engine, db: Session) -> None:
    client = signed_in(create_app(settings))
    stolen = client.cookies["session"]
    response = client.post("/auth/logout")
    assert response.status_code == 303
    assert _count(db, SessionRow) == 0
    client.cookies.set("session", stolen)
    assert client.post("/auth/logout").status_code == 401


def test_production_has_no_dev_login(settings: Settings) -> None:
    production = settings.model_copy(
        update={
            "environment": "production",
            "database_url": "postgresql+psycopg://u:p@localhost/db",
            "session_secret": SecretStr("x" * 40),
        }
    )
    routes = app_routes(create_app(production))
    assert ("POST", "/dev/login") not in routes
    assert ("GET", "/dev/mascots") not in routes
    assert ("POST", "/auth/logout") in routes
