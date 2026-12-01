"""Structured JSON logs with a per-request id and a scrubber for secrets."""

import json
import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable
from contextvars import ContextVar

from starlette.requests import Request
from starlette.responses import Response

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

_SECRET_PATTERNS = (
    re.compile(r"(?i)\bbearer\s+[^\s\"',]+"),
    re.compile(
        r"(?i)\b([\w-]*(?:secret|token|password|passwd|api[_-]?key|cookie|authorization)[\w-]*"
        r"|code)(\"?\s*[:=]\s*\"?)[^\s\"',&]+"
    ),
)
_INCOMING_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")


def scrub(text: str) -> str:
    text = _SECRET_PATTERNS[0].sub("Bearer [redacted]", text)
    return _SECRET_PATTERNS[1].sub(r"\1\2[redacted]", text)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "request_id": request_id_var.get(),
            "message": scrub(record.getMessage()),
        }
        entry.update({k: v for k, v in getattr(record, "fields", {}).items()})
        if record.exc_info:
            entry["error"] = scrub(self.formatException(record.exc_info))
        return json.dumps(entry, default=str)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    logging.getLogger("uvicorn.access").disabled = True


_access = logging.getLogger("memory_bank.access")


async def request_id_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    incoming = request.headers.get("x-request-id", "")
    rid = incoming if _INCOMING_ID.match(incoming) else uuid.uuid4().hex
    token = request_id_var.set(rid)
    started = time.perf_counter()
    try:
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        _access.info(
            "request",
            extra={
                "fields": {
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "ms": round((time.perf_counter() - started) * 1000, 1),
                }
            },
        )
        return response
    finally:
        request_id_var.reset(token)
