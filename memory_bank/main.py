"""Composition root: builds the FastAPI app."""

from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from memory_bank.db.engine import make_engine
from memory_bank.errors import install_error_handlers
from memory_bank.logs import configure_logging, request_id_middleware
from memory_bank.security.csrf import install_csrf
from memory_bank.security.headers import security_headers
from memory_bank.settings import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)
    app = FastAPI(
        title="Cherish it",
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/openapi.json",
    )

    # Middleware added last runs first: request id, headers, crash guard, then CSRF.
    install_csrf(
        app, settings.session_secret.get_secret_value().encode(), secure=settings.is_production
    )
    install_error_handlers(app)
    app.middleware("http")(security_headers)
    app.middleware("http")(request_id_middleware)

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    engine = make_engine(settings.database_url)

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
