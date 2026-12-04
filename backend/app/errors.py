"""Global error handling: no stack traces or submitted values in responses or logs."""

from __future__ import annotations

import logging
import traceback

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger("app.errors")


def _route(request: Request) -> str:
    """The route template (/orders/{order_id}) rather than the concrete URL."""
    route = request.scope.get("route")
    return getattr(route, "path", request.url.path)


def _origin(exc: BaseException) -> str:
    """file:line of the innermost frame. Exception messages are not logged: they can
    contain PHI (e.g. a database error echoing parameter values)."""
    frames = traceback.extract_tb(exc.__traceback__)
    if not frames:
        return "unknown"
    last = frames[-1]
    return f"{last.filename.rsplit('/', 1)[-1]}:{last.lineno}"


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error(
        "unhandled error type=%s at=%s method=%s route=%s",
        type(exc).__name__,
        _origin(exc),
        request.method,
        _route(request),
    )
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # FastAPI's default echoes each rejected "input" back, which can be a password or
    # patient data. Keep only where and why.
    errors = [{"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, validation_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, unhandled_exception_handler)
