"""Privacy-review fixes for spec 020 (T032, D-269): B1 invite re-pointing, B2 redeem authority and
owner blocks, B3 gathering guard fields, N2 no tags on circle posts. Database checks run as the
API login under RLS, the same way a compromised or buggy API query would."""

from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.conftest import User
from tests.social_helpers import cook_event, follow, member, set_switches

CIRCLE_SWITCHES = ("social.circles.enabled", "social.gatherings.enabled")


@pytest.fixture(autouse=True)
async def community(owner_sql: Any, client: Any) -> Any:
    await set_switches(owner_sql, True)
    await set_switches(owner_sql, True, CIRCLE_SWITCHES)
    yield
    await set_switches(owner_sql, False)
    await set_switches(owner_sql, False, CIRCLE_SWITCHES)


@pytest.fixture
async def as_user(database: dict[str, str]) -> Any:
    """Run one statement as the API login with `user` as the RLS identity."""
    engine = create_async_engine(database["DATABASE_URL"])

    async def run(user: User, sql: str, params: dict[str, Any] | None = None) -> int:
        async with engine.begin() as conn:
            await conn.execute(text("select set_config('app.user_id', :u, true)"), {"u": str(user.id)})
            return (await conn.execute(text(sql), params or {})).rowcount

    yield run
    await engine.dispose()


async def new_circle(owner: User, name: str = "Supper Club") -> str:
    r = await owner.post("/v1/circles", json={"name": name})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


async def link(user: User, cid: str) -> str:
    r = await user.post(f"/v1/circles/{cid}/links")
    assert r.status_code == 201, r.text
    return str(r.json()["token"])


async def join(user: User, token: str) -> Any:
    return await user.post("/v1/invites/redeem", json={"token": token})


async def test_b1_invite_cannot_be_repointed_or_extended(new_user, owner_sql, as_user) -> None:
    attacker, _ = await member(new_user)
    victim, _ = await member(new_user)
    mine = await new_circle(attacker, "Mine")
    theirs = await new_circle(victim, "Theirs")
    await link(attacker, mine)
    (invite_id,) = (
        await owner_sql("select id from app.social_invites where created_by = :u", {"u": str(attacker.id)})
    )[0]

    for change in (
        "target_id = :theirs",
        "expires_at = now() + interval '1 year'",
        "redeemed_at = null, target_id = :theirs",
    ):
        with pytest.raises(Exception, match=r"not allowed|row-level security"):
            await as_user(
                attacker,
                f"update app.social_invites set {change} where id = :i",  # noqa: S608
                {"i": invite_id, "theirs": theirs},
            )
    # Revoking is the one change the creator may make.
    assert (
        await as_user(
            attacker, "update app.social_invites set revoked_at = now() where id = :i", {"i": invite_id}
        )
        == 1
    )


async def test_b2_owner_block_and_lost_admin_role_stop_links_and_invites(new_user) -> None:
    owner, _ = await member(new_user)
    admin, admin_h = await member(new_user)
    outsider, outsider_h = await member(new_user)
    cid = await new_circle(owner)
    assert (await join(admin, await link(owner, cid))).status_code == 200
    assert (
        await owner.patch(f"/v1/circles/{cid}/members/{admin.id}", json={"role": "admin"})
    ).status_code == 200
    await follow(outsider, admin_h)

    # The owner has blocked the outsider: neither the admin's link nor a direct invite gets them in.
    assert (await owner.put(f"/v1/blocks/{outsider_h}")).status_code == 204
    refused = await join(outsider, await link(admin, cid))
    assert refused.status_code == 404 and refused.json()["code"] == "invite_invalid"
    direct = await admin.post(f"/v1/circles/{cid}/members", json={"user_ids": [str(outsider.id)]})
    assert direct.status_code == 422 and direct.json()["code"] == "not_a_friend"

    # A demoted admin's unused link stops working.
    late, _ = await member(new_user)
    token = await link(admin, cid)
    assert (
        await owner.patch(f"/v1/circles/{cid}/members/{admin.id}", json={"role": "member"})
    ).status_code == 200
    stale = await join(late, token)
    assert stale.status_code == 404 and stale.json()["code"] == "invite_invalid"


async def test_b3_host_cannot_write_guarded_gathering_fields(new_user, owner_sql, as_user) -> None:
    host, _ = await member(new_user)
    g = await host.post(
        "/v1/gatherings",
        json={
            "kind": "potluck",
            "title": "Winter potluck",
            "starts_at": "2030-02-01T18:00:00Z",
            "neighbourhood": "Plateau",
            "address": "1 Example Ave",
        },
    )
    assert g.status_code == 201, g.text
    gid = g.json()["id"]
    (other_conv,) = (await owner_sql("select gen_random_uuid()"))[0]
    for change in (
        "status = 'cancelled'",
        "conversation_id = :c",
        "address_purged_at = now()",
    ):
        with pytest.raises(Exception, match="not allowed"):
            await as_user(
                host,
                f"update app.gatherings set {change} where id = :g",  # noqa: S608
                {"g": gid, "c": other_conv},
            )
    # Ordinary edits and the real cancel path (a definer function) still work.
    assert (await host.patch(f"/v1/gatherings/{gid}", json={"title": "Winter potluck!"})).status_code == 200
    assert (await host.post(f"/v1/gatherings/{gid}/cancel")).status_code == 200
    (status, purged) = (
        await owner_sql(
            "select status, address_purged_at is not null from app.gatherings where id = :g", {"g": gid}
        )
    )[0]
    assert status == "cancelled" and purged


async def test_n2_circle_posts_cannot_tag_people(new_user, owner_sql) -> None:
    author, _ = await member(new_user)
    cid = await new_circle(author)
    cook = await cook_event(owner_sql, author)
    r = await author.post(
        "/v1/posts",
        json={
            "cook_event_id": cook,
            "visibility": "circle",
            "circle_id": cid,
            "tag_user_ids": [str(author.id)],
        },
    )
    assert r.status_code == 422 and r.json()["code"] == "invalid_kind_fields"
