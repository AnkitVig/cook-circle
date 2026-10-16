"""RevenueCat event mapping onto household entitlements (gap 20, D-136, D-137).

Applied by the worker role only. Rules:
- One entitlement row per (purchaser, store). It covers the household it is attached to.
- INITIAL_PURCHASE and RENEWAL attach the row to the purchaser's *current* active household.
  Every other event leaves the household alone, so a purchaser who leaves keeps their old
  household covered until the period ends; their new household gains access from the next
  renewal.
- A refund (REFUND, or CANCELLATION with cancel_reason CUSTOMER_SUPPORT, which is how RevenueCat
  reports store refunds) sets `refunded` and removes premium at once (T45).
- A plain CANCELLATION only turns off auto-renew: access continues until `current_period_end`.
- Events older than the row's `last_event_at` are ignored, so out-of-order delivery cannot
  resurrect a refunded or expired subscription.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.common.ops import utcnow
from cookcircle_api.settings import get_settings

# Allow-list of event fields kept in billing_events.payload (no prices, attributes or emails).
STORED_FIELDS = (
    "id",
    "type",
    "app_user_id",
    "product_id",
    "new_product_id",
    "store",
    "environment",
    "period_type",
    "purchased_at_ms",
    "expiration_at_ms",
    "grace_period_expiration_at_ms",
    "event_timestamp_ms",
    "cancel_reason",
    "expiration_reason",
    "transferred_from",
    "transferred_to",
    "entitlement_ids",
)

REFUND_CANCEL_REASONS = frozenset({"CUSTOMER_SUPPORT"})
ATTACHING = frozenset({"INITIAL_PURCHASE", "RENEWAL"})  # follow the purchaser's current household
EXTENDING = frozenset({"UNCANCELLATION", "SUBSCRIPTION_EXTENDED"})  # stay with the same household
PREMIUM_STATUSES = frozenset({"active", "grace"})


def minimal_payload(event: dict[str, Any]) -> dict[str, Any]:
    return {k: event[k] for k in STORED_FIELDS if k in event}


def _ms(value: Any) -> datetime | None:
    if isinstance(value, int | float) and value > 0:
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    return None


def is_premium(status: str, period_end: datetime, now: datetime | None = None) -> bool:
    return status in PREMIUM_STATUSES and period_end > (now or utcnow())


async def _user(session: AsyncSession, raw: Any) -> uuid.UUID | None:
    """`app_user_id` must be one of our user ids (the app logs in to RevenueCat with it)."""
    try:
        user_id = uuid.UUID(str(raw))
    except ValueError:
        return None
    exists = (
        await session.execute(
            text("select 1 from app.profiles where id = :u and status <> 'deleted'"), {"u": user_id}
        )
    ).first()
    return user_id if exists else None


async def _household(session: AsyncSession, user_id: uuid.UUID) -> uuid.UUID | None:
    return (
        await session.execute(
            text("select household_id from app.household_members where user_id = :u and status = 'active'"),
            {"u": user_id},
        )
    ).scalar_one_or_none()


async def _row(session: AsyncSession, user_id: uuid.UUID, store: str) -> Any:
    return (
        await session.execute(
            text(
                "select id, household_id, status, current_period_end, last_event_at"
                " from app.subscription_entitlements where purchaser_user_id = :u and store = :s for update"
            ),
            {"u": user_id, "s": store},
        )
    ).first()


async def _update(session: AsyncSession, row_id: uuid.UUID, at: datetime, **fields: Any) -> None:
    sets = ", ".join(f"{k} = :{k}" for k in fields)
    await session.execute(
        text(
            f"update app.subscription_entitlements set {sets}, last_event_at = :at, updated_at = now()"  # noqa: S608
            " where id = :id"
        ),
        {**fields, "at": at, "id": row_id},
    )


async def _transfer(session: AsyncSession, event: dict[str, Any], at: datetime) -> str:
    """Store purchases moved to another app user: their rows follow the new purchaser."""
    targets = [u for u in [await _user(session, raw) for raw in event.get("transferred_to") or []] if u]
    if not targets:
        return "ignored_unknown_user"
    to_user = targets[0]
    household = await _household(session, to_user)
    if household is None:
        return "ignored_no_household"
    moved = 0
    for raw in event.get("transferred_from") or []:
        try:
            from_user = uuid.UUID(str(raw))
        except ValueError:
            continue
        rows = (
            await session.execute(
                text(
                    "select id, store, last_event_at from app.subscription_entitlements"
                    " where purchaser_user_id = :u order by id for update"
                ),
                {"u": from_user},
            )
        ).all()
        for row in rows:
            if row.last_event_at > at:
                continue  # a newer event already changed this row; a late transfer must not move it
            await session.execute(
                text("delete from app.subscription_entitlements where purchaser_user_id = :u and store = :s"),
                {"u": to_user, "s": row.store},
            )
            await _update(session, row.id, at, purchaser_user_id=to_user, household_id=household)
            moved += 1
    return f"transferred:{moved}"


async def apply_event(session: AsyncSession, event: dict[str, Any]) -> str:
    """Apply one stored event; returns a short outcome recorded on the billing_events row."""
    settings = get_settings()
    if settings.environment == "production" and event.get("environment") != "PRODUCTION":
        return "ignored_sandbox"
    etype = str(event.get("type", ""))
    at = _ms(event.get("event_timestamp_ms")) or utcnow()
    if etype == "TRANSFER":
        return await _transfer(session, event, at)

    user_id = await _user(session, event.get("app_user_id"))
    if user_id is None:
        return "ignored_unknown_user"
    store = str(event.get("store") or "unknown")
    row = await _row(session, user_id, store)
    if row is not None and row.last_event_at > at:
        return "ignored_stale"
    expiration = _ms(event.get("expiration_at_ms"))

    if etype in ATTACHING or (etype in EXTENDING and row is not None):
        if expiration is None:
            return "ignored_no_expiration"
        household = await _household(session, user_id) if etype in ATTACHING else row.household_id
        if household is None:
            return "ignored_no_household"
        await session.execute(
            text(
                "insert into app.subscription_entitlements"
                " (household_id, purchaser_user_id, store, product_id, status, current_period_end, last_event_at)"
                " values (:h, :u, :s, :p, 'active', :end, :at)"
                " on conflict (purchaser_user_id, store) do update set household_id = excluded.household_id,"
                " product_id = excluded.product_id, status = 'active',"
                " current_period_end = excluded.current_period_end, last_event_at = excluded.last_event_at,"
                " updated_at = now()"
            ),
            {
                "h": household,
                "u": user_id,
                "s": store,
                "p": str(event.get("product_id") or "unknown"),
                "end": expiration,
                "at": at,
            },
        )
        return "active"
    if row is None:
        return "ignored_no_entitlement"
    if etype == "REFUND" or (etype == "CANCELLATION" and event.get("cancel_reason") in REFUND_CANCEL_REASONS):
        await _update(session, row.id, at, status="refunded")
        return "refunded"
    if etype == "CANCELLATION":
        await _update(session, row.id, at)  # auto-renew off; access continues until period end
        return "cancelled_until_period_end"
    if etype == "EXPIRATION":
        await _update(session, row.id, at, status="expired")
        return "expired"
    if etype == "BILLING_ISSUE":
        grace_end = _ms(event.get("grace_period_expiration_at_ms"))
        await _update(
            session, row.id, at, status="grace", current_period_end=grace_end or row.current_period_end
        )
        return "grace"
    if etype == "PRODUCT_CHANGE":
        product = event.get("new_product_id") or event.get("product_id")
        if product:
            await _update(session, row.id, at, product_id=str(product))
        return "product_changed"
    return "ignored_type"
