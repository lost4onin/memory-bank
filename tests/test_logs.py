import json
import logging

import pytest
from fastapi.testclient import TestClient

from memory_bank.logs import JsonFormatter, scrub
from memory_bank.main import create_app
from memory_bank.settings import Settings


@pytest.mark.parametrize(
    "raw",
    [
        "Authorization: Bearer abc.def.ghi",
        "client_secret=s3cr3t-value",
        '{"access_token": "tok_123456"}',
        "SESSION_SECRET=hunter2hunter2",
        "callback?code=oauth-code-xyz&state=1",
        "api_key: sk-live-1234",
    ],
)
def test_scrub_masks_secret_values(raw: str) -> None:
    cleaned = scrub(raw)
    for secret in ("abc.def.ghi", "s3cr3t-value", "tok_123456", "hunter2", "oauth-code", "sk-live"):
        assert secret not in cleaned
    assert "[redacted]" in cleaned


def test_scrub_leaves_harmless_fields_alone() -> None:
    assert scrub("status_code=200 zip_code=1000") == "status_code=200 zip_code=1000"


def test_formatter_masks_a_logged_secret_and_emits_json() -> None:
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "token=fake-secret-42", None, None)
    entry = json.loads(JsonFormatter().format(record))
    assert entry["message"] == "token=[redacted]"
    assert entry["level"] == "info"
    assert "fake-secret-42" not in json.dumps(entry)


def test_request_id_is_echoed_or_generated(settings: Settings) -> None:
    client = TestClient(create_app(settings))
    assert client.get("/healthz", headers={"X-Request-ID": "abcdef12-3456"}).headers[
        "X-Request-ID"
    ] == ("abcdef12-3456")
    generated = client.get("/healthz", headers={"X-Request-ID": "<script>"}).headers["X-Request-ID"]
    assert len(generated) == 32
    assert generated.isalnum()


def test_access_log_has_path_but_not_query(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    TestClient(create_app(settings)).get("/healthz?code=private")
    lines = [json.loads(line) for line in capsys.readouterr().err.splitlines() if line]
    access = [entry for entry in lines if entry["logger"] == "memory_bank.access"]
    assert access[-1]["path"] == "/healthz"
    assert access[-1]["status"] == 200
    assert "private" not in json.dumps(access)
