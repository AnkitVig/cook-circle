"""Server-side product analytics (gap 1, D-040).

Each outbox topic maps to one catalog event with a consent purpose and an allow-list of
properties. Anything not allow-listed is dropped, so nutrient values, ingredient names, diary
entries, receipt text and free text can never leave (T19). Identity is HMAC(user_id, salt).
"""

import hashlib
import hmac
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx
import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.settings import get_settings

log = structlog.get_logger()


@dataclass(frozen=True)
class EventSpec:
    name: str
    purpose: str  # essential_ops | product_analytics | personalization
    allowed: frozenset[str]


CATALOG: dict[str, EventSpec] = {
    "recommendation.session_created": EventSpec(
        "recommendation_session_created",
        "product_analytics",
        frozenset({"session_id", "mode", "candidate_count", "ranking_mode", "latency_ms"}),
    ),
    "recommendation.feedback": EventSpec(
        "recommendation_feedback", "personalization", frozenset({"impression_id", "action", "reason_code"})
    ),
    "cook.confirmed": EventSpec(
        "cook_confirmed",
        "personalization",
        frozenset({"cook_event_id", "recipe_version_id", "servings_made", "had_conflict"}),
    ),
    "pantry.changed": EventSpec("pantry_items_added", "product_analytics", frozenset({"count", "method"})),
    "intake.logged": EventSpec("intake_logged", "product_analytics", frozenset({"entry_kind"})),
    "ai.call_completed": EventSpec(
        "ai_call_completed",
        "essential_ops",
        # Operational telemetry only: never receipt text, items, prices or nutrition (D-127, D-098).
        frozenset(
            {
                "task",
                "provider",
                "model",
                "model_version",
                "latency_ms",
                "fallback",
                "fallback_used",
                "fallback_reason",
                "line_count",
                "input_tokens",
                "output_tokens",
                "cost_usd",
                "cost_micros",
            }
        ),
    ),
}


def analytics_id(user_id: str) -> str:
    salt = get_settings().analytics_salt.get_secret_value().encode()
    return hmac.new(salt, user_id.encode(), hashlib.sha256).hexdigest()


async def _consented(session: AsyncSession, user_id: str, purpose: str) -> bool:
    if purpose == "essential_ops":
        return True
    granted = (
        await session.execute(
            text(
                "select granted from app.consent_events where user_id = :u and purpose = :p"
                " order by recorded_at desc limit 1"
            ),
            {"u": user_id, "p": purpose},
        )
    ).scalar_one_or_none()
    return bool(granted)


def filter_properties(spec: EventSpec, payload: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in payload.items() if k in spec.allowed and v is not None}


async def capture(session: AsyncSession, topic: str, payload: dict[str, Any]) -> bool:
    spec = CATALOG.get(topic)
    user_id = payload.get("user_id") or payload.get("actor_id")
    if spec is None or not user_id:
        return False
    if not await _consented(session, str(user_id), spec.purpose):
        return False  # T18: no consent, no event
    settings = get_settings()
    if settings.posthog_api_key is None:
        return False
    body = {
        "api_key": settings.posthog_api_key.get_secret_value(),
        "event": spec.name,
        "distinct_id": analytics_id(str(user_id)),
        "properties": {**filter_properties(spec, payload), "$process_person_profile": False},
    }
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            (await client.post(f"{settings.posthog_host}/i/v0/e/", json=body)).raise_for_status()
    except httpx.HTTPError as exc:
        log.warning("analytics.failed", event=spec.name, error=type(exc).__name__)
        return False
    return True


def _handler(topic: str) -> Callable[[AsyncSession, dict[str, Any]], Awaitable[None]]:
    async def handle(session: AsyncSession, payload: dict[str, Any]) -> None:
        await capture(session, topic, payload)

    return handle


TOPIC_HANDLERS = {topic: [_handler(topic)] for topic in CATALOG}
