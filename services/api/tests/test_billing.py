"""Household subscriptions (E17-T01, gap 20): webhook auth, dedupe, T45, renewal, leaving."""

import time
import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from pydantic import SecretStr

from cookcircle_api.worker import drain
from tests.conftest import User

SECRET = "whsec-test-secret"
DAY_MS = 24 * 3600 * 1000
_clock = [int(time.time() * 1000)]


@pytest.fixture(autouse=True)
def webhook_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    from cookcircle_api.settings import get_settings

    monkeypatch.setattr(get_settings(), "revenuecat_webhook_secret", SecretStr(SECRET))


async def set_billing(owner_sql, enabled: bool) -> None:
    from cookcircle_api.common.switches import reset_cache

    await owner_sql(
        "insert into app.feature_switches (key, enabled, reason, updated_by) values ('billing.enabled', :e, 'test', :u)"
        " on conflict (key) do update set enabled = excluded.enabled",
        {"e": enabled, "u": str(uuid.uuid4())},
    )
    reset_cache()


def event(kind: str, user: User | None, **extra: Any) -> dict[str, Any]:
    """A RevenueCat-shaped event; timestamps strictly increase across calls."""
    _clock[0] += 1000
    now = _clock[0]
    body: dict[str, Any] = {
        "id": str(uuid.uuid4()),
        "type": kind,
        "app_user_id": str(user.id) if user else None,
        "product_id": "premium_monthly",
        "store": "APP_STORE",
        "environment": "PRODUCTION",
        "period_type": "NORMAL",
        "purchased_at_ms": now,
        "expiration_at_ms": now + 30 * DAY_MS,
        "event_timestamp_ms": now,
    }
    body.update(extra)
    return body


async def send(client: AsyncClient, ev: dict[str, Any], auth: str | None = f"Bearer {SECRET}"):
    headers = {"Authorization": auth} if auth is not None else {}
    return await client.post(
        "/v1/billing/revenuecat/webhook", json={"api_version": "1.0", "event": ev}, headers=headers
    )


async def entitlement(user: User) -> dict[str, Any]:
    response = await user.get("/v1/billing/entitlement")
    assert response.status_code == 200, response.text
    return response.json()


async def household_pair(new_user) -> tuple[User, User]:
    owner: User = await new_user()
    code = (await owner.post("/v1/household/invites", json={"email": "m@example.com"})).json()["code"]
    member: User = await new_user()
    assert (await member.post("/v1/invites/accept", json={"code": code})).status_code == 200
    return owner, member


async def test_webhook_needs_a_configured_secret_and_matching_bearer(
    client: AsyncClient, monkeypatch
) -> None:
    from cookcircle_api.settings import get_settings

    ev = event("TEST", None)
    monkeypatch.setattr(get_settings(), "revenuecat_webhook_secret", None)
    unconfigured = await send(client, ev)
    assert unconfigured.status_code == 503 and unconfigured.json()["code"] == "billing_unconfigured"
    monkeypatch.setattr(get_settings(), "revenuecat_webhook_secret", SecretStr(SECRET))
    for auth in (None, "Bearer wrong", SECRET, f"Bearer {SECRET}x", f"bearer {SECRET} "):
        assert (await send(client, ev, auth)).status_code == 401, auth
    assert (await send(client, ev)).status_code == 200


async def test_replayed_event_is_a_no_op_and_payload_is_minimal(client, new_user, owner_sql) -> None:
    user: User = await new_user()
    ev = event(
        "INITIAL_PURCHASE",
        user,
        price=9.99,
        currency="CAD",
        subscriber_attributes={"$email": {"value": "someone@example.com"}},
    )
    first = await send(client, ev)
    assert first.status_code == 200 and first.json() == {"status": "recorded"}
    replay = await send(client, ev)
    assert replay.status_code == 200 and replay.json() == {"status": "duplicate"}
    rows = await owner_sql("select payload from app.billing_events where event_id = :e", {"e": ev["id"]})
    assert len(rows) == 1
    stored = rows[0][0]
    assert stored["type"] == "INITIAL_PURCHASE"
    assert not {"price", "currency", "subscriber_attributes"} & set(stored)
    jobs = await owner_sql(
        "select count(*) from app.jobs where dedupe_key = :d", {"d": f"billing:{ev['id']}"}
    )
    assert jobs[0][0] == 1
    await drain()
    await send(client, ev)
    await drain()
    count = await owner_sql(
        "select count(*) from app.subscription_entitlements where purchaser_user_id = :u", {"u": str(user.id)}
    )
    assert count[0][0] == 1


async def test_entitlement_read_is_behind_the_billing_switch(client, new_user, owner_sql) -> None:
    await set_billing(owner_sql, False)
    try:
        user: User = await new_user()
        hidden = await user.get("/v1/billing/entitlement")
        assert hidden.status_code == 404 and hidden.json()["code"] == "feature_disabled"
        # The webhook still records while the feature is dark.
        assert (await send(client, event("INITIAL_PURCHASE", user))).json() == {"status": "recorded"}
    finally:
        await set_billing(owner_sql, True)


async def test_every_member_sees_premium_and_t45_refund_removes_it(client, new_user, owner_sql) -> None:
    await set_billing(owner_sql, True)
    owner, member = await household_pair(new_user)
    assert (await entitlement(member))["premium"] is False
    await send(client, event("INITIAL_PURCHASE", owner))
    await drain()
    for user in (owner, member):
        ent = await entitlement(user)
        assert ent["premium"] is True and ent["status"] == "active"
    assert (await entitlement(owner))["purchased_by_me"] is True
    assert (await entitlement(member))["purchased_by_me"] is False

    await send(client, event("CANCELLATION", owner, cancel_reason="CUSTOMER_SUPPORT"))
    await drain()
    for user in (owner, member):
        ent = await entitlement(user)
        assert ent["premium"] is False and ent["status"] == "refunded"


async def test_outside_household_does_not_see_premium(client, new_user, owner_sql) -> None:
    await set_billing(owner_sql, True)
    buyer: User = await new_user()
    stranger: User = await new_user()
    await send(client, event("INITIAL_PURCHASE", buyer))
    await drain()
    assert (await entitlement(buyer))["premium"] is True
    assert (await entitlement(stranger))["premium"] is False


async def test_renewal_extends_and_plain_cancellation_keeps_access(client, new_user, owner_sql) -> None:
    await set_billing(owner_sql, True)
    user: User = await new_user()
    await send(client, event("INITIAL_PURCHASE", user))
    await drain()
    first_until = (await entitlement(user))["until"]
    renewal = event("RENEWAL", user)
    renewal["expiration_at_ms"] = renewal["event_timestamp_ms"] + 60 * DAY_MS
    await send(client, renewal)
    await drain()
    renewed = await entitlement(user)
    assert renewed["premium"] is True and renewed["until"] > first_until
    await send(client, event("CANCELLATION", user, cancel_reason="UNSUBSCRIBE"))
    await drain()
    cancelled = await entitlement(user)
    assert cancelled["premium"] is True and cancelled["until"] == renewed["until"]
    await send(client, event("EXPIRATION", user))
    await drain()
    assert (await entitlement(user))["premium"] is False


async def test_billing_issue_grace_and_stale_events(client, new_user, owner_sql) -> None:
    await set_billing(owner_sql, True)
    user: User = await new_user()
    stale = event("RENEWAL", user)  # generated first, delivered last
    await send(client, event("INITIAL_PURCHASE", user))
    issue = event("BILLING_ISSUE", user)
    issue["grace_period_expiration_at_ms"] = issue["event_timestamp_ms"] + 3 * DAY_MS
    await send(client, issue)
    await drain()
    ent = await entitlement(user)
    assert ent["premium"] is True and ent["status"] == "grace"
    await send(client, event("REFUND", user))
    await send(client, stale)
    await drain()
    ent = await entitlement(user)
    assert ent["premium"] is False and ent["status"] == "refunded"
    outcome = await owner_sql(
        "select outcome from app.billing_events where event_id = :e", {"e": stale["id"]}
    )
    assert outcome[0][0] == "ignored_stale"


async def test_unknown_app_user_is_recorded_but_grants_nothing(client, owner_sql) -> None:
    ev = event("INITIAL_PURCHASE", None, app_user_id="$RCAnonymousID:abc123")
    assert (await send(client, ev)).json() == {"status": "recorded"}
    await drain()
    outcome = await owner_sql("select outcome from app.billing_events where event_id = :e", {"e": ev["id"]})
    assert outcome[0][0] == "ignored_unknown_user"


async def test_purchaser_leaving_keeps_household_access_until_period_end(client, new_user, owner_sql) -> None:
    await set_billing(owner_sql, True)
    owner, purchaser = await household_pair(new_user)
    await send(client, event("INITIAL_PURCHASE", purchaser))
    await drain()
    assert (await entitlement(owner))["premium"] is True

    assert (await purchaser.post("/v1/household/leave")).status_code == 204
    kept = await entitlement(owner)
    assert kept["premium"] is True and kept["purchaser_in_household"] is False
    # The purchaser's new household gains access only from the next renewal.
    assert (await entitlement(purchaser))["premium"] is False

    # The period ends: the old household loses access.
    await owner_sql(
        "update app.subscription_entitlements set current_period_end = now() - interval '1 minute'"
        " where purchaser_user_id = :u",
        {"u": str(purchaser.id)},
    )
    assert (await entitlement(owner))["premium"] is False

    await send(client, event("RENEWAL", purchaser))
    await drain()
    assert (await entitlement(purchaser))["premium"] is True
    assert (await entitlement(owner))["premium"] is False


async def test_transfer_moves_the_entitlement(client, new_user, owner_sql) -> None:
    await set_billing(owner_sql, True)
    old: User = await new_user()
    new: User = await new_user()
    await send(client, event("INITIAL_PURCHASE", old))
    await drain()
    await send(
        client,
        event(
            "TRANSFER", None, app_user_id=None, transferred_from=[str(old.id)], transferred_to=[str(new.id)]
        ),
    )
    await drain()
    assert (await entitlement(new))["premium"] is True
    assert (await entitlement(old))["premium"] is False
