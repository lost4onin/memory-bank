"""Composition root: builds the FastAPI app."""

from fastapi import FastAPI


def create_app() -> FastAPI:
    app = FastAPI(title="Cherish it")

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
