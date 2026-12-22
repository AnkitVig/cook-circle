"""Following feed, "For you" and community search (E15-T01; gap 16, gap 23, gap 13; D-056, D-062).

Following feed: fan-out on read over followed authors (and yourself), keyset-paginated on
`(created_at, id)` so a page never repeats or skips a post when new ones arrive (T41). Blocked
authors (either direction, including after a follow-then-block race), muted authors, hidden,
held and deleted posts are excluded (T40). Private accounts appear only to their followers.

An empty following feed gets a "Cooked this week" section from Tier 3 recipes and high-quality
Tier 2 community recipes, never an empty tab (gap 23).

"For you" is ranked and stays off behind `social.for_you.enabled` (D-056). It applies the same
integrity filters plus the diet-safety watch list. No surface sorts by calories (gap 13).
"""

import math
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.catalog.service import normalize_query
from cookcircle_api.common.switches import is_enabled
from cookcircle_api.moderation import watchlist
from cookcircle_api.social import schemas as s
from cookcircle_api.social.common import UGC, ForYouOn, SocialOn, decode_cursor, encode_cursor
from cookcircle_api.social.service import load_posts

router = APIRouter(prefix="/v1", tags=["feed"], dependencies=[SocialOn])

FOLLOWING_SQL = """
select a.id, a.created_at from app.public_activities a
join app.public_profiles p on p.user_id = a.author_id
where a.status = 'active' and a.visibility <> 'circle'
  and (a.expires_at is null or a.expires_at > now())
  and (a.author_id = :me or exists (select 1 from app.follows f where f.follower_id = :me and f.followee_id = a.author_id))
  and not exists (select 1 from app.mutes m where m.muter_id = :me and m.muted_id = a.author_id)
  and not app.is_blocked_between(a.author_id, :me)
  and not app.is_content_held('post', a.id)
  and (cast(:c_at as timestamptz) is null or (a.created_at, a.id) < (cast(:c_at as timestamptz), cast(:c_id as uuid)))
order by a.created_at desc, a.id desc
limit :n
"""

# Public posts from public accounts in the last 7 days whose recipe is Tier 3, or Tier 2 with
# complete nutrition and at least three reactions ("high quality", D-174).
COOKED_THIS_WEEK_SQL = """
select a.id from app.public_activities a
join app.public_profiles p on p.user_id = a.author_id and not p.is_private
join app.recipe_versions v on v.id = a.recipe_version_id
join app.recipes r on r.id = v.recipe_id
left join app.activity_counters c on c.activity_id = a.id
left join app.ugc_recipe_state us on us.recipe_id = r.id
where a.status = 'active' and a.visibility = 'public' and a.created_at > now() - interval '7 days'
  and a.author_id <> :me
  and not exists (select 1 from app.mutes m where m.muter_id = :me and m.muted_id = a.author_id)
  and not app.is_blocked_between(a.author_id, :me)
  and not app.is_content_held('post', a.id)
  and not app.is_integrity_flagged(a.author_id, a.id)
  and r.status = 'published'
  and (r.trust_tier = 3 or (r.trust_tier = 2 and us.nutrition_status = 'complete' and coalesce(c.reactions, 0) >= 3))
order by coalesce(c.reactions, 0) + 2 * coalesce(c.comments, 0) desc, a.created_at desc, a.id desc
limit :n
"""

FOR_YOU_SQL = """
select a.id, a.author_id, a.caption, a.created_at, coalesce(c.reactions, 0) as reactions,
       coalesce(c.comments, 0) as comments, v.cuisine,
       exists (select 1 from app.follows f where f.follower_id = :me and f.followee_id = a.author_id) as followed
from app.public_activities a
join app.public_profiles p on p.user_id = a.author_id and not p.is_private
left join app.activity_counters c on c.activity_id = a.id
left join app.recipe_versions v on v.id = a.recipe_version_id
where a.status = 'active' and a.visibility = 'public' and a.created_at > now() - interval '14 days'
  and (a.expires_at is null or a.expires_at > now())
  and a.author_id <> :me
  and not exists (select 1 from app.mutes m where m.muter_id = :me and m.muted_id = a.author_id)
  and not app.is_blocked_between(a.author_id, :me)
  and not app.is_content_held('post', a.id)
  and not app.is_integrity_flagged(a.author_id, a.id)
order by a.created_at desc, a.id desc
limit 500
"""


@router.get("/feed", operation_id="getFeed")
async def following_feed(
    ctx: CtxDep,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> s.FeedOut:
    c_at, c_id = decode_cursor(cursor)
    rows = (
        await ctx.session.execute(
            text(FOLLOWING_SQL), {"me": ctx.user_id, "c_at": c_at, "c_id": c_id, "n": limit + 1}
        )
    ).all()
    page = rows[:limit]
    items = await load_posts(ctx.session, ctx.user_id, [r.id for r in page])
    nxt = encode_cursor(page[-1].created_at, page[-1].id) if len(rows) > limit else None
    cooked = None
    if cursor is None and not any(not p.is_mine for p in items):
        ids = (
            (await ctx.session.execute(text(COOKED_THIS_WEEK_SQL), {"me": ctx.user_id, "n": 10}))
            .scalars()
            .all()
        )
        cooked = await load_posts(ctx.session, ctx.user_id, list(ids))
    return s.FeedOut(items=items, next_cursor=nxt, cooked_this_week=cooked)


def _for_you_score(row: Any, taste: dict[str, float], now: datetime) -> float:
    """Recency, engagement and cuisine affinity, squashed to comparable ranges (D-056)."""
    hours = max(0.0, (now - row.created_at).total_seconds() / 3600)
    recency = 1 / (1 + hours / 24)
    engagement = 1 - math.exp(-(math.log1p(row.reactions) + 1.5 * math.log1p(row.comments)) / 3)
    affinity = taste.get(row.cuisine or "", 0.0)
    affinity = affinity / (1 + abs(affinity))
    bonus = 0.1 if row.followed else 0.0
    return float(0.45 * recency + 0.3 * engagement + 0.15 * max(affinity, 0.0) + bonus)


@router.get("/feed/for-you", operation_id="getForYouFeed", dependencies=[ForYouOn])
async def for_you_feed(ctx: CtxDep, limit: Annotated[int, Query(ge=1, le=50)] = 20) -> s.FeedOut:
    rows = (await ctx.session.execute(text(FOR_YOU_SQL), {"me": ctx.user_id})).all()
    taste = {
        r.key: float(r.weight)
        for r in (
            await ctx.session.execute(
                text(
                    "select key, weight from app.taste_profiles where household_id = :h and dimension = 'cuisine'"
                ),
                {"h": ctx.household_id},
            )
        ).all()
    }
    now = datetime.now(UTC)
    safe = [r for r in rows if not watchlist.matches(r.caption)]
    ranked = sorted(safe, key=lambda r: (-_for_you_score(r, taste, now), r.id))
    picked: list[uuid.UUID] = []
    per_author: dict[uuid.UUID, int] = {}
    for r in ranked:
        if per_author.get(r.author_id, 0) >= 2:
            continue  # diversity: at most two posts per author per page
        per_author[r.author_id] = per_author.get(r.author_id, 0) + 1
        picked.append(r.id)
        if len(picked) >= limit:
            break
    return s.FeedOut(items=await load_posts(ctx.session, ctx.user_id, picked), next_cursor=None)


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


class SearchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    q: str = Field(min_length=2, max_length=80)
    ack_interstitial: bool = False


@router.post("/community/search", operation_id="searchCommunity")
async def search_community(ctx: CtxDep, body: SearchIn) -> s.SearchOut:
    """Profiles and community recipes. A watch-list query gets the NEDIC interstitial first; its
    results are withheld until the person chooses to continue, and are filtered (T37).

    POST, not GET: search terms can be sensitive and must never land in URL access logs."""
    q, ack_interstitial = body.q, body.ack_interstitial
    flagged = bool(watchlist.matches(q))
    interstitial = watchlist.NEDIC_INTERSTITIAL if flagged else None
    if flagged and not ack_interstitial:
        return s.SearchOut(interstitial=interstitial, results_withheld=True, profiles=[], recipes=[])
    pattern = _like(normalize_query(q))
    profiles = (
        await ctx.session.execute(
            text(
                "select p.user_id, p.handle::text as handle, p.display_name, p.bio, p.avatar_media_id,"
                " p.verified_kind, p.is_private from app.public_profiles p"
                " where (p.handle::text like :q escape '\\' or lower(p.display_name) like :q escape '\\')"
                " and not app.is_blocked_between(p.user_id, :me)"
                " order by (p.handle::text = :exact) desc, p.handle limit 20"
            ),
            {"q": pattern, "exact": normalize_query(q), "me": ctx.user_id},
        )
    ).all()
    recipes: list[s.RecipeRef] = []
    if await is_enabled(ctx.session, UGC):
        rows = (
            await ctx.session.execute(
                text(
                    "select r.id, v.title, v.emoji, v.summary from app.recipes r"
                    " join app.recipe_versions v on v.id = r.current_version_id"
                    " where r.owner_type = 'user' and r.status = 'published' and r.trust_tier >= 2"
                    " and lower(v.title) like :q escape '\\' order by r.published_at desc, r.id limit 20"
                ),
                {"q": pattern},
            )
        ).all()
        recipes = [
            s.RecipeRef(recipe_id=r.id, title=r.title, emoji=r.emoji, community=True)
            for r in rows
            if not watchlist.matches(r.title, r.summary)
        ]
    return s.SearchOut(
        interstitial=interstitial,
        results_withheld=False,
        profiles=[
            s.ProfileCard(
                handle=p.handle,
                display_name=p.display_name,
                avatar_media_id=p.avatar_media_id,
                verified_kind=p.verified_kind,
                is_private=p.is_private,
            )
            for p in profiles
            if not watchlist.matches(p.handle, p.display_name, p.bio)
        ],
        recipes=recipes,
    )
