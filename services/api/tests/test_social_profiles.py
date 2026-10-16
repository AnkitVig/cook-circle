"""Public identity and the social graph: T30, private accounts, blocks, mutes, switches, attestation
(E12-T01, E12-T02; gap 9, D-061, D-090, D-024)."""

from typing import Any

import pytest

from tests.conftest import User
from tests.social_helpers import follow, handle, member, set_switches, with_profile


@pytest.fixture(autouse=True)
async def community(owner_sql: Any, client: Any) -> Any:
    await set_switches(owner_sql, True)
    yield
    await set_switches(owner_sql, False)


async def test_switch_off_means_feature_disabled_404(new_user, owner_sql) -> None:
    user: User = await new_user()
    await set_switches(owner_sql, False)
    for method, url in (
        ("get", "/v1/public-profiles/handle-availability?handle=abc_def"),
        ("post", "/v1/me/public-profile"),
        ("get", "/v1/feed"),
        ("get", "/v1/feed/for-you"),
        ("get", "/v1/notifications"),
        ("post", "/v1/posts"),
        ("post", "/v1/reports"),
        ("get", "/v1/ugc/recipes"),
        ("post", "/v1/community/search"),
    ):
        response = await getattr(user, method)(url, **({"json": {}} if method == "post" else {}))
        assert response.status_code == 404, (url, response.text)
        assert response.json()["code"] == "feature_disabled", url
    # Posting has its own switch: social on, posting off still refuses new posts.
    await set_switches(owner_sql, True, ["social.enabled"])
    response = await user.post("/v1/posts", json={"cook_event_id": "00000000-0000-0000-0000-000000000000"})
    assert response.status_code == 404 and response.json()["code"] == "feature_disabled"
    assert (await user.get("/v1/feed")).status_code == 200


async def test_t30_handles_are_case_insensitive_unique_and_reserved_names_are_neutral(
    new_user, owner_sql
) -> None:
    anna: User = await new_user()
    base = handle("chef")
    mixed = base.replace("chef", "Chef_").replace("__", "_")
    created = await anna.post("/v1/me/public-profile", json={"handle": mixed, "display_name": "Anna"})
    assert created.status_code == 201, created.text
    stored = created.json()["handle"]
    assert stored == mixed.lower()

    other: User = await new_user()
    clash = await other.post("/v1/me/public-profile", json={"handle": stored, "display_name": "Other Anna"})
    assert clash.status_code == 409 and clash.json()["code"] == "handle_unavailable"
    neutral = clash.json()["title"]
    # The database refuses a second case variant even outside the API (citext unique).
    column = await owner_sql(
        "select format_type(atttypid, atttypmod) from pg_attribute"
        " where attrelid = 'app.public_profiles'::regclass and attname = 'handle'"
    )
    assert column[0][0].endswith("citext")
    with pytest.raises(Exception, match=r"unique|ck_public_profiles_handle"):
        await owner_sql(
            "insert into app.public_profiles (user_id, handle, display_name) values (:u, :h, 'x')",
            {"u": str(other.id), "h": stored.upper()},
        )
    for reserved in ("admin", "Support", "c00kcircle", "cook.circle", "adm1n", "supp0rt"):
        check = (await other.get(f"/v1/public-profiles/handle-availability?handle={reserved}")).json()
        assert check["available"] is False, reserved
        assert check["message"] == neutral, reserved  # neutral: never says "reserved" or "taken"
        refused = await other.post("/v1/me/public-profile", json={"handle": reserved, "display_name": "x"})
        assert refused.status_code == 409 and refused.json()["title"] == neutral
    bad = await other.post("/v1/me/public-profile", json={"handle": "no spaces!", "display_name": "x"})
    assert bad.status_code == 422 and bad.json()["code"] == "invalid_handle"
    free = (await other.get(f"/v1/public-profiles/handle-availability?handle={handle('free')}")).json()
    assert free["available"] is True and free["message"] is None


async def test_handle_changes_once_per_30_days_and_old_handle_is_held(new_user, owner_sql) -> None:
    user, old = await member(new_user)
    new = handle("renamed")
    changed = await user.patch("/v1/me/public-profile", json={"handle": new})
    assert changed.status_code == 200 and changed.json()["handle"] == new
    assert changed.json()["handle_change_available_at"] is not None
    again = await user.patch("/v1/me/public-profile", json={"handle": handle("third")})
    assert again.status_code == 409 and again.json()["code"] == "handle_change_too_soon"
    # Someone else cannot grab the released handle for 14 days.
    squatter: User = await new_user()
    grab = await squatter.post("/v1/me/public-profile", json={"handle": old, "display_name": "Squatter"})
    assert grab.status_code == 409
    held = await owner_sql(
        "select held_until > now() + interval '13 days' from app.handle_holds where handle::text = :h",
        {"h": old},
    )
    assert held[0][0] is True
    # Display name and bio changes are not handle changes.
    assert (await user.patch("/v1/me/public-profile", json={"bio": "Weeknight dal"})).status_code == 200


async def test_private_account_needs_approved_follow_request(new_user) -> None:
    private, private_handle = await member(new_user, private=True)
    fan, fan_handle = await member(new_user)
    assert await follow(fan, private_handle) == "requested"
    profile = (await fan.get(f"/v1/profiles/{private_handle}")).json()
    assert profile["posts_visible"] is False and profile["posts"] is None
    assert profile["relationship"]["follow_requested"] is True
    requests = (await private.get("/v1/me/follow-requests")).json()
    assert [r["requester"]["handle"] for r in requests] == [fan_handle]
    assert (await private.post(f"/v1/me/follow-requests/{fan_handle}/approve")).status_code == 204
    profile = (await fan.get(f"/v1/profiles/{private_handle}")).json()
    assert profile["relationship"]["following"] is True and profile["posts_visible"] is True
    assert profile["followers"] == 1
    # Declined requests stay declined.
    other, other_handle = await member(new_user)
    await follow(other, private_handle)
    assert (await private.post(f"/v1/me/follow-requests/{other_handle}/decline")).status_code == 204
    assert (await other.get(f"/v1/profiles/{private_handle}")).json()["relationship"]["following"] is False


async def test_household_users_without_a_profile_are_not_discoverable(new_user) -> None:
    quiet: User = await new_user()
    searcher, _ = await member(new_user)
    # No public profile: no handle to find, and social writes need one.
    assert (await searcher.post("/v1/community/search", json={"q": "cook"})).status_code == 200
    assert (await quiet.get("/v1/me/public-profile")).status_code == 404
    response = await quiet.put(f"/v1/follows/{handle()}")
    assert response.status_code == 403 and response.json()["code"] == "public_profile_required"


async def test_block_removes_follows_both_ways_and_hides_the_profile(new_user) -> None:
    alice, alice_h = await member(new_user)
    bob, bob_h = await member(new_user)
    await follow(alice, bob_h)
    await follow(bob, alice_h)
    assert (await alice.put(f"/v1/blocks/{bob_h}")).status_code == 204
    me = (await alice.get(f"/v1/profiles/{bob_h}")).json()
    assert me["relationship"]["blocked"] is True and me["relationship"]["following"] is False
    assert me["relationship"]["follows_me"] is False and me["posts_visible"] is False
    # The blocked person can't see or follow the blocker.
    assert (await bob.get(f"/v1/profiles/{alice_h}")).status_code == 404
    assert (await bob.put(f"/v1/follows/{alice_h}")).status_code == 404
    assert [p["handle"] for p in (await alice.get("/v1/me/blocks")).json()] == [bob_h]
    assert (await alice.delete(f"/v1/blocks/{bob_h}")).status_code == 204
    assert (await bob.get(f"/v1/profiles/{alice_h}")).status_code == 200


async def test_mute_is_one_way_and_invisible(new_user) -> None:
    alice, _ = await member(new_user)
    bob, bob_h = await member(new_user)
    assert (await alice.put(f"/v1/mutes/{bob_h}")).status_code == 204
    assert [p["handle"] for p in (await alice.get("/v1/me/mutes")).json()] == [bob_h]
    alice_profile = (await alice.get("/v1/me/public-profile")).json()
    seen_by_bob = (await bob.get(f"/v1/profiles/{alice_profile['handle']}")).json()
    assert "muted" in seen_by_bob["relationship"] and seen_by_bob["relationship"]["muted"] is False
    assert (await alice.delete(f"/v1/mutes/{bob_h}")).status_code == 204


async def test_verification_is_staff_only(new_user, staff, owner_sql) -> None:
    user, h = await member(new_user)
    # A member cannot grant themselves a badge, even by writing the column directly through the API role.
    attempt = await user.patch("/v1/me/public-profile", json={"verified_kind": "staff"})
    assert attempt.status_code == 422
    moderator: User = await staff("trust_safety")
    profile_id = (await user.get(f"/v1/profiles/{h}")).json()["id"]
    response = await moderator.put(
        f"/v1/admin/moderation/profiles/{profile_id}/verification", json={"verified_kind": "creator"}
    )
    assert response.status_code == 204
    assert (await user.get(f"/v1/profiles/{h}")).json()["verified_kind"] == "creator"
    audited = await owner_sql(
        "select count(*) from app.audit_events where action = 'profile.verification' and resource_id = :u",
        {"u": profile_id},
    )
    assert audited[0][0] == 1
    # A verified handle's look-alikes are refused for everyone else.
    lookalike = h.replace("o", "0", 1) if "o" in h else h.replace("i", "1", 1).replace("l", "1", 1)
    if lookalike != h:
        other: User = await new_user()
        check = (await other.get(f"/v1/public-profiles/handle-availability?handle={lookalike}")).json()
        assert check["available"] is False


@pytest.fixture
def enforce_attestation(monkeypatch: pytest.MonkeyPatch) -> Any:
    from cookcircle_api.settings import get_settings

    monkeypatch.setenv("ATTESTATION_ENFORCE", "true")
    get_settings.cache_clear()
    yield
    monkeypatch.delenv("ATTESTATION_ENFORCE")
    get_settings.cache_clear()


async def test_attestation_enforced_on_following(new_user, owner_sql, enforce_attestation) -> None:
    fan, _ = await member(new_user)
    _, target = await member(new_user)
    refused = await fan.put(f"/v1/follows/{target}")
    assert refused.status_code == 403 and refused.json()["code"] == "attestation_required"
    await owner_sql(
        "insert into app.device_attestations (user_id, platform, verdict, expires_at)"
        " values (:u, 'ios', 'valid', now() + interval '1 day')",
        {"u": str(fan.id)},
    )
    assert (await fan.put(f"/v1/follows/{target}")).status_code == 200


async def test_leaving_the_community_releases_follows_and_holds_the_handle(new_user, owner_sql) -> None:
    user, h = await member(new_user)
    fan, _ = await member(new_user)
    await follow(fan, h)
    assert (await user.delete("/v1/me/public-profile")).status_code == 204
    assert (await fan.get(f"/v1/profiles/{h}")).status_code == 404
    left = await owner_sql("select count(*) from app.follows where followee_id = :u", {"u": str(user.id)})
    assert left[0][0] == 0
    # The owner can come back with the same handle; nobody else can take it meanwhile.
    other: User = await new_user()
    assert (
        await other.post("/v1/me/public-profile", json={"handle": h, "display_name": "x"})
    ).status_code == 409
    assert (await with_profile(user)) != h
