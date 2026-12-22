"""Share kinds and audience (spec 020 US1): T53, T54, T55, expiry and frozen identity fields."""

from typing import Any

import pytest

from tests.conftest import User
from tests.social_helpers import (
    PRIVATE_KEYS,
    follow,
    keys_in,
    leaf_values,
    media,
    member,
    set_switches,
)

CIRCLE_SWITCHES = ("social.circles.enabled",)


@pytest.fixture(autouse=True)
async def community(owner_sql: Any, client: Any) -> Any:
    await set_switches(owner_sql, True)
    await set_switches(owner_sql, True, CIRCLE_SWITCHES)
    yield
    await set_switches(owner_sql, False)
    await set_switches(owner_sql, False, CIRCLE_SWITCHES)


async def share(user: User, **body: Any) -> Any:
    return await user.post("/v1/posts", json={"cook_event_id": None, **body})


async def make_circle(owner: User, *members: User) -> str:
    created = await owner.post("/v1/circles", json={"name": "Sunday Potluck Crew"})
    assert created.status_code == 201, created.text
    cid = created.json()["id"]
    for m in members:
        link = (await owner.post(f"/v1/circles/{cid}/links")).json()
        joined = await m.post("/v1/invites/redeem", json={"token": link["token"]})
        assert joined.status_code == 200, joined.text
    return str(cid)


async def test_t53_cards_show_only_confirmed_dishes_and_expire_unless_kept(new_user, owner_sql) -> None:
    author, author_h = await member(new_user)
    friend, _ = await member(new_user)
    await follow(friend, author_h)

    # The suggestion is built on the device; nothing exists on the server until Share.
    assert (await friend.get("/v1/feed")).json()["items"] == []

    tonight = await share(
        author,
        kind="cooking_tonight",
        caption="Cooking tonight",
        dishes=[{"label": "Dal tadka"}, {"label": "Jeera rice"}],
    )
    assert tonight.status_code == 201, tonight.text
    card = tonight.json()
    assert [d["label"] for d in card["dishes"]] == ["Dal tadka", "Jeera rice"]
    assert card["kind"] == "cooking_tonight" and card["expires_at"] is not None

    kept = await share(author, kind="cooking_week", dishes=[{"label": "Chana masala"}], keep_on_profile=True)
    assert kept.json()["expires_at"] is None

    seen = (await friend.get("/v1/feed")).json()["items"]
    assert {p["id"] for p in seen} == {card["id"], kept.json()["id"]}
    assert "Paneer" not in str(seen)  # a removed suggestion never reaches the server

    # 25 hours later the tonight card is gone for everyone else, everywhere; the kept one stays.
    await owner_sql(
        "update app.public_activities set expires_at = now() - interval '1 hour' where id = :i",
        {"i": card["id"]},
    )
    assert (await friend.get(f"/v1/posts/{card['id']}")).status_code == 404
    assert card["id"] not in str((await friend.get("/v1/feed")).json())
    assert card["id"] not in str((await friend.get(f"/v1/profiles/{author_h}/posts")).json())
    assert (await friend.get(f"/v1/posts/{kept.json()['id']}")).status_code == 200

    for bad in (
        {"kind": "cooking_tonight", "dishes": []},
        {"kind": "cooking_tonight", "dishes": [{"label": "x"}] * 13},
        {"kind": "photo", "dishes": [{"label": "Dal"}]},
        {"kind": "cooking_week", "dishes": [{"label": "Dal"}], "show_macros": True},
    ):
        assert (await share(author, **bad)).status_code == 422, bad


async def test_t54_default_audience_is_followers_and_circle_posts_are_members_only(new_user) -> None:
    author, author_h = await member(new_user)
    insider, _ = await member(new_user)
    follower, _ = await member(new_user)
    outsider, _ = await member(new_user)
    await follow(follower, author_h)
    cid = await make_circle(author, insider)

    plain = (await share(author, kind="cooking_tonight", dishes=[{"label": "Soup"}])).json()
    assert plain["visibility"] == "followers"
    assert (await follower.get(f"/v1/posts/{plain['id']}")).status_code == 200
    assert (await outsider.get(f"/v1/posts/{plain['id']}")).status_code == 404

    in_circle = await share(
        author, kind="cooking_week", dishes=[{"label": "Biryani"}], visibility="circle", circle_id=cid
    )
    assert in_circle.status_code == 201, in_circle.text
    post_id = in_circle.json()["id"]
    assert in_circle.json()["circle"]["name"] == "Sunday Potluck Crew"
    assert (await insider.get(f"/v1/posts/{post_id}")).status_code == 200
    # A follower who isn't a member can't read it, and it stays out of the following feed.
    assert (await follower.get(f"/v1/posts/{post_id}")).status_code == 404
    assert post_id not in str((await follower.get("/v1/feed")).json())
    assert post_id not in str((await insider.get("/v1/feed")).json())
    assert post_id in str((await insider.get(f"/v1/circles/{cid}/feed")).json())
    assert (await follower.get(f"/v1/circles/{cid}/feed")).status_code == 404

    # Non-members can't post into a circle; a circle audience needs a circle id.
    refused = await share(
        outsider, kind="cooking_tonight", dishes=[{"label": "x"}], visibility="circle", circle_id=cid
    )
    assert refused.status_code == 403
    assert (
        await share(author, kind="cooking_tonight", dishes=[{"label": "x"}], visibility="circle")
    ).status_code == 422


async def test_t55_new_post_kinds_never_carry_private_data(new_user, owner_sql) -> None:
    author, author_h = await member(new_user)
    viewer, _ = await member(new_user)
    await follow(viewer, author_h)
    assert (
        await author.post("/v1/intake", json={"kind": "manual", "label": "Private fixture", "kcal": 913})
    ).status_code == 201
    photo_id = await media(owner_sql, author)
    photo = await share(author, kind="photo", caption="Made it!", media_ids=[photo_id], visibility="public")
    assert photo.status_code == 201, photo.text
    await share(author, kind="cooking_tonight", dishes=[{"label": "Pasta"}])
    for body in (
        (await viewer.get("/v1/feed")).json(),
        (await viewer.get(f"/v1/posts/{photo.json()['id']}")).json(),
        (await viewer.get(f"/v1/profiles/{author_h}/posts")).json(),
    ):
        assert not (keys_in(body) & PRIVATE_KEYS), body
        assert "Private fixture" not in str(body)
        assert all(str(v) != "913" for v in leaf_values(body))
        assert "household" not in str(body).lower()
    stored = await owner_sql(
        "select household_id, cook_event_id, macro_snapshot from app.public_activities where id = :i",
        {"i": photo.json()["id"]},
    )
    assert tuple(stored[0]) == (None, None, None)


async def test_photo_needs_a_published_photo_and_food_updates_stay_followers_only(
    new_user, owner_sql
) -> None:
    author, _ = await member(new_user)
    assert (await share(author, kind="photo", caption="no photo")).status_code == 422
    pending = await media(owner_sql, author, scan_state="pending")
    assert (await share(author, kind="photo", media_ids=[pending])).status_code == 422
    public_update = await share(author, kind="food_update", caption="hello", visibility="public")
    assert public_update.status_code == 422


async def test_kind_and_audience_are_frozen_after_posting(new_user, owner_sql) -> None:
    author, _ = await member(new_user)
    cid = await make_circle(author)
    p = (await share(author, kind="cooking_tonight", dishes=[{"label": "Tacos"}])).json()
    assert (await author.patch(f"/v1/posts/{p['id']}", json={"visibility": "circle"})).status_code == 422
    assert (await author.patch(f"/v1/posts/{p['id']}", json={"show_macros": True})).status_code == 422
    assert (await author.patch(f"/v1/posts/{p['id']}", json={"visibility": "public"})).status_code == 200
    # The database refuses identity changes even outside the API (defence in depth).
    with pytest.raises(Exception, match="not allowed"):
        await owner_sql(
            "with me as (select set_config('app.user_id', :u, true) as v)"
            " update app.public_activities set kind = 'photo', circle_id = :c, visibility = 'circle'"
            " where id = :i and exists (select 1 from me)",
            {"u": str(author.id), "c": cid, "i": p["id"]},
        )
