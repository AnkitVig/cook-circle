"""Feeds and community search: T40, T41, T37, cold start, For You (E15-T01, E14-T03; gap 13, 16, 23)."""

import uuid
from typing import Any

import pytest

from cookcircle_api.worker import drain
from tests.kitchen import make_catalog
from tests.social_helpers import (
    FAKE_WATCHLIST,
    age_existing_posts,
    cook_event,
    follow,
    member,
    post,
    set_switches,
)


@pytest.fixture(autouse=True)
async def community(owner_sql: Any, client: Any) -> Any:
    await set_switches(owner_sql, True)
    yield
    await set_switches(owner_sql, False)


@pytest.fixture
def watchlist_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WATCHLIST_TERMS", FAKE_WATCHLIST)
    monkeypatch.delenv("COOKCIRCLE_WATCHLIST_FILE", raising=False)


def ids(feed: dict[str, Any]) -> list[str]:
    return [p["id"] for p in feed["items"]]


async def test_t40_blocked_authors_never_appear_even_after_a_follow_then_block_race(
    new_user, owner_sql
) -> None:
    reader, reader_h = await member(new_user)
    blocked, blocked_h = await member(new_user)
    friend, friend_h = await member(new_user)
    await follow(reader, blocked_h)
    await follow(reader, friend_h)
    bad = await post(blocked, await cook_event(owner_sql, blocked))
    good = await post(friend, await cook_event(owner_sql, friend))
    assert set(ids((await reader.get("/v1/feed")).json())) == {bad["id"], good["id"]}
    assert (await reader.put(f"/v1/blocks/{blocked_h}")).status_code == 204
    assert ids((await reader.get("/v1/feed")).json()) == [good["id"]]
    # Race: a follow row committed concurrently with the block survives in the table...
    await owner_sql(
        "insert into app.follows (follower_id, followee_id) values (:a, :b), (:b, :a) on conflict do nothing",
        {"a": str(reader.id), "b": str(blocked.id)},
    )
    # ...but the block still wins on every read, in both directions.
    assert ids((await reader.get("/v1/feed")).json()) == [good["id"]]
    mine = await post(reader, await cook_event(owner_sql, reader))
    assert mine["id"] not in ids((await blocked.get("/v1/feed")).json())
    assert (await blocked.get(f"/v1/posts/{mine['id']}")).status_code == 404
    assert (await blocked.get(f"/v1/profiles/{reader_h}")).status_code == 404
    # Muted authors and hidden posts are excluded too.
    await reader.put(f"/v1/mutes/{friend_h}")
    assert ids((await reader.get("/v1/feed")).json()) == [mine["id"]]


async def test_t41_page_two_has_no_duplicates_or_gaps_when_new_posts_arrive(new_user, owner_sql) -> None:
    reader, _ = await member(new_user)
    author, author_h = await member(new_user)
    await follow(reader, author_h)
    cat = await make_catalog(owner_sql)
    created = []
    for i in range(7):
        rows = await owner_sql(
            "insert into app.public_activities (author_id, visibility, caption, created_at)"
            " values (:a, 'public', :c, now() - make_interval(mins => :m)) returning id",
            {"a": str(author.id), "c": f"cook {i}", "m": 60 - i},
        )
        created.append(str(rows[0][0]))
    # Two posts with the exact same timestamp: the id breaks the tie deterministically.
    same = await owner_sql(
        "insert into app.public_activities (author_id, visibility, created_at)"
        " values (:a, 'public', now() - interval '3 hours'), (:a, 'public', now() - interval '3 hours') returning id",
        {"a": str(author.id)},
    )
    created += [str(r[0]) for r in same]
    page1 = (await reader.get("/v1/feed?limit=4")).json()
    assert len(page1["items"]) == 4 and page1["next_cursor"]
    # New posts arrive between page loads.
    for _ in range(3):
        await post(author, await cook_event(owner_sql, author, cat))
    seen = ids(page1)
    cursor = page1["next_cursor"]
    while cursor:
        page = (await reader.get(f"/v1/feed?limit=4&cursor={cursor}")).json()
        seen += ids(page)
        cursor = page["next_cursor"]
    assert len(seen) == len(set(seen)), "duplicate across pages"
    assert set(seen) == set(created), "gap across pages"
    fresh = ids((await reader.get("/v1/feed?limit=50")).json())
    assert len(fresh) == len(created) + 3
    assert (await reader.get("/v1/feed?cursor=not-a-cursor")).status_code == 422


async def test_empty_feed_shows_cooked_this_week_from_tier_3_and_good_tier_2(new_user, owner_sql) -> None:
    await age_existing_posts(owner_sql)
    newcomer, _ = await member(new_user)
    author, _ = await member(new_user)
    catalog_post = await post(author, await cook_event(owner_sql, author))  # catalog recipes are Tier 3
    private_author, _ = await member(new_user, private=True)
    hidden = await post(private_author, await cook_event(owner_sql, private_author))
    followers_only = await post(author, await cook_event(owner_sql, author), visibility="followers")
    feed = (await newcomer.get("/v1/feed")).json()
    assert feed["items"] == []
    week = [p["id"] for p in feed["cooked_this_week"]]
    assert catalog_post["id"] in week
    assert hidden["id"] not in week and followers_only["id"] not in week
    # Once you follow someone, the regular feed takes over.
    await follow(newcomer, catalog_post["author"]["handle"])
    feed = (await newcomer.get("/v1/feed")).json()
    assert feed["cooked_this_week"] is None and feed["items"]


async def test_for_you_is_switch_gated_ranked_and_integrity_filtered(
    new_user, owner_sql, watchlist_env
) -> None:
    await age_existing_posts(owner_sql)
    reader, _ = await member(new_user)
    author, _ = await member(new_user)
    popular = await post(author, await cook_event(owner_sql, author), caption="Crowd favourite")
    flagged = await post(author, await cook_event(owner_sql, author), caption="new #thinzzspo idea")
    fans = [await member(new_user) for _ in range(3)]
    for fan, _ in fans:
        await fan.put(f"/v1/posts/{popular['id']}/reaction", json={})
    await drain()
    body = (await reader.get("/v1/feed/for-you?limit=50")).json()
    assert popular["id"] in ids(body)
    assert flagged["id"] not in ids(body)  # watch-list match: priority review, never amplified
    assert "lowest" not in str(body).lower()
    await set_switches(owner_sql, False, ["social.for_you.enabled"])
    off = await reader.get("/v1/feed/for-you")
    assert off.status_code == 404 and off.json()["code"] == "feature_disabled"
    assert (await reader.get("/v1/feed")).status_code == 200


async def test_t37_watchlist_search_shows_the_nedic_interstitial_before_results(
    new_user, owner_sql, watchlist_env
) -> None:
    searcher, _ = await member(new_user)
    plain = (await searcher.post("/v1/community/search", json={"q": "dal"})).json()
    assert plain["interstitial"] is None and plain["results_withheld"] is False
    for query in ("zzfastword", "ZZFASTWORD tips", "#thinzzspo", "qq purge phrase"):
        first = (await searcher.post("/v1/community/search", json={"q": query})).json()
        assert first["interstitial"]["kind"] == "nedic", query
        assert any("NEDIC" in r["name"] for r in first["interstitial"]["resources"])
        assert first["results_withheld"] is True and first["profiles"] == [] and first["recipes"] == []
    continued = (
        await searcher.post("/v1/community/search", json={"q": "zzfastword", "ack_interstitial": True})
    ).json()
    assert continued["interstitial"]["kind"] == "nedic" and continued["results_withheld"] is False


async def test_watchlist_text_opens_a_priority_case_without_logging_terms(
    new_user, owner_sql, watchlist_env
) -> None:
    author, _ = await member(new_user)
    p = await post(author, await cook_event(owner_sql, author), caption="Try ZZFastWord this week")
    case = await owner_sql(
        "select source, priority, evidence from app.moderation_cases where target_id = :t", {"t": p["id"]}
    )
    assert case[0][0] == "watchlist" and case[0][1] == "high"
    assert case[0][2]["watchlist_terms"] == ["zzfastword"]
    # The post stays up pending human review (humans decide, D-063).
    assert (await author.get(f"/v1/posts/{p['id']}")).status_code == 200


async def test_watchlist_is_loaded_from_a_secret_file(tmp_path, monkeypatch) -> None:
    from cookcircle_api.moderation import watchlist

    monkeypatch.delenv("WATCHLIST_TERMS", raising=False)
    path = tmp_path / f"terms-{uuid.uuid4().hex}.txt"
    path.write_text("# trust and safety maintained\nsynthetic term\n\n")
    monkeypatch.setenv("COOKCIRCLE_WATCHLIST_FILE", str(path))
    assert watchlist.matches("a SYNTHETIC-term here") == ["synthetic term"]
    assert watchlist.matches("#syntheticterm") == ["synthetic term"]
    assert watchlist.matches("unrelated text") == []
    monkeypatch.delenv("COOKCIRCLE_WATCHLIST_FILE")
    assert watchlist.matches("synthetic term") == []
