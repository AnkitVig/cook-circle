"""Billing endpoints (E17-T01, gap 20, D-080, D-091).

The webhook records events whenever a secret is configured, regardless of `billing.enabled`, so
no purchase is lost while the feature is dark. Client reads are behind `billing.enabled` (D-090).
"""

import hmac
import json
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text

from cookcircle_api.auth.deps import CtxDep, PublicSession
from cookcircle_api.billing.service import is_premium, minimal_payload
from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.ops import enqueue
from cookcircle_api.common.switches import is_enabled
from cookcircle_api.settings import get_settings

router = APIRouter(prefix="/v1/billing", tags=["billing"])

MAX_WEBHOOK_BYTES = 64 * 1024


class _Event(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(min_length=1, max_length=200)
    type: str = Field(min_length=1, max_length=64)


class _Envelope(BaseModel):
    model_config = ConfigDict(extra="allow")
    event: _Event


class WebhookAck(BaseModel):
    status: Literal["recorded", "duplicate"]


class EntitlementOut(BaseModel):
    premium: bool
    status: str | None
    until: datetime | None
    product_id: str | None
    purchased_by_me: bool
    # False after the purchaser left: access lasts until `until`, then the app shows a notice.
    purchaser_in_household: bool


@router.post("/revenuecat/webhook", operation_id="revenueCatWebhook", include_in_schema=False)
async def revenuecat_webhook(
    request: Request,
    session: PublicSession,
    authorization: Annotated[str | None, Header()] = None,
) -> WebhookAck:
    secret = get_settings().revenuecat_webhook_secret
    if secret is None:
        raise ApiError(503, "billing_unconfigured", "Billing is not configured")
    expected = f"Bearer {secret.get_secret_value()}".encode()
    if authorization is None or not hmac.compare_digest(authorization.encode(), expected):
        raise ApiError(401, "unauthorized", "Invalid webhook authorization")

    too_large = ApiError(413, "payload_too_large", "Webhook body is too large")
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > MAX_WEBHOOK_BYTES:
        raise too_large
    chunks: list[bytes] = []
    received = 0
    async for chunk in request.stream():
        received += len(chunk)
        if received > MAX_WEBHOOK_BYTES:
            raise too_large
        chunks.append(chunk)
    raw = b"".join(chunks)
    try:
        envelope = _Envelope.model_validate(json.loads(raw))
    except (ValueError, ValidationError) as exc:
        raise ApiError(422, "invalid_event", "Webhook body is not a RevenueCat event") from exc
    event: dict[str, Any] = envelope.event.model_dump()
    inserted = (
        await session.execute(
            text("select app.record_billing_event(:e, :t, cast(:p as jsonb))"),
            {"e": envelope.event.id, "t": envelope.event.type, "p": json.dumps(minimal_payload(event))},
        )
    ).scalar_one()
    if not inserted:
        return WebhookAck(status="duplicate")
    await enqueue(
        session,
        "billing.apply_event",
        {"event_id": envelope.event.id},
        dedupe_key=f"billing:{envelope.event.id}",
    )
    return WebhookAck(status="recorded")


@router.get("/entitlement", operation_id="getEntitlement")
async def get_entitlement(ctx: CtxDep) -> EntitlementOut:
    """The caller's household entitlement; every active member sees the same answer."""
    if not await is_enabled(ctx.session, "billing.enabled"):
        raise ApiError(404, "feature_disabled", "Subscriptions aren't available yet")
    rows = (
        await ctx.session.execute(
            text(
                "select e.purchaser_user_id, e.product_id, e.status, e.current_period_end,"
                " exists (select 1 from app.household_members m where m.household_id = e.household_id"
                "   and m.user_id = e.purchaser_user_id and m.status = 'active') as purchaser_in_household"
                " from app.subscription_entitlements e where e.household_id = :h"
            ),
            {"h": ctx.household_id},
        )
    ).all()
    if not rows:
        return EntitlementOut(
            premium=False,
            status=None,
            until=None,
            product_id=None,
            purchased_by_me=False,
            purchaser_in_household=False,
        )
    best = max(rows, key=lambda r: (is_premium(r.status, r.current_period_end), r.current_period_end))
    purchaser: uuid.UUID = best.purchaser_user_id
    return EntitlementOut(
        premium=is_premium(best.status, best.current_period_end),
        status=best.status,
        until=best.current_period_end,
        product_id=best.product_id,
        purchased_by_me=purchaser == ctx.user_id,
        purchaser_in_household=bool(best.purchaser_in_household),
    )
