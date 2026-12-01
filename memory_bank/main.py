"""Composition root: builds the FastAPI app."""

from fastapi import FastAPI

from memory_bank.errors import install_error_handlers
from memory_bank.logs import configure_logging, request_id_middleware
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

    app.middleware("http")(request_id_middleware)
    install_error_handlers(app)

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
