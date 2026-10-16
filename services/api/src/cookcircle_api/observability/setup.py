"""Structured logging and optional Sentry (D-034, constitution II/XI).

Logs are JSON with a request id. They never contain request bodies, tokens, emails or
nutrition values: only method, route template, status, latency and the request id.
Sentry starts only when SENTRY_DSN is configured, with PII and request bodies off.
"""

import logging
import time
import uuid
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

import structlog
from fastapi import Request, Response

from cookcircle_api.settings import Settings

SENSITIVE_KEYS = {"authorization", "email", "token", "password", "kcal", "protein_g", "carb_g", "fat_g", "to"}


def _redact(_: Any, __: str, event: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    for key in list(event):
        if key.lower() in SENSITIVE_KEYS:
            event[key] = "[redacted]"
    return event


def configure_logging(settings: Settings) -> None:
    logging.basicConfig(level=settings.log_level, format="%(message)s")
    renderer: Any = (
        structlog.dev.ConsoleRenderer()
        if settings.environment in ("local", "test")
        else structlog.processors.JSONRenderer()
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _redact,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(settings.log_level)),
        cache_logger_on_first_use=True,
    )


def configure_sentry(settings: Settings) -> bool:
    if settings.sentry_dsn is None:
        return False
    import sentry_sdk

    def scrub(event: Any, _hint: Any) -> Any:
        request = event.get("request") or {}
        request.pop("data", None)
        request.pop("cookies", None)
        headers = request.get("headers") or {}
        for name in list(headers):
            if name.lower() in ("authorization", "cookie", "idempotency-key"):
                headers[name] = "[redacted]"
        event.pop("user", None)
        return event

    sentry_sdk.init(
        dsn=settings.sentry_dsn.get_secret_value(),
        environment=settings.environment,
        send_default_pii=False,
        traces_sample_rate=0.1 if settings.environment == "production" else 0.0,
        before_send=scrub,
    )
    return True


async def request_context(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Attach a request id, log one redacted line per request, return the id to the client."""
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    if len(request_id) > 64 or not request_id.replace("-", "").isalnum():
        request_id = uuid.uuid4().hex
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=request_id)
    start = time.perf_counter()
    response = await call_next(request)
    route = request.scope.get("route")
    structlog.get_logger().info(
        "request",
        method=request.method,
        route=getattr(route, "path", "unmatched"),  # template, never the raw path with ids
        status=response.status_code,
        ms=round((time.perf_counter() - start) * 1000, 1),
    )
    response.headers["X-Request-ID"] = request_id
    return response
