"""Privacy jobs, analytics consent, staff admin, attestation (FR-01, FR-12, gap 1, gap 2, gap 4)."""

import os
from typing import Any

import pytest

from cookcircle_api.analytics import catalog as analytics
from cookcircle_api.db import worker_session
from cookcircle_api.privacy.jobs import delete_account
from cookcircle_api.worker import drain
from tests.conftest import User


async def make_due(owner_sql, user: User) -> str:
    await user.post("/v1/me/deletion")
    rows = await owner_sql(
        "update app.privacy_requests set due_at = now() - interval '1 minute'"
        " where user_id = :u and kind = 'delete_account' returning id",
        {"u": str(user.id)},
    )
    await owner_sql(
        "update app.jobs set available_at = now() where kind = 'privacy.delete_account'"
        " and payload->>'user_id' = :u",
        {"u": str(user.id)},
    )
    return str(rows[0][0])


async def test_deletion_removes_private_data_and_household_of_one(new_user, owner_sql) -> None:
    user: User = await new_user()
    hh = (await user.get("/v1/household")).json()["id"]
    await user.put("/v1/me/targets", json={"mode": "custom", "kcal": 2000})
    await user.put("/v1/me/preferences", json={"allergens": ["milk"]})
    await make_due(owner_sql, user)
    await drain()
    profile = await owner_sql(
        "select status, display_name from app.profiles where id = :u", {"u": str(user.id)}
    )
    assert profile[0][0] == "deleted" and profile[0][1] is None
    for table in ("nutrition_targets", "user_exclusions"):
        left = await owner_sql(f"select count(*) from app.{table} where user_id = :u", {"u": str(user.id)})  # noqa: S608
        assert left[0][0] == 0, table
    assert (await owner_sql("select count(*) from app.households where id = :h", {"h": hh}))[0][0] == 0
    assert (await user.get("/v1/me")).status_code == 403


async def test_deleting_an_owner_hands_the_household_to_the_next_member(new_user, owner_sql) -> None:
    owner: User = await new_user()
    code = (await owner.post("/v1/household/invites", json={"email": "m@example.com"})).json()["code"]
    member: User = await new_user()
    hh = (await member.post("/v1/invites/accept", json={"code": code})).json()["id"]
    await make_due(owner_sql, owner)
    await drain()
    household = (await member.get("/v1/household")).json()
    assert household["id"] == hh and household["my_role"] == "owner" and len(household["members"]) == 1


async def test_deletion_is_not_run_before_it_is_due(new_user, owner_sql) -> None:
    user: User = await new_user()
    request_id = (await user.post("/v1/me/deletion")).json()["id"]
    with pytest.raises(RuntimeError):
        async with worker_session() as session:
            await delete_account(session, {"request_id": request_id, "user_id": str(user.id)})
    assert (await user.get("/v1/me")).status_code == 200


async def test_export_is_downloadable_only_by_its_owner(new_user, owner_sql) -> None:
    user: User = await new_user()
    await user.put("/v1/me/targets", json={"mode": "more_protein"})
    request_id = (await user.post("/v1/me/export")).json()["id"]
    not_ready = await user.get(f"/v1/me/privacy-requests/{request_id}/download")
    assert not_ready.status_code == 409
    await drain()
    download = await user.get(f"/v1/me/privacy-requests/{request_id}/download")
    assert download.status_code == 200
    document = download.json()
    assert document["profile"][0]["id"] == str(user.id)
    assert document["targets"][0]["mode"] == "more_protein"
    stranger: User = await new_user()
    assert (await stranger.get(f"/v1/me/privacy-requests/{request_id}/download")).status_code == 404


async def test_t19_analytics_allow_list_drops_sensitive_fields() -> None:
    spec = analytics.CATALOG["cook.confirmed"]
    props = analytics.filter_properties(
        spec,
        {
            "cook_event_id": "c1",
            "servings_made": "4",
            "kcal": "512",
            "ingredient": "paneer",
            "note": "free text",
        },
    )
    assert props == {"cook_event_id": "c1", "servings_made": "4"}
    assert analytics.analytics_id("abc") != "abc" and len(analytics.analytics_id("abc")) == 64


async def test_t18_no_event_without_consent(new_user, monkeypatch) -> None:
    from pydantic import SecretStr

    from cookcircle_api.settings import get_settings

    sent: list[dict[str, Any]] = []

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

    class FakeClient:
        def __init__(self, *a: object, **k: object) -> None: ...
        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *a: object) -> None: ...
        async def post(self, url: str, json: dict[str, Any]) -> FakeResponse:
            sent.append(json)
            return FakeResponse()

    monkeypatch.setattr(analytics.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(get_settings(), "posthog_api_key", SecretStr("phc_test"))
    user: User = await new_user()
    payload = {"user_id": str(user.id), "session_id": "s1", "mode": "allow_missing", "candidate_count": 3}
    async with worker_session() as session:
        assert await analytics.capture(session, "recommendation.session_created", payload) is False
    await user.put("/v1/me/consents", json={"product_analytics": True})
    async with worker_session() as session:
        assert await analytics.capture(session, "recommendation.session_created", payload) is True
    assert len(sent) == 1 and sent[0]["distinct_id"] != str(user.id)
    assert "user_id" not in sent[0]["properties"]


async def test_admin_requires_staff_role_and_mfa(new_user, owner_sql) -> None:
    plain: User = await new_user()
    assert (await plain.get("/v1/admin/switches")).status_code == 403
    staff_aal1: User = await new_user()
    await owner_sql(
        "insert into app.staff_roles (user_id, role) values (:u, 'admin')", {"u": str(staff_aal1.id)}
    )
    response = await staff_aal1.get("/v1/admin/switches")
    assert response.status_code == 403 and response.json()["code"] == "mfa_required"


async def test_t21_kill_switch_flip_is_audited_and_served_in_config(new_user, owner_sql, client) -> None:
    admin: User = await new_user(aal="aal2")
    await owner_sql("insert into app.staff_roles (user_id, role) values (:u, 'admin')", {"u": str(admin.id)})
    flipped = await admin.put(
        "/v1/admin/switches/ai.explainer.enabled", json={"enabled": False, "reason": "provider outage drill"}
    )
    assert flipped.status_code == 200
    config = (await client.get("/v1/config")).json()
    assert config["switches"]["ai.explainer.enabled"] is False
    audited = await owner_sql(
        "select count(*) from app.audit_events where action = 'switch.set' and actor_id = :u",
        {"u": str(admin.id)},
    )
    assert audited[0][0] == 1
    await admin.put("/v1/admin/switches/ai.explainer.enabled", json={"enabled": True, "reason": "drill over"})
    health = (await admin.get("/v1/admin/health")).json()
    assert set(health["integrations"]) >= {"posthog", "anthropic", "csam_scanning"}


async def test_attestation_challenge_is_single_use_and_log_only(new_user) -> None:
    user: User = await new_user()
    challenge = (await user.post("/v1/attestation/challenge")).json()["challenge"]
    body = {"platform": "ios", "challenge": challenge, "attestation": "AAAA", "key_id": "k1"}
    first = await user.post("/v1/attestation/verify", json=body)
    assert first.status_code == 200 and first.json() == {"verdict": "unverified", "enforced": False}
    assert (await user.post("/v1/attestation/verify", json=body)).status_code == 409


async def test_invite_job_runs_without_smtp_and_clears_the_address(new_user, owner_sql) -> None:
    os.environ.pop("SMTP_HOST", None)
    owner: User = await new_user()
    invite = (await owner.post("/v1/household/invites", json={"email": "private@example.com"})).json()
    await drain()
    job = await owner_sql(
        "select status, payload from app.jobs where dedupe_key = :d", {"d": f"invite:{invite['id']}"}
    )
    assert job[0][0] == "done" and job[0][1] == {}


async def test_expired_idempotency_key_is_not_replayed_and_housekeeping_purges(new_user, owner_sql) -> None:
    from cookcircle_api.common.housekeeping import purge_expired

    user: User = await new_user()
    key = "fixed-key-123"
    first = await user.post("/v1/me/export", headers={"Idempotency-Key": key})
    assert first.status_code == 202
    await owner_sql(
        "update app.idempotency_keys set expires_at = now() - interval '1 minute' where key = :k", {"k": key}
    )
    async with worker_session() as session:
        await purge_expired(session, {})
    left = await owner_sql("select count(*) from app.idempotency_keys where key = :k", {"k": key})
    assert left[0][0] == 0


async def test_account_deletion_removes_own_media_but_keeps_blocked_evidence(new_user, owner_sql) -> None:
    user: User = await new_user()
    for state in ("clean", "blocked"):
        await owner_sql(
            "insert into app.media_assets (owner_user_id, purpose, storage_key, content_type, scan_state)"
            " values (:u, 'post', :k, 'image/jpeg', :s)",
            {"u": str(user.id), "k": f"quarantine/{user.id}/{state}", "s": state},
        )
    await make_due(owner_sql, user)
    await drain()
    left = await owner_sql(
        "select scan_state from app.media_assets where owner_user_id = :u", {"u": str(user.id)}
    )
    assert [r[0] for r in left] == ["blocked"]


async def test_admin_lists_staff_role_holders(new_user, owner_sql) -> None:
    admin: User = await new_user(aal="aal2")
    await owner_sql("insert into app.staff_roles (user_id, role) values (:u, 'admin')", {"u": str(admin.id)})
    roles = (await admin.get("/v1/admin/staff-roles")).json()
    assert {"user_id": str(admin.id), "role": "admin"}.items() <= next(
        r for r in roles if r["user_id"] == str(admin.id)
    ).items()


async def test_requests_get_a_request_id_and_security_headers(client) -> None:
    response = await client.get("/v1/health", headers={"X-Request-ID": "abc-123"})
    assert response.headers["x-request-id"] == "abc-123"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    bad = await client.get("/v1/health", headers={"X-Request-ID": "<script>" * 20})
    assert bad.headers["x-request-id"] != "<script>" * 20


async def test_ai_telemetry_from_receipts_passes_the_catalog_but_content_does_not() -> None:
    spec = analytics.CATALOG["ai.call_completed"]
    props = analytics.filter_properties(
        spec,
        {
            "task": "receipt_extraction",
            "provider": "anthropic",
            "model": "m",
            "latency_ms": 900,
            "fallback": False,
            "line_count": 12,
            "input_tokens": 1500,
            "output_tokens": 300,
            "cost_usd": "0.004",
            "raw_text": "2x PANEER 400G $9.99",
            "items": ["paneer"],
        },
    )
    assert "raw_text" not in props and "items" not in props
    assert props["line_count"] == 12 and props["provider"] == "anthropic"


async def test_health_is_visible_to_any_mfa_staff_role_but_not_users(new_user, owner_sql) -> None:
    editor: User = await new_user(aal="aal2")
    await owner_sql(
        "insert into app.staff_roles (user_id, role) values (:u, 'editor')", {"u": str(editor.id)}
    )
    assert (await editor.get("/v1/admin/health")).status_code == 200
    plain: User = await new_user(aal="aal2")
    assert (await plain.get("/v1/admin/health")).status_code == 403
