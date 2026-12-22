"""FastAPI application: routers, error handling, CORS and security headers."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import cookcircle_api.models  # noqa: F401  (registers every table for FK resolution)
from cookcircle_api.admin.routes import router as admin_router
from cookcircle_api.attestation.routes import router as attestation_router
from cookcircle_api.auth.deps import PublicSession
from cookcircle_api.billing.routes import router as billing_router
from cookcircle_api.catalog.admin_reads import router as catalog_admin_reads_router
from cookcircle_api.catalog.admin_routes import router as catalog_admin_router
from cookcircle_api.catalog.routes import router as catalog_router
from cookcircle_api.chat.routes import admin_router as chat_admin_router
from cookcircle_api.chat.routes import router as chat_router
from cookcircle_api.common.errors import install_error_handlers
from cookcircle_api.common.switches import load_switches
from cookcircle_api.cooking.routes import router as cooking_router
from cookcircle_api.db import dispose_engines
from cookcircle_api.foods.routes import router as foods_router
from cookcircle_api.identity.routes import router as identity_router
from cookcircle_api.intake.routes import router as intake_router
from cookcircle_api.media.routes import router as media_router
from cookcircle_api.moderation.admin_routes import router as moderation_admin_router
from cookcircle_api.moderation.rights import router as legal_router
from cookcircle_api.moderation.routes import router as moderation_router
from cookcircle_api.notifications.routes import router as notifications_router
from cookcircle_api.observability.setup import configure_logging, configure_sentry, request_context
from cookcircle_api.pantry.routes import router as pantry_router
from cookcircle_api.planning.routes import router as planning_router
from cookcircle_api.privacy.routes import router as privacy_router
from cookcircle_api.receipts.routes import router as receipts_router
from cookcircle_api.recommendations.routes import router as recommendations_router
from cookcircle_api.settings import get_settings
from cookcircle_api.social.circles import router as circles_router
from cookcircle_api.social.feed import router as feed_router
from cookcircle_api.social.gatherings import router as gatherings_router
from cookcircle_api.social.invites import router as invites_router
from cookcircle_api.social.posts import router as posts_router
from cookcircle_api.social.profiles import router as profiles_router
from cookcircle_api.ugc.routes import router as ugc_router

MIN_APP_VERSION = "0.1.0"


class HealthResponse(BaseModel):
    status: str


class ConfigResponse(BaseModel):
    switches: dict[str, bool]
    min_app_version: str


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await dispose_engines()


async def security_headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Cache-Control", "no-store")
    if request.url.scheme == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains")
    return response


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings)
    configure_sentry(settings)
    app = FastAPI(
        title="CookCircle API",
        version="0.1.0",
        lifespan=lifespan,
        # Interactive docs only outside production.
        docs_url=None if settings.environment == "production" else "/docs",
        redoc_url=None,
    )
    install_error_handlers(app)
    app.middleware("http")(security_headers)
    app.middleware("http")(request_context)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )

    @app.get("/v1/health", operation_id="getHealth", tags=["meta"])
    async def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/v1/config", operation_id="getConfig", tags=["meta"])
    async def config(session: PublicSession) -> ConfigResponse:
        """Kill switches for the app, refreshed on foreground (D-041)."""
        return ConfigResponse(switches=await load_switches(session), min_app_version=MIN_APP_VERSION)

    for router in (
        identity_router,
        catalog_router,
        catalog_admin_reads_router,
        catalog_admin_router,
        pantry_router,
        cooking_router,
        intake_router,
        planning_router,
        foods_router,
        receipts_router,
        recommendations_router,
        privacy_router,
        attestation_router,
        media_router,
        billing_router,
        admin_router,
        # Cycle 3 community: every router answers 404 `feature_disabled` until its switch is on.
        profiles_router,
        posts_router,
        feed_router,
        # Spec 020: 404 `feature_disabled` until `social.circles.enabled` / `social.gatherings.enabled`.
        circles_router,
        gatherings_router,
        invites_router,
        notifications_router,
        ugc_router,
        moderation_router,
        moderation_admin_router,
        legal_router,
        # Cycle 4 chat: 404 `feature_disabled` until `chat.enabled` (D-090).
        chat_router,
        chat_admin_router,
    ):
        app.include_router(router)
    return app


app = create_app()
