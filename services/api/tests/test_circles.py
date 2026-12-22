"""Circles (spec 020 US2): T56, T57, friend invites, roles, cap, switch, watch list."""

from typing import Any

import pytest

from tests.conftest import User
from tests.social_helpers import FAKE_WATCHLIST, follow, member, set_switches

CIRCLE_SWITCHES = ("social.circles.enabled", "social.gatherings.enabled")


@pytest.fixture(autouse=True)
async def community(owner_sql: Any, client: Any) -> Any:
    await set_switches(owner_sql, True)
    await set_switches(owner_sql, True, CIRCLE_SWITCHES)
    yield
    await set_switches(owner_sql, False)
    await set_switches(owner_sql, False, CIRCLE_SWITCHES)


async def new_circle(owner: User, name: str = "Office Lunch Club") -> str:
    r = await owner.post("/v1/circles", json={"name": name})
    assert r.status_code == 201, r.text
    assert r.json()["my_role"] == "owner" and r.json()["member_count"] == 1
    return str(r.json()["id"])


async def link(owner: User, cid: str) -> str:
    r = await owner.post(f"/v1/circles/{cid}/links")
    assert r.status_code == 201, r.text
    assert r.json()["path"].startswith("/join/")
    return str(r.json()["token"])


async def test_t56_leaving_or_removal_revokes_feed_post_and_gathering_access(new_user) -> None:
    owner, _ = await member(new_user)
    leaver, _ = await member(new_user)
    removed, _ = await member(new_user)
    cid = await new_circle(owner)
    for m in (leaver, removed):
        assert (await m.post("/v1/invites/redeem", json={"token": await link(owner, cid)})).status_code == 200
    post = await owner.post(
        "/v1/posts",
        json={
            "cook_event_id": None,
            "kind": "cooking_tonight",
            "dishes": [{"label": "Pho"}],
            "visibility": "circle",
            "circle_id": cid,
        },
    )
    gathering = await owner.post(
        "/v1/gatherings",
        json={
            "kind": "lunch",
            "title": "Friday lunch",
            "starts_at": "2030-01-04T12:00:00Z",
            "neighbourhood": "Downtown",
            "address": "100 Example St",
            "circle_id": cid,
        },
    )
    assert gathering.status_code == 201, gathering.text
    gid = gathering.json()["id"]
    for m in (leaver, removed):
        assert (await m.get(f"/v1/posts/{post.json()['id']}")).status_code == 200
        assert (await m.get(f"/v1/gatherings/{gid}")).status_code == 200

    assert (await leaver.delete(f"/v1/circles/{cid}/members/{leaver.id}")).status_code == 204
    assert (await owner.delete(f"/v1/circles/{cid}/members/{removed.id}")).status_code == 204
    for m in (leaver, removed):
        assert (await m.get(f"/v1/posts/{post.json()['id']}")).status_code == 404
        assert (await m.get(f"/v1/circles/{cid}/feed")).status_code == 404
        assert (await m.get(f"/v1/circles/{cid}")).status_code == 404
        assert (await m.get(f"/v1/gatherings/{gid}")).status_code == 404


async def test_t57_links_are_single_use_expire_and_refuse_blocked_users(new_user, owner_sql) -> None:
    owner, _ = await member(new_user)
    first, _ = await member(new_user)
    second, second_h = await member(new_user)
    late, _ = await member(new_user)
    cid = await new_circle(owner)
    token = await link(owner, cid)
    assert (await first.post("/v1/invites/redeem", json={"token": token})).status_code == 200
    reused = await second.post("/v1/invites/redeem", json={"token": token})
    assert reused.status_code == 404 and reused.json()["code"] == "invite_invalid"

    blocked_token = await link(owner, cid)
    assert (await owner.put(f"/v1/blocks/{second_h}")).status_code == 204
    blocked = await second.post("/v1/invites/redeem", json={"token": blocked_token})
    assert blocked.status_code == 404 and blocked.json()["code"] == "invite_invalid"

    expired_token = await link(owner, cid)
    await owner_sql(
        "update app.social_invites set expires_at = now() - interval '1 minute' where redeemed_at is null"
    )
    assert (await late.post("/v1/invites/redeem", json={"token": expired_token})).status_code == 404

    revoked = (await owner.post(f"/v1/circles/{cid}/links")).json()
    assert (await owner.delete(f"/v1/invites/{revoked['id']}")).status_code == 204
    assert (await late.post("/v1/invites/redeem", json={"token": revoked["token"]})).status_code == 404
    assert (await late.post("/v1/invites/redeem", json={"token": "x" * 43})).status_code == 404


async def test_invites_from_friends_need_acceptance(new_user) -> None:
    owner, owner_h = await member(new_user)
    friend, _ = await member(new_user)
    stranger, _ = await member(new_user)
    await follow(friend, owner_h)
    cid = await new_circle(owner)
    assert (
        await owner.post(f"/v1/circles/{cid}/members", json={"user_ids": [str(stranger.id)]})
    ).status_code == 422
    assert (
        await owner.post(f"/v1/circles/{cid}/members", json={"user_ids": [str(friend.id)]})
    ).status_code == 200
    listed = (await friend.get("/v1/circles")).json()
    assert [c["id"] for c in listed["invitations"]] == [cid] and listed["circles"] == []
    # An invitation alone gives no access to the feed.
    assert (await friend.get(f"/v1/circles/{cid}/feed")).status_code == 404
    assert (await friend.post(f"/v1/circles/{cid}/join")).status_code == 200
    assert (await friend.get(f"/v1/circles/{cid}/feed")).status_code == 200
    names = [m["user_id"] for m in (await owner.get(f"/v1/circles/{cid}/members")).json()]
    assert str(friend.id) in names


async def test_roles_admin_cannot_remove_owner_and_owner_cannot_leave(new_user) -> None:
    owner, _ = await member(new_user)
    admin, _ = await member(new_user)
    other, _ = await member(new_user)
    cid = await new_circle(owner)
    for m in (admin, other):
        await m.post("/v1/invites/redeem", json={"token": await link(owner, cid)})
    assert (
        await admin.patch(f"/v1/circles/{cid}/members/{other.id}", json={"role": "admin"})
    ).status_code == 403
    assert (
        await owner.patch(f"/v1/circles/{cid}/members/{admin.id}", json={"role": "admin"})
    ).status_code == 200
    assert (await admin.delete(f"/v1/circles/{cid}/members/{owner.id}")).status_code == 403
    assert (await owner.delete(f"/v1/circles/{cid}/members/{owner.id}")).status_code == 409
    assert (await admin.delete(f"/v1/circles/{cid}/members/{other.id}")).status_code == 204
    assert (await admin.delete(f"/v1/circles/{cid}")).status_code == 403
    assert (await owner.delete(f"/v1/circles/{cid}")).status_code == 204
    assert (await admin.get(f"/v1/circles/{cid}")).status_code == 404


async def test_member_cap(new_user, owner_sql) -> None:
    owner, _ = await member(new_user)
    joiner, _ = await member(new_user)
    late, _ = await member(new_user)
    cid = await new_circle(owner)
    await owner_sql("update app.circles set member_cap = 2 where id = :c", {"c": cid})
    token = await link(owner, cid)
    assert (await joiner.post("/v1/invites/redeem", json={"token": token})).status_code == 200
    assert (await owner.post(f"/v1/circles/{cid}/links")).status_code == 409
    # A link created before the circle filled up still can't overfill it.
    await owner_sql("update app.circles set member_cap = 3 where id = :c", {"c": cid})
    spare = await link(owner, cid)
    await owner_sql("update app.circles set member_cap = 2 where id = :c", {"c": cid})
    full = await late.post("/v1/invites/redeem", json={"token": spare})
    assert full.status_code == 409 and full.json()["code"] == "circle_full"


async def test_switch_off_is_feature_disabled_and_names_hit_the_watch_list(
    new_user, owner_sql, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WATCHLIST_TERMS", FAKE_WATCHLIST)
    monkeypatch.delenv("COOKCIRCLE_WATCHLIST_FILE", raising=False)
    owner, _ = await member(new_user)
    bad = await owner.post("/v1/circles", json={"name": "zzfastword club"})
    assert bad.status_code == 422 and bad.json()["code"] == "name_not_allowed"
    await set_switches(owner_sql, False, ("social.circles.enabled",))
    off = await owner.post("/v1/circles", json={"name": "Anything"})
    assert off.status_code == 404 and off.json()["code"] == "feature_disabled"
