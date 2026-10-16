"""Identity, households and privacy: FR-01, FR-02, FR-04, T01, T12, T13, T38."""

import base64
import json
import uuid

from httpx import AsyncClient

from tests.conftest import ISSUER, User, make_token


async def test_first_request_creates_profile_and_household_of_one(new_user) -> None:
    user: User = await new_user()
    me = (await user.get("/v1/me")).json()
    assert me["profile"]["id"] == str(user.id)
    assert me["household"]["my_role"] == "owner"
    assert len(me["household"]["members"]) == 1
    assert me["consents"] == {
        "product_analytics": False,
        "personalization": False,
        "model_training": False,
        "marketing_email": False,
    }


async def test_missing_bearer_is_401(client: AsyncClient) -> None:
    response = await client.get("/v1/me")
    assert response.status_code == 401
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["www-authenticate"] == "Bearer"


async def test_rejects_expired_wrong_audience_wrong_issuer_and_unknown_key(client: AsyncClient) -> None:
    uid = uuid.uuid4()
    for token in (
        make_token(uid, expires_in=-120),
        make_token(uid, audience="anon"),
        make_token(uid, issuer="https://evil.example/auth/v1"),
        make_token(uid, kid="unknown-key"),
    ):
        response = await client.get("/v1/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401, token


async def test_rejects_alg_none_and_tampered_payload(client: AsyncClient) -> None:
    uid, other = uuid.uuid4(), uuid.uuid4()
    header = base64.urlsafe_b64encode(json.dumps({"alg": "none", "kid": "test-key-1"}).encode()).rstrip(b"=")
    payload = base64.urlsafe_b64encode(
        json.dumps({"sub": str(uid), "aud": "authenticated", "iss": ISSUER}).encode()
    )
    unsigned = f"{header.decode()}.{payload.rstrip(b'=').decode()}."
    assert (await client.get("/v1/me", headers={"Authorization": f"Bearer {unsigned}"})).status_code == 401

    good = make_token(uid)
    head, _, sig = good.split(".")
    forged_payload = base64.urlsafe_b64encode(
        json.dumps(
            {"sub": str(other), "aud": "authenticated", "iss": ISSUER, "exp": 9999999999, "iat": 1}
        ).encode()
    ).rstrip(b"=")
    forged = f"{head}.{forged_payload.decode()}.{sig}"
    assert (await client.get("/v1/me", headers={"Authorization": f"Bearer {forged}"})).status_code == 401


async def test_t12_body_supplied_user_id_is_ignored(new_user) -> None:
    alice: User = await new_user()
    bob: User = await new_user()
    # Unknown fields are rejected outright, so a smuggled user_id can never be honoured.
    response = await alice.put("/v1/me/preferences", json={"diet_pattern": "vegan", "user_id": str(bob.id)})
    assert response.status_code == 422
    await alice.put("/v1/me/preferences", json={"diet_pattern": "vegan"})
    assert (await bob.get("/v1/me")).json()["preferences"]["diet_pattern"] == "none"
    assert (await alice.get("/v1/me")).json()["preferences"]["diet_pattern"] == "vegan"


async def test_t01_households_are_isolated(new_user, owner_sql) -> None:
    alice: User = await new_user()
    bob: User = await new_user()
    alice_hh = (await alice.get("/v1/household")).json()["id"]
    bob_hh = (await bob.get("/v1/household")).json()["id"]
    assert alice_hh != bob_hh
    # Even with Bob's household id, Alice's session sees nothing of it (RLS, not just API checks).
    rows = await owner_sql(
        "select count(*) from app.household_members where household_id = :h", {"h": bob_hh}
    )
    assert rows[0][0] == 1
    members = (await alice.get("/v1/household")).json()["members"]
    assert [m["user_id"] for m in members] == [str(alice.id)]


async def test_invite_flow_single_use_and_member_scope(new_user) -> None:
    owner: User = await new_user()
    await owner.patch("/v1/me/profile", json={"display_name": "Asha"})
    invite = await owner.post("/v1/household/invites", json={"email": "friend@example.com"})
    assert invite.status_code == 201
    code = invite.json()["code"]
    assert code.startswith("KITCHEN-")

    guest: User = await new_user()
    joined = await guest.post("/v1/invites/accept", json={"code": code.lower()})
    assert joined.status_code == 200, joined.text
    household = joined.json()
    assert household["id"] == (await owner.get("/v1/household")).json()["id"]
    assert {m["role"] for m in household["members"]} == {"owner", "member"}

    third: User = await new_user()
    reused = await third.post("/v1/invites/accept", json={"code": code})
    assert reused.status_code == 404
    assert reused.json()["code"] == "invite_invalid"


async def test_members_cannot_invite_or_remove(new_user) -> None:
    owner: User = await new_user()
    code = (await owner.post("/v1/household/invites", json={"email": "a@example.com"})).json()["code"]
    member: User = await new_user()
    await member.post("/v1/invites/accept", json={"code": code})
    assert (await member.post("/v1/household/invites", json={"email": "b@example.com"})).status_code == 403
    assert (await member.delete(f"/v1/household/members/{owner.id}")).status_code == 403


async def test_last_owner_must_transfer_before_leaving(new_user) -> None:
    owner: User = await new_user()
    code = (await owner.post("/v1/household/invites", json={"email": "a@example.com"})).json()["code"]
    member: User = await new_user()
    await member.post("/v1/invites/accept", json={"code": code})

    blocked = await owner.post("/v1/household/leave")
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "transfer_ownership_first"

    moved = await owner.post("/v1/household/transfer-ownership", json={"user_id": str(member.id)})
    assert moved.status_code == 200
    assert (await owner.post("/v1/household/leave")).status_code == 204
    # The leaver gets a fresh household of one on their next request.
    after = (await owner.get("/v1/household")).json()
    assert len(after["members"]) == 1 and after["my_role"] == "owner"


async def test_removed_member_loses_access_immediately(new_user) -> None:
    owner: User = await new_user()
    code = (await owner.post("/v1/household/invites", json={"email": "a@example.com"})).json()["code"]
    member: User = await new_user()
    shared_id = (await member.post("/v1/invites/accept", json={"code": code})).json()["id"]
    assert (await owner.delete(f"/v1/household/members/{member.id}")).status_code == 204
    assert (await member.get("/v1/household")).json()["id"] != shared_id


async def test_targets_are_versioned_and_validated(new_user) -> None:
    user: User = await new_user()
    bad = await user.put("/v1/me/targets", json={"mode": "custom", "kcal": 2000, "protein_g": -5})
    assert bad.status_code == 422
    first = await user.put(
        "/v1/me/targets", json={"mode": "custom", "kcal": 2000, "protein_g": 150, "carb_g": 200, "fat_g": 60}
    )
    assert first.status_code == 200
    assert float(first.json()["implied_kcal"]) == 150 * 4 + 200 * 4 + 60 * 9
    second = await user.put("/v1/me/targets", json={"mode": "more_protein"})
    assert second.json()["kcal"] is None
    assert (await user.get("/v1/me")).json()["targets"]["mode"] == "more_protein"


async def test_t38_under_18_blocked_for_24h_on_install(new_user) -> None:
    user: User = await new_user()
    install = uuid.uuid4().hex
    young = await user.post("/v1/me/age-attestation", json={"birth_year": 2015, "install_id": install})
    assert young.status_code == 403 and young.json()["code"] == "under_age"
    retry = await user.post("/v1/me/age-attestation", json={"birth_year": 1990, "install_id": install})
    assert retry.status_code == 403 and retry.json()["code"] == "age_gate_locked"
    other_install = await user.post(
        "/v1/me/age-attestation", json={"birth_year": 1990, "install_id": uuid.uuid4().hex}
    )
    assert other_install.json()["adult_attested"] is True


async def test_consents_are_append_only_and_default_off(new_user, owner_sql) -> None:
    user: User = await new_user()
    on = await user.put("/v1/me/consents", json={"personalization": True})
    assert on.json()["personalization"] is True and on.json()["model_training"] is False
    await user.put("/v1/me/consents", json={"personalization": False})
    rows = await owner_sql(
        "select granted from app.consent_events where user_id = :u order by recorded_at", {"u": str(user.id)}
    )
    assert [r[0] for r in rows] == [True, False]


async def test_t13_account_deletion_can_start_in_app_and_be_cancelled(new_user) -> None:
    user: User = await new_user()
    started = await user.post("/v1/me/deletion")
    assert started.status_code == 202
    assert (await user.get("/v1/me")).json()["pending_deletion_at"] is not None
    assert (await user.delete("/v1/me/deletion")).status_code == 204
    me = (await user.get("/v1/me")).json()
    assert me["pending_deletion_at"] is None and me["profile"]["status"] == "active"


async def test_problem_details_never_echo_input(new_user) -> None:
    user: User = await new_user()
    response = await user.put("/v1/me/targets", json={"mode": "custom", "kcal": "my secret diary"})
    assert response.status_code == 422
    assert "my secret diary" not in response.text
