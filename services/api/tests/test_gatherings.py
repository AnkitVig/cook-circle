"""Gatherings (spec 020 US3): T58, T59, T55, acceptance rules, waitlist, slots, cancel, chat."""

import asyncio
from typing import Any

import pytest

from cookcircle_api.worker import drain
from tests.conftest import User
from tests.social_helpers import PRIVATE_KEYS, follow, keys_in, member, set_switches

SWITCHES = ("social.circles.enabled", "social.gatherings.enabled", "chat.enabled")
ADDRESS = "42 Maple Avenue, Unit 3"


@pytest.fixture(autouse=True)
async def community(owner_sql: Any, client: Any) -> Any:
    await set_switches(owner_sql, True)
    await set_switches(owner_sql, True, SWITCHES)
    yield
    await set_switches(owner_sql, False)
    await set_switches(owner_sql, False, SWITCHES)


async def friends_of(host_h: str, *guests: User) -> None:
    for g in guests:
        await follow(g, host_h)


async def plan(host: User, **body: Any) -> dict[str, Any]:
    payload = {
        "kind": "potluck",
        "title": "Saturday potluck",
        "starts_at": "2030-06-01T22:00:00Z",
        "neighbourhood": "Leslieville",
        "address": ADDRESS,
        "slots": [{"course": "main", "label": "A main"}, {"course": "dessert", "label": "Something sweet"}],
        **body,
    }
    r = await host.post("/v1/gatherings", json=payload)
    assert r.status_code == 201, r.text
    return dict(r.json())


async def going(user: User, gid: str) -> dict[str, Any]:
    r = await user.put(f"/v1/gatherings/{gid}/rsvp", json={"rsvp": "going"})
    assert r.status_code == 200, r.text
    return dict(r.json())


async def test_t58_address_only_for_accepted_guests_and_link_guests_wait(new_user) -> None:
    host, host_h = await member(new_user)
    friend, _ = await member(new_user)
    stranger, _ = await member(new_user)
    outsider, _ = await member(new_user)
    await friends_of(host_h, friend)
    g = await plan(host, invite_user_ids=[str(friend.id)])
    gid = g["id"]
    assert g["address"] == ADDRESS and g["is_host"]

    invited_view = (await friend.get(f"/v1/gatherings/{gid}")).json()
    assert invited_view["address"] is None and invited_view["neighbourhood"] == "Leslieville"
    assert invited_view["guests"] == []  # counts only until accepted
    accepted = await going(friend, gid)
    assert accepted["my_guest"]["status"] == "accepted" and accepted["address"] == ADDRESS

    token = (await host.post(f"/v1/gatherings/{gid}/links")).json()["token"]
    assert (await stranger.post("/v1/invites/redeem", json={"token": token})).json()[
        "target_kind"
    ] == "gathering"
    waiting = await going(stranger, gid)
    assert waiting["my_guest"]["status"] == "pending" and waiting["address"] is None
    assert (await outsider.get(f"/v1/gatherings/{gid}")).status_code == 404

    approved = await host.post(f"/v1/gatherings/{gid}/guests/{stranger.id}/approve")
    assert approved.status_code == 200, approved.text
    assert (await stranger.get(f"/v1/gatherings/{gid}")).json()["address"] == ADDRESS

    # Saying maybe gives the address back up.
    maybe = await stranger.put(f"/v1/gatherings/{gid}/rsvp", json={"rsvp": "maybe"})
    assert maybe.json()["my_guest"]["status"] == "none" and maybe.json()["address"] is None


async def test_t58_address_and_notes_purged_seven_days_after(new_user, owner_sql) -> None:
    host, host_h = await member(new_user)
    friend, _ = await member(new_user)
    await friends_of(host_h, friend)
    g = await plan(host, invite_user_ids=[str(friend.id)])
    await going(friend, g["id"])
    await friend.put(f"/v1/gatherings/{g['id']}/dietary-note", json={"note": "No peanuts please"})
    await owner_sql(
        "update app.gatherings set starts_at = now() - interval '9 days', ends_at = now() - interval '8 days'"
        " where id = :g",
        {"g": g["id"]},
    )
    await drain()
    from cookcircle_api.db import worker_session
    from cookcircle_api.social.jobs import purge_gathering_addresses

    async with worker_session() as session:
        await purge_gathering_addresses(session, {})
    left = await owner_sql(
        "select (select count(*) from app.gathering_addresses where gathering_id = :g),"
        " (select count(*) from app.gathering_dietary_notes where gathering_id = :g)",
        {"g": g["id"]},
    )
    assert tuple(left[0]) == (0, 0)
    assert (await host.get(f"/v1/gatherings/{g['id']}")).json()["address"] is None


async def test_t59_dietary_notes_are_host_only(new_user) -> None:
    host, host_h = await member(new_user)
    a, _ = await member(new_user)
    b, _ = await member(new_user)
    await friends_of(host_h, a, b)
    g = await plan(host, invite_user_ids=[str(a.id), str(b.id)])
    for u in (a, b):
        await going(u, g["id"])
    await a.put(f"/v1/gatherings/{g['id']}/dietary-note", json={"note": "Vegetarian"})
    assert "Vegetarian" not in str((await b.get(f"/v1/gatherings/{g['id']}")).json())
    assert (await b.get(f"/v1/gatherings/{g['id']}/dietary-notes")).status_code == 404
    notes = (await host.get(f"/v1/gatherings/{g['id']}/dietary-notes")).json()
    assert [n["note"] for n in notes] == ["Vegetarian"]
    assert (await a.get(f"/v1/gatherings/{g['id']}")).json()["my_guest"]["dietary_note"] == "Vegetarian"


async def test_t55_gathering_payloads_carry_no_private_data(new_user) -> None:
    host, host_h = await member(new_user)
    guest, _ = await member(new_user)
    await friends_of(host_h, guest)
    await host.post("/v1/intake", json={"kind": "manual", "label": "Private fixture", "kcal": 777})
    g = await plan(host, invite_user_ids=[str(guest.id)])
    body = await going(guest, g["id"])
    for payload in (body, (await guest.get("/v1/gatherings")).json()):
        assert not (keys_in(payload) & PRIVATE_KEYS)
        assert "Private fixture" not in str(payload) and "777" not in str(payload)


async def test_waitlist_promotes_in_order_and_notifies(new_user, owner_sql) -> None:
    host, host_h = await member(new_user)
    guests = [(await member(new_user))[0] for _ in range(4)]
    await friends_of(host_h, *guests)
    g = await plan(host, guest_limit=2, invite_user_ids=[str(u.id) for u in guests])
    statuses = [(await going(u, g["id"]))["my_guest"]["status"] for u in guests]
    assert statuses == ["accepted", "accepted", "waitlisted", "waitlisted"]
    await guests[0].put(f"/v1/gatherings/{g['id']}/rsvp", json={"rsvp": "declined"})
    assert (await guests[2].get(f"/v1/gatherings/{g['id']}")).json()["my_guest"]["status"] == "accepted"
    assert (await guests[3].get(f"/v1/gatherings/{g['id']}")).json()["my_guest"]["status"] == "waitlisted"
    await drain()
    inbox = (await guests[2].get("/v1/notifications")).json()["items"]
    assert any("place opened up" in n["summary"] for n in inbox), inbox
    # Raising the limit pulls in the next waitlisted guest.
    assert (await host.patch(f"/v1/gatherings/{g['id']}", json={"guest_limit": 3})).status_code == 200
    assert (await guests[3].get(f"/v1/gatherings/{g['id']}")).json()["my_guest"]["status"] == "accepted"


async def test_limit_never_exceeded_under_concurrent_rsvps(new_user, owner_sql) -> None:
    host, host_h = await member(new_user)
    guests = [(await member(new_user))[0] for _ in range(6)]
    await friends_of(host_h, *guests)
    g = await plan(host, guest_limit=2, invite_user_ids=[str(u.id) for u in guests])
    results = await asyncio.gather(
        *(u.put(f"/v1/gatherings/{g['id']}/rsvp", json={"rsvp": "going"}) for u in guests)
    )
    assert all(r.status_code == 200 for r in results), [r.text for r in results]
    accepted = await owner_sql(
        "select count(*) from app.gathering_guests where gathering_id = :g and status = 'accepted'",
        {"g": g["id"]},
    )
    assert accepted[0][0] == 2


async def test_one_slot_per_guest_and_slot_race(new_user) -> None:
    host, host_h = await member(new_user)
    a, _ = await member(new_user)
    b, _ = await member(new_user)
    await friends_of(host_h, a, b)
    g = await plan(host, invite_user_ids=[str(a.id), str(b.id)])
    for u in (a, b):
        await going(u, g["id"])
    main, dessert = g["slots"][0]["id"], g["slots"][1]["id"]
    race = await asyncio.gather(
        a.post(f"/v1/gatherings/{g['id']}/slots/{main}/claim", json={}),
        b.post(f"/v1/gatherings/{g['id']}/slots/{main}/claim", json={}),
    )
    codes = sorted(r.status_code for r in race)
    assert codes == [200, 409], [r.text for r in race]
    winner = a if race[0].status_code == 200 else b
    second = await winner.post(f"/v1/gatherings/{g['id']}/slots/{dessert}/claim", json={})
    assert second.status_code == 409 and second.json()["code"] == "already_claimed"
    # Only accepted guests (and the host) can claim.
    outsider, _ = await member(new_user)
    assert (
        await outsider.post(f"/v1/gatherings/{g['id']}/slots/{dessert}/claim", json={})
    ).status_code == 404
    # Leaving frees the slot.
    await winner.put(f"/v1/gatherings/{g['id']}/rsvp", json={"rsvp": "declined"})
    slots = (await host.get(f"/v1/gatherings/{g['id']}")).json()["slots"]
    assert all(s["claimed_by"] is None for s in slots)


async def test_cancel_deletes_address_and_notes_and_notifies(new_user, owner_sql) -> None:
    host, host_h = await member(new_user)
    guest, _ = await member(new_user)
    await friends_of(host_h, guest)
    g = await plan(host, invite_user_ids=[str(guest.id)])
    await going(guest, g["id"])
    await guest.put(f"/v1/gatherings/{g['id']}/dietary-note", json={"note": "Halal"})
    cancelled = await host.post(f"/v1/gatherings/{g['id']}/cancel")
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["address"] is None
    left = await owner_sql(
        "select (select count(*) from app.gathering_addresses where gathering_id = :g),"
        " (select count(*) from app.gathering_dietary_notes where gathering_id = :g)",
        {"g": g["id"]},
    )
    assert tuple(left[0]) == (0, 0)
    assert (await guest.put(f"/v1/gatherings/{g['id']}/rsvp", json={"rsvp": "going"})).status_code == 409
    await drain()
    assert any("cancelled" in n["summary"] for n in (await guest.get("/v1/notifications")).json()["items"])


async def test_neighbourhood_refuses_street_addresses_and_past_times(new_user) -> None:
    host, _ = await member(new_user)
    base = {"kind": "dinner", "title": "Dinner", "starts_at": "2030-06-01T22:00:00Z", "address": ADDRESS}
    bad = await host.post("/v1/gatherings", json={**base, "neighbourhood": "12 Queen St"})
    assert bad.status_code == 422 and bad.json()["code"] == "neighbourhood_too_precise"
    past = await host.post(
        "/v1/gatherings", json={**base, "neighbourhood": "Annex", "starts_at": "2020-01-01T00:00:00Z"}
    )
    assert past.status_code == 422


async def test_only_friends_can_be_invited_and_blocked_guests_lose_access(new_user) -> None:
    host, host_h = await member(new_user)
    friend, friend_h = await member(new_user)
    stranger, _ = await member(new_user)
    await friends_of(host_h, friend)
    refused = await host.post(
        "/v1/gatherings",
        json={
            "kind": "lunch",
            "title": "Lunch",
            "starts_at": "2030-06-01T17:00:00Z",
            "neighbourhood": "Annex",
            "address": ADDRESS,
            "invite_user_ids": [str(stranger.id)],
        },
    )
    assert refused.status_code == 422 and refused.json()["code"] == "not_a_friend"
    g = await plan(host, invite_user_ids=[str(friend.id)])
    await going(friend, g["id"])
    assert (await host.put(f"/v1/blocks/{friend_h}")).status_code == 204
    assert (await friend.get(f"/v1/gatherings/{g['id']}")).status_code == 404


async def test_gathering_chat_members_follow_acceptance(new_user, owner_sql) -> None:
    host, host_h = await member(new_user)
    a, _ = await member(new_user)
    b, _ = await member(new_user)
    await friends_of(host_h, a, b)
    g = await plan(host, guest_limit=1, invite_user_ids=[str(a.id), str(b.id)])
    assert g["conversation_id"] is None
    first = await going(a, g["id"])
    cid = first["conversation_id"]
    assert cid is not None
    assert (
        await a.post(f"/v1/chat/conversations/{cid}/messages", json={"body": "Bringing dal!"})
    ).status_code == 201
    waitlisted = await going(b, g["id"])
    assert waitlisted["conversation_id"] is None
    assert (await b.get(f"/v1/chat/conversations/{cid}/messages")).status_code == 404
    await a.delete(f"/v1/gatherings/{g['id']}/guests/{a.id}")
    assert (await b.get(f"/v1/gatherings/{g['id']}")).json()["my_guest"]["status"] == "accepted"
    assert (await b.get(f"/v1/chat/conversations/{cid}/messages")).status_code == 200
    assert (await a.post(f"/v1/chat/conversations/{cid}/messages", json={"body": "hi"})).status_code in (
        403,
        404,
    )
