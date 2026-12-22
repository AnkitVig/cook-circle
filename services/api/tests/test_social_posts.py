"""Posting cooks, reactions, comments and tags: T27, T28, T29, T36, FR-13 surfaces (E12-T03, E12-T04)."""

import json
from typing import Any

import pytest

from cookcircle_api.worker import drain
from tests.conftest import User
from tests.kitchen import join_household
from tests.social_helpers import (
    NUTRIENT_KEYS,
    PRIVATE_KEYS,
    cook_event,
    follow,
    keys_in,
    leaf_values,
    media,
    member,
    post,
    set_switches,
    with_profile,
)


@pytest.fixture(autouse=True)
async def community(owner_sql: Any, client: Any) -> Any:
    await set_switches(owner_sql, True)
    yield
    await set_switches(owner_sql, False)


async def public_views(viewer: User, author_handle: str, post_id: str) -> list[Any]:
    """Every public surface a post can appear on, as seen by `viewer`."""
    return [
        (await viewer.get(f"/v1/posts/{post_id}")).json(),
        (await viewer.get("/v1/feed")).json(),
        (await viewer.get(f"/v1/profiles/{author_handle}")).json(),
        (await viewer.get(f"/v1/profiles/{author_handle}/posts")).json(),
        (await viewer.get(f"/v1/posts/{post_id}/comments")).json(),
        (await viewer.post("/v1/community/search", json={"q": author_handle[:6]})).json(),
        (await viewer.get("/v1/feed/for-you")).json(),
    ]


async def test_t27_no_nutrient_fields_anywhere_unless_the_author_opts_in(new_user, owner_sql) -> None:
    author, author_h = await member(new_user)
    viewer, _ = await member(new_user)
    await follow(viewer, author_h)
    hidden = await post(author, await cook_event(owner_sql, author), caption="Sunday saag")
    await viewer.post(f"/v1/posts/{hidden['id']}/comments", json={"body": "Looks great"})
    for body in await public_views(viewer, author_h, hidden["id"]):
        assert not (keys_in(body) & NUTRIENT_KEYS), body
    assert "macros" not in hidden
    stored = await owner_sql(
        "select macro_snapshot from app.public_activities where id = :i", {"i": hidden["id"]}
    )
    assert stored[0][0] is None

    shown = await post(author, await cook_event(owner_sql, author), show_macros=True)
    macros = (await viewer.get(f"/v1/posts/{shown['id']}")).json()["macros"]
    # The recipe's per-serving estimate (display values), labelled as such; never intake.
    assert macros["basis"] == "per_serving_recipe_estimate"
    assert macros["energy_kcal"] == "510" and macros["protein_g"] == "28"
    # Turning it off removes the numbers everywhere.
    await author.patch(f"/v1/posts/{shown['id']}", json={"show_macros": False})
    assert "macros" not in (await viewer.get(f"/v1/posts/{shown['id']}")).json()


async def test_t28_removed_member_cannot_post_the_households_cooks(new_user, owner_sql) -> None:
    owner: User = await new_user()
    cook_member: User = await new_user()
    await join_household(owner, cook_member)
    await with_profile(owner)
    await with_profile(cook_member)
    cook_id = await cook_event(owner_sql, cook_member)
    assert (await owner.delete(f"/v1/household/members/{cook_member.id}")).status_code == 204
    response = await cook_member.post("/v1/posts", json={"cook_event_id": cook_id, "visibility": "public"})
    assert response.status_code == 403, response.text
    # An outsider gets the same refusal for someone else's cook, and the owner can still post it.
    outsider, _ = await member(new_user)
    assert (await outsider.post("/v1/posts", json={"cook_event_id": cook_id})).status_code == 403
    assert (await owner.post("/v1/posts", json={"cook_event_id": cook_id})).status_code == 201


async def test_t29_tags_need_acceptance_and_vanish_when_declined_or_member_leaves(
    new_user, owner_sql
) -> None:
    owner: User = await new_user()
    partner: User = await new_user()
    await join_household(owner, partner)
    owner_h = await with_profile(owner)
    partner_h = await with_profile(partner)
    viewer, _ = await member(new_user)

    tagged = await post(owner, await cook_event(owner_sql, owner), tag_user_ids=[str(partner.id)])
    assert tagged["tags"] == []  # pending: invisible until accepted
    pending = (await partner.get("/v1/me/tag-requests")).json()
    assert [p["post_id"] for p in pending] == [tagged["id"]]
    assert (await partner.post(f"/v1/posts/{tagged['id']}/tag/accept")).status_code == 204
    seen = (await viewer.get(f"/v1/posts/{tagged['id']}")).json()
    assert [t["handle"] for t in seen["tags"]] == [partner_h]
    assert (await partner.post(f"/v1/posts/{tagged['id']}/tag/decline")).status_code == 204
    for who in (viewer, owner, partner):
        assert (await who.get(f"/v1/posts/{tagged['id']}")).json()["tags"] == []

    second = await post(owner, await cook_event(owner_sql, owner), tag_user_ids=[str(partner.id)])
    await partner.post(f"/v1/posts/{second['id']}/tag/accept")
    assert (await viewer.get(f"/v1/posts/{second['id']}")).json()["tags"] != []
    assert (await partner.post("/v1/household/leave")).status_code == 204
    assert (await viewer.get(f"/v1/posts/{second['id']}")).json()["tags"] == []  # read-time filter
    await drain()
    left = await owner_sql(
        "select count(*) from app.activity_tags where activity_id = :a", {"a": second["id"]}
    )
    assert left[0][0] == 0  # removed by the worker from `household.member_left`
    # Only household members can be tagged.
    stranger, _ = await member(new_user)
    bad = await owner.post(
        "/v1/posts",
        json={"cook_event_id": await cook_event(owner_sql, owner), "tag_user_ids": [str(stranger.id)]},
    )
    assert bad.status_code == 422 and bad.json()["code"] == "invalid_tag"
    assert owner_h


async def test_t36_public_surfaces_never_return_intake_targets_or_weight(new_user, owner_sql) -> None:
    author, author_h = await member(new_user)
    viewer, _ = await member(new_user)
    await follow(viewer, author_h)
    assert (
        await author.put("/v1/me/targets", json={"mode": "custom", "kcal": 1789, "protein_g": 123})
    ).status_code == 200
    logged = await author.post("/v1/intake", json={"kind": "manual", "label": "Secret snack", "kcal": 777})
    assert logged.status_code == 201, logged.text
    p = await post(author, await cook_event(owner_sql, author), caption="Dinner")
    await author.post(f"/v1/posts/{p['id']}/comments", json={"body": "Thanks all"})
    bodies = await public_views(viewer, author_h, p["id"])
    bodies.append((await viewer.get("/v1/notifications")).json())
    for body in bodies:
        assert not (keys_in(body) & PRIVATE_KEYS), body
        assert "Secret snack" not in json.dumps(body)
        leaked = {str(v) for v in leaf_values(body)} & {"1789", "1789.0", "777", "777.0", "123", "123.0"}
        assert not leaked, (leaked, body)


async def test_media_must_be_your_own_published_photos(new_user, owner_sql) -> None:
    author, _ = await member(new_user)
    other, _ = await member(new_user)
    cook_id = await cook_event(owner_sql, author)
    for media_id in (await media(owner_sql, author, "pending"), await media(owner_sql, other)):
        response = await author.post("/v1/posts", json={"cook_event_id": cook_id, "media_ids": [media_id]})
        assert response.status_code == 422 and response.json()["code"] == "invalid_media"
    good = await media(owner_sql, author)
    created = await post(author, cook_id, media_ids=[good])
    assert [m["id"] for m in created["media"]] == [good]


async def test_one_reaction_per_person_and_counters_come_from_the_worker(new_user, owner_sql) -> None:
    author, author_h = await member(new_user)
    fans = [await member(new_user) for _ in range(3)]
    p = await post(author, await cook_event(owner_sql, author))
    for fan, _ in fans:
        assert (await fan.put(f"/v1/posts/{p['id']}/reaction", json={"kind": "yum"})).status_code == 204
        assert (await fan.put(f"/v1/posts/{p['id']}/reaction", json={"kind": "like"})).status_code == 204
    # Never updated in the request transaction.
    assert (await author.get(f"/v1/posts/{p['id']}")).json()["counts"]["reactions"] == 0
    await drain()
    seen = (await fans[0][0].get(f"/v1/posts/{p['id']}")).json()
    assert seen["counts"]["reactions"] == 3 and seen["my_reaction"] == "like"
    await fans[0][0].delete(f"/v1/posts/{p['id']}/reaction")
    await drain()
    assert (await author.get(f"/v1/posts/{p['id']}")).json()["counts"]["reactions"] == 2
    assert author_h


async def test_comments_thread_one_level_and_deletion_leaves_a_tombstone(new_user, owner_sql) -> None:
    author, _ = await member(new_user)
    alice, _ = await member(new_user)
    bob, _ = await member(new_user)
    p = await post(author, await cook_event(owner_sql, author))
    top = (await alice.post(f"/v1/posts/{p['id']}/comments", json={"body": "How long did it simmer?"})).json()
    reply = await bob.post(
        f"/v1/posts/{p['id']}/comments", json={"body": "About 20 min", "parent_id": top["id"]}
    )
    assert reply.status_code == 201
    nested = await alice.post(
        f"/v1/posts/{p['id']}/comments", json={"body": "Too deep", "parent_id": reply.json()["id"]}
    )
    assert nested.status_code == 422 and nested.json()["code"] == "invalid_parent"
    too_long = await alice.post(f"/v1/posts/{p['id']}/comments", json={"body": "x" * 1001})
    assert too_long.status_code == 422
    assert (await alice.delete(f"/v1/comments/{top['id']}")).status_code == 204
    thread = (await bob.get(f"/v1/posts/{p['id']}/comments")).json()
    assert thread[0]["deleted"] is True and thread[0]["display"] == "Deleted comment"
    assert thread[0]["body"] is None and thread[0]["author"] is None
    assert [r["body"] for r in thread[0]["replies"]] == ["About 20 min"]
    await drain()
    assert (await author.get(f"/v1/posts/{p['id']}")).json()["counts"]["comments"] == 1


async def test_report_block_and_mute_work_on_every_surface(new_user, owner_sql) -> None:
    """FR-13 / Apple 1.2: every user-generated surface can be reported, and its author blocked
    or muted from it."""
    author, author_h = await member(new_user)
    viewer, _ = await member(new_user)
    await follow(viewer, author_h)
    p = await post(author, await cook_event(owner_sql, author), caption="Spicy")
    comment = (await author.post(f"/v1/posts/{p['id']}/comments", json={"body": "Recipe soon"})).json()
    profile = (await viewer.get(f"/v1/profiles/{author_h}")).json()
    recipe = await author.post(
        "/v1/ugc/recipes",
        json={"title": "Weeknight dal", "steps": ["Simmer"], "yield_servings": 2, "time_minutes": 30},
    )
    recipe_id = recipe.json()["id"]
    await author.put(f"/v1/ugc/recipes/{recipe_id}/tier", json={"tier": 1})
    surfaces = {
        "post": (p["id"], p["author"]["handle"]),
        "comment": (comment["id"], comment["author"]["handle"]),
        "profile": (profile["id"], profile["handle"]),
        "recipe": (recipe_id, (await viewer.get(f"/v1/ugc/recipes/{recipe_id}")).json()["author"]["handle"]),
    }
    for target_type, (target_id, shown_handle) in surfaces.items():
        assert shown_handle == author_h  # the author is identifiable, so block/mute is one tap away
        report = await viewer.post(
            "/v1/reports", json={"target_type": target_type, "target_id": target_id, "reason": "spam"}
        )
        assert report.status_code == 201, (target_type, report.text)
    cases = await owner_sql(
        "select target_type from app.moderation_cases where target_owner_id = :u", {"u": str(author.id)}
    )
    assert {c[0] for c in cases} == set(surfaces)
    assert (await viewer.put(f"/v1/mutes/{author_h}")).status_code == 204
    assert (await viewer.get("/v1/feed")).json()["items"] == []
    assert (await viewer.put(f"/v1/blocks/{author_h}")).status_code == 204
    assert (await viewer.get(f"/v1/posts/{p['id']}")).status_code == 404
    assert (await viewer.get(f"/v1/ugc/recipes/{recipe_id}")).status_code == 404
    assert (await viewer.get(f"/v1/profiles/{author_h}")).json()["posts_visible"] is False
    # The blocked author no longer sees the blocker's comments either.
    viewer_post = await post(viewer, await cook_event(owner_sql, viewer))
    assert (await author.get(f"/v1/posts/{viewer_post['id']}")).status_code == 404


async def test_posting_requires_attestation_when_enforced(new_user, owner_sql, monkeypatch) -> None:
    from cookcircle_api.settings import get_settings

    author, _ = await member(new_user)
    cook_id = await cook_event(owner_sql, author)
    monkeypatch.setenv("ATTESTATION_ENFORCE", "true")
    get_settings.cache_clear()
    try:
        refused = await author.post("/v1/posts", json={"cook_event_id": cook_id})
        assert refused.status_code == 403 and refused.json()["code"] == "attestation_required"
    finally:
        monkeypatch.delenv("ATTESTATION_ENFORCE")
        get_settings.cache_clear()
    created = await post(author, cook_id)
    commenter, _ = await member(new_user)
    monkeypatch.setenv("ATTESTATION_ENFORCE", "true")
    get_settings.cache_clear()
    try:
        refused = await commenter.post(f"/v1/posts/{created['id']}/comments", json={"body": "Nice"})
        assert refused.status_code == 403 and refused.json()["code"] == "attestation_required"
    finally:
        monkeypatch.delenv("ATTESTATION_ENFORCE")
        get_settings.cache_clear()


async def test_post_visibility_and_deletion_apply_immediately(new_user, owner_sql) -> None:
    author, author_h = await member(new_user)
    stranger, _ = await member(new_user)
    p = await post(author, await cook_event(owner_sql, author))
    assert (await stranger.get(f"/v1/posts/{p['id']}")).status_code == 200
    await author.patch(f"/v1/posts/{p['id']}", json={"visibility": "followers"})
    assert (await stranger.get(f"/v1/posts/{p['id']}")).status_code == 404
    await follow(stranger, author_h)
    assert (await stranger.get(f"/v1/posts/{p['id']}")).status_code == 200
    assert (await author.delete(f"/v1/posts/{p['id']}")).status_code == 204
    assert (await stranger.get(f"/v1/posts/{p['id']}")).status_code == 404
    assert (await author.get(f"/v1/posts/{p['id']}")).status_code == 404
    assert (await stranger.put(f"/v1/posts/{p['id']}/reaction", json={})).status_code == 404


async def test_food_update_is_opt_in_and_does_not_project_private_intake(new_user) -> None:
    author, handle = await member(new_user)
    follower, _ = await member(new_user)
    outsider, _ = await member(new_user)
    await follow(follower, handle)
    assert (
        await author.post("/v1/intake", json={"kind": "manual", "label": "Private fixture", "kcal": 777})
    ).status_code == 201

    payload = {"cook_event_id": None, "caption": "  Picked up noodles with friends  "}
    for changed in ({"visibility": "public"}, {"show_macros": True}, {"caption": "   "}):
        assert (await author.post("/v1/posts", json={**payload, **changed})).status_code == 422

    result = await author.post("/v1/posts", json=payload)
    assert result.status_code == 201, result.text
    item = result.json()
    post_id = item["id"]
    assert item["is_food_update"] is True
    assert item["visibility"] == "followers"
    assert item["caption"] == "Picked up noodles with friends"
    assert item["recipe"] is None and item["tags"] == []
    assert "macros" not in item
    assert (await outsider.get(f"/v1/posts/{post_id}")).status_code == 404
    assert (await follower.get(f"/v1/posts/{post_id}")).status_code == 200
    feed = (await follower.get("/v1/feed")).json()
    assert any(post["id"] == post_id for post in feed["items"])
    assert "Private fixture" not in str(feed)
    assert all(str(value) != "777" for value in leaf_values(feed))
    for changed in ({"visibility": "public"}, {"show_macros": True}, {"caption": None}):
        assert (await author.patch(f"/v1/posts/{post_id}", json=changed)).status_code == 422
    edited = await author.patch(f"/v1/posts/{post_id}", json={"caption": "New caption"})
    assert edited.json()["caption"] == "New caption"
    assert (await author.delete(f"/v1/posts/{post_id}")).status_code == 204
    assert (await follower.get(f"/v1/posts/{post_id}")).status_code == 404
