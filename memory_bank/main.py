"""Composition root: builds the FastAPI app."""

from importlib.resources import files

from argon2 import PasswordHasher
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from memory_bank.auth import dev, email_signin, signin, web
from memory_bank.auth.email_index import EmailIndex
from memory_bank.auth.mail import ResendSender
from memory_bank.auth.oauth import GitHubProvider, GoogleProvider, OAuthProvider
from memory_bank.auth.passwords import Passwords
from memory_bank.auth.sessions import SessionStore
from memory_bank.clock import SystemClock
from memory_bank.crypto import EnvelopeCipher
from memory_bank.db.engine import make_engine, make_session_factory
from memory_bank.errors import install_error_handlers
from memory_bank.images.blob import BlobImageStore
from memory_bank.images.storage import BLOB, DATABASE
from memory_bank.images.store import DatabaseImageStore
from memory_bank.logs import configure_logging, request_id_middleware
from memory_bank.pages import answer, archive, cron, landing, reminders, streak, today
from memory_bank.pages import settings as settings_pages
from memory_bank.push.sender import WebPushSender
from memory_bank.questions.generator import ChatCompletionsGenerator
from memory_bank.security.csrf import install_csrf
from memory_bank.security.headers import security_headers
from memory_bank.security.ratelimit import AddressGuard, SqlRateLimiter
from memory_bank.settings import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    clock = SystemClock()
    signing_key = settings.session_secret.get_secret_value().encode()
    configure_logging(settings.log_level)
    app = FastAPI(
        title="Cherish it",
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/openapi.json",
    )

    # Middleware added last runs first: request id, headers, crash guard, then CSRF.
    install_csrf(app, signing_key, secure=settings.is_production)
    install_error_handlers(app)
    app.middleware("http")(security_headers)
    app.middleware("http")(request_id_middleware)

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    engine = make_engine(settings.database_url)
    sessions = make_session_factory(engine)
    app.state.clock = clock
    app.state.db_sessions = sessions
    limiter = SqlRateLimiter(sessions, clock)
    app.state.rate_limiter = limiter
    app.state.address_guard = AddressGuard(limiter, signing_key)
    app.state.session_store = SessionStore(sessions, clock, signing_key)
    app.state.session_cookie = web.SessionCookie(secure=settings.is_production)
    if settings.blob_read_write_token is not None:
        blob = BlobImageStore(settings.blob_read_write_token.get_secret_value())
        app.state.storage_plan = BLOB
        app.state.image_store = lambda _db: blob
    else:
        app.state.storage_plan = DATABASE
        app.state.image_store = DatabaseImageStore
    app.state.cipher = EnvelopeCipher({1: settings.master_key}, current_key_id=1)
    app.state.email_index = EmailIndex(settings.master_key)
    if settings.resend_api_key and settings.email_from and settings.public_url:
        app.state.email_sender = ResendSender(
            settings.resend_api_key.get_secret_value(), settings.email_from
        )
        app.state.passwords = Passwords(PasswordHasher(), app.state.email_index)
    else:
        app.state.email_sender = app.state.passwords = None
    app.state.public_url = settings.public_url
    app.state.cron_secret = (
        settings.cron_secret.get_secret_value().encode() if settings.cron_secret else None
    )
    app.state.development = not settings.is_production
    app.state.vapid_public_key = settings.vapid_public_key
    app.state.push_sender = (
        WebPushSender(settings.vapid_private_key.get_secret_value(), settings.vapid_subject)
        if settings.vapid_private_key is not None and settings.vapid_subject is not None
        else None
    )
    providers: dict[str, OAuthProvider] = {}
    if settings.github_client_id and settings.github_client_secret:
        providers["github"] = GitHubProvider(
            settings.github_client_id, settings.github_client_secret.get_secret_value()
        )
    if settings.google_client_id and settings.google_client_secret:
        providers["google"] = GoogleProvider(
            settings.google_client_id, settings.google_client_secret.get_secret_value()
        )
    app.state.oauth_providers = providers
    app.state.question_generator = (
        ChatCompletionsGenerator(
            settings.llm_base_url,
            settings.llm_model,
            settings.llm_api_key.get_secret_value(),
            settings.llm_reasoning_effort,
        )
        if settings.llm_base_url and settings.llm_model and settings.llm_api_key
        else None
    )
    app.include_router(web.router)
    app.include_router(email_signin.router)
    app.include_router(signin.router)
    if app.state.development:
        app.include_router(dev.router)
    app.include_router(landing.router)
    app.include_router(today.router)
    app.include_router(streak.router)
    app.include_router(answer.router)
    app.include_router(archive.router)
    app.include_router(settings_pages.router)
    app.include_router(reminders.router)
    app.include_router(cron.router)
    app.mount(
        "/static", StaticFiles(directory=str(files("memory_bank").joinpath("static"))), "static"
    )

    @app.get("/readyz", include_in_schema=False)
    def readyz() -> dict[str, str]:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError as exc:
            raise HTTPException(503) from exc
        return {"status": "ok"}

    return app


app = create_app()
