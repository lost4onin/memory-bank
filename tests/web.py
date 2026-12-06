"""Helpers for API tests: a client that carries the CSRF token like a real page would."""

import re

from fastapi import FastAPI
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient


def browser(app: FastAPI) -> TestClient:
    client = TestClient(app, follow_redirects=False)
    client.get("/healthz")
    client.headers["x-csrf-token"] = client.cookies["csrf"]
    return client


def signed_in(app: FastAPI, name: str = "ada") -> TestClient:
    client = browser(app)
    response = client.post("/dev/login", data={"name": name})
    assert response.status_code == 303
    return client


def app_routes(app: FastAPI) -> set[tuple[str, str]]:
    """(method, path) for every API route, including those in included routers."""
    return {
        (method, context.path or "")
        for context in iter_route_contexts(app.routes)
        if isinstance(context.route, APIRoute)
        for method in context.methods or ()
    }


def answer_fields(page: str) -> dict[str, str]:
    """The hidden fields of the answer form, as a browser would send them back."""
    fields = dict(re.findall(r'name="(client_key|assignment_id)" value="([^"]+)"', page))
    assert set(fields) == {"client_key", "assignment_id"}
    return fields
