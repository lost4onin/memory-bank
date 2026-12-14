"""One error shape for every failure: {"error": {"kind", "message", "request_id"}}."""

import logging
from collections.abc import Awaitable, Callable, Mapping
from enum import StrEnum

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse, Response
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException

from memory_bank.logs import request_id_var

log = logging.getLogger(__name__)


class ErrorKind(StrEnum):
    VALIDATION = "validation"
    UNAUTHORIZED = "unauthorized"
    FORBIDDEN = "forbidden"
    NOT_FOUND = "not_found"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    CONFLICT = "conflict"
    RATE_LIMITED = "rate_limited"
    UNAVAILABLE = "unavailable"
    INTERNAL = "internal"


_STATUS_KIND = {
    400: ErrorKind.VALIDATION,
    401: ErrorKind.UNAUTHORIZED,
    403: ErrorKind.FORBIDDEN,
    404: ErrorKind.NOT_FOUND,
    405: ErrorKind.METHOD_NOT_ALLOWED,
    409: ErrorKind.CONFLICT,
    422: ErrorKind.VALIDATION,
    429: ErrorKind.RATE_LIMITED,
    503: ErrorKind.UNAVAILABLE,
}
_MESSAGES = {
    ErrorKind.VALIDATION: "That request does not look right.",
    ErrorKind.UNAUTHORIZED: "Please sign in.",
    ErrorKind.FORBIDDEN: "Not allowed.",
    ErrorKind.NOT_FOUND: "Nothing here.",
    ErrorKind.METHOD_NOT_ALLOWED: "Not allowed.",
    ErrorKind.CONFLICT: "That clashes with something already done.",
    ErrorKind.RATE_LIMITED: "Too many tries. Wait a little.",
    ErrorKind.UNAVAILABLE: "Taking a short nap. Try again soon.",
    ErrorKind.INTERNAL: "Something broke on our side.",
}


def error_response(
    status: int,
    kind: ErrorKind,
    headers: Mapping[str, str] | None = None,
    message: str | None = None,
) -> JSONResponse:
    """`message` replaces the kind's stock wording when the caller can say more."""
    body = {
        "error": {
            "kind": kind.value,
            "message": message or _MESSAGES[kind],
            "request_id": request_id_var.get(),
        }
    }
    return JSONResponse(body, status_code=status, headers=headers)


async def _http_error(request: Request, exc: Exception) -> Response:
    if not isinstance(exc, HTTPException):
        return await _unhandled(request, exc)
    if exc.status_code == 401 and "text/html" in request.headers.get("accept", ""):
        return RedirectResponse("/", status_code=303)
    kind = _STATUS_KIND.get(exc.status_code, ErrorKind.INTERNAL)
    return error_response(exc.status_code, kind, exc.headers)


async def _validation_error(_: Request, __: Exception) -> JSONResponse:
    return error_response(422, ErrorKind.VALIDATION)


async def _database_down(_: Request, exc: Exception) -> JSONResponse:
    """No connection, a dropped one, or a statement past its time limit: worth another try."""
    log.error("database unavailable", exc_info=exc)
    return error_response(503, ErrorKind.UNAVAILABLE)


async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
    log.error("unhandled error", exc_info=exc)
    return error_response(500, ErrorKind.INTERNAL)


async def crash_guard(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Innermost middleware: turns a crash into the error shape while the outer
    middlewares (request id, security headers) still get to decorate the response."""
    try:
        return await call_next(request)
    except Exception as exc:
        return await _unhandled(request, exc)


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(OperationalError, _database_down)
    app.middleware("http")(crash_guard)
