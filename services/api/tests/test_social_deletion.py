"""Social deletion semantics: T39 (E12-T06; gap 15, D-096)."""

import json
from typing import Any

import pytest

from cookcircle_api.worker import drain
from tests.conftest import User
from tests.kitchen import join_household
from tests.social_helpers import (
    cook_event,
    follow,
    media,
    member,
    post,
    public_recipe,
    set_switches,
    with_profile,
)


@pytest.fixture(autouse=True)
async def community(owner_sql: Any, client: Any) -> Any:
    await set_switches(owner_sql, True)
    yield
    await set_switches(owner_sql, False)


async def delete_now(owner_sql: Any, user: User) -> None:
    assert (await user.post("/v1/me/deletion")).status_code == 202
    await owner_sql(
        "update app.privacy_requests set due_at = now() - interval '1 minute'"
        " where user_id = :u and kind = 'delete_account'",
        {"u": str(user.id)},
    )
    await owner_sql(
        "update app.jobs set available_at = now() where kind = 'privacy.delete_account' and payload->>'user_id' = :u",
        {"u": str(user.id)},
    )
    await drain()


async def test_t39_deleted_account_disappears_from_every_public_surface(new_user, owner_sql) -> None:
    # Ana shares a household with Cam; Ben is a follower elsewhere.
    cam: User = await new_user()
    ana: User = await new_user()
    await join_household(cam, ana)
    ana_h = await with_profile(ana, name="Ana Zzdeleted")
    cam_h = await with_profile(cam)
    ben, ben_h = await member(new_user)
    await follow(ana, ben_h)
    await follow(ben, ana_h)
    await follow(ben, cam_h)

    photo = await media(owner_sql, ana)
    ana_post = await post(ana, await cook_event(owner_sql, ana), caption="Ana zzcaption", media_ids=[photo])
    await ben.post(f"/v1/posts/{ana_post['id']}/comments", json={"body": "Nice one"})
    ben_post = await post(ben, await cook_event(owner_sql, ben))
    await ana.put(f"/v1/posts/{ben_post['id']}/reaction", json={})
    ana_comment = (
        await ana.post(f"/v1/posts/{ben_post['id']}/comments", json={"body": "Ana zzcomment"})
    ).json()
    await ben.post(
        f"/v1/posts/{ben_post['id']}/comments", json={"body": "Thanks!", "parent_id": ana_comment["id"]}
    )
    cam_post = await post(cam, await cook_event(owner_sql, cam), tag_user_ids=[str(ana.id)])
    await ana.post(f"/v1/posts/{cam_post['id']}/tag/accept")
    ana_recipe = await public_recipe(owner_sql, ana)
    remix = (await ben.post(f"/v1/ugc/recipes/{ana_recipe}/remix")).json()
    await ben.post("/v1/reports", json={"target_type": "post", "target_id": ana_post["id"], "reason": "spam"})
    await drain()
    before = (await ben.get(f"/v1/posts/{ben_post['id']}")).json()["counts"]
    assert before == {"reactions": 1, "comments": 2}
    assert [t["handle"] for t in (await ben.get(f"/v1/posts/{cam_post['id']}")).json()["tags"]] == [ana_h]

    await delete_now(owner_sql, ana)

    # Posts, profile, recipes: gone from every surface at once.
    assert (await ben.get(f"/v1/posts/{ana_post['id']}")).status_code == 404
    assert (await ben.get(f"/v1/profiles/{ana_h}")).status_code == 404
    assert (await ben.get(f"/v1/ugc/recipes/{ana_recipe}")).status_code == 404
    # Comments: tombstone keeps the thread; reactions and counters recalculated by the job.
    thread = (await ben.get(f"/v1/posts/{ben_post['id']}/comments")).json()
    assert thread[0]["deleted"] is True and thread[0]["display"] == "Deleted comment"
    assert thread[0]["author"] is None and thread[0]["body"] is None
    assert [r["body"] for r in thread[0]["replies"]] == ["Thanks!"]
    after = (await ben.get(f"/v1/posts/{ben_post['id']}")).json()["counts"]
    assert after == {"reactions": 0, "comments": 1}
    # Tags of them on others' posts are removed; remixes stay with "Original recipe removed".
    assert (await ben.get(f"/v1/posts/{cam_post['id']}")).json()["tags"] == []
    attribution = (await ben.get(f"/v1/ugc/recipes/{remix['id']}")).json()["remixed_from"]
    assert attribution["removed"] is True and attribution["label"] == "Original recipe removed"
    # Follows are gone in both directions.
    follows = await owner_sql(
        "select count(*) from app.follows where follower_id = :u or followee_id = :u", {"u": str(ana.id)}
    )
    assert follows[0][0] == 0
    # No public endpoint returns the handle, name, text or images.
    surfaces = [
        (await ben.get("/v1/feed")).json(),
        (await ben.get(f"/v1/posts/{ben_post['id']}")).json(),
        (await ben.get(f"/v1/posts/{ben_post['id']}/comments")).json(),
        (await ben.get(f"/v1/posts/{cam_post['id']}")).json(),
        (await ben.get(f"/v1/profiles/{cam_h}/posts")).json(),
        (await ben.post("/v1/community/search", json={"q": ana_h})).json(),
        (await ben.post("/v1/community/search", json={"q": "Zzdeleted"})).json(),
        (await ben.get("/v1/notifications")).json(),
        (await ben.get("/v1/feed/for-you")).json(),
        (await ben.get("/v1/me/follow-requests")).json(),
        (await ben.get(f"/v1/ugc/recipes/{remix['id']}")).json(),
    ]
    dumped = json.dumps(surfaces)
    for secret in (ana_h, "Zzdeleted", "zzcaption", "zzcomment", photo, str(ana.id)):
        assert secret not in dumped, secret
    # The handle is held so nobody can take over the identity right away.
    squatter: User = await new_user()
    grab = await squatter.post("/v1/me/public-profile", json={"handle": ana_h, "display_name": "Not Ana"})
    assert grab.status_code == 409
    # Moderation evidence is retained.
    evidence = await owner_sql(
        "select count(*) from app.moderation_cases where target_id = :t", {"t": ana_post["id"]}
    )
    assert evidence[0][0] == 1


async def test_purge_hard_deletes_after_30_days(new_user, owner_sql) -> None:
    from cookcircle_api.db import worker_session
    from cookcircle_api.social.jobs import purge_deleted

    author, _ = await member(new_user)
    p = await post(author, await cook_event(owner_sql, author))
    await author.delete(f"/v1/posts/{p['id']}")
    await owner_sql(
        "update app.public_activities set deleted_at = now() - interval '31 days' where id = :i",
        {"i": p["id"]},
    )
    async with worker_session() as session:
        await purge_deleted(session, {})
    assert (await owner_sql("select count(*) from app.public_activities where id = :i", {"i": p["id"]}))[0][
        0
    ] == 0
