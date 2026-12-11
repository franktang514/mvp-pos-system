"""
Request-ID middleware + structured access logging.

- Accepts inbound X-Request-ID or generates uuid4 hex
- Echoes X-Request-ID on every response
- Binds request_id into logging via contextvars
"""

from __future__ import annotations

import logging
import time
import uuid
from contextvars import ContextVar

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

logger = logging.getLogger("ai_coffee.access")


class RequestIdFilter(logging.Filter):
    """Inject request_id into every LogRecord."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get("-")  # type: ignore[attr-defined]
        return True


def configure_logging() -> None:
    """Idempotent logging setup for backend process."""
    root = logging.getLogger()
    if getattr(root, "_ai_coffee_configured", False):
        return

    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s %(levelname)s [%(name)s] rid=%(request_id)s %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
        )
    )
    handler.addFilter(RequestIdFilter())
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.INFO)

    # Ensure child loggers also get request_id even if they add handlers later
    for name in (
        "ai_coffee",
        "ai_coffee.access",
        "ai_coffee.db",
        "ai_coffee.orchestration",
        "ai_coffee.integration.dispatcher",
        "ai_coffee.integration.mock",
        "uvicorn.access",
        "uvicorn.error",
    ):
        lg = logging.getLogger(name)
        lg.addFilter(RequestIdFilter())

    root._ai_coffee_configured = True  # type: ignore[attr-defined]


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        token = request_id_var.set(rid)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            elapsed_ms = (time.perf_counter() - start) * 1000
            logger.exception(
                "unhandled %s %s (%.1fms)",
                request.method,
                request.url.path,
                elapsed_ms,
            )
            request_id_var.reset(token)
            raise
        elapsed_ms = (time.perf_counter() - start) * 1000
        response.headers["X-Request-ID"] = rid
        # skip noisy health spam at DEBUG would be ideal; keep INFO thin
        if request.url.path != "/api/health":
            logger.info(
                "%s %s → %s (%.1fms)",
                request.method,
                request.url.path,
                response.status_code,
                elapsed_ms,
            )
        request_id_var.reset(token)
        return response
