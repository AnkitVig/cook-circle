"""Worker handlers for recommendations: stats, similarity, cook signals (D-055)."""

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.recommendations.taste import apply_taste_updates

Handler = Callable[[AsyncSession, dict[str, Any]], Awaitable[None]]

# Consent is the latest event per user; only `personalization` grants feed shared aggregates.
CONSENTING = """
consenting as (
  select user_id from (
    select distinct on (user_id) user_id, granted from app.consent_events
    where purpose = 'personalization' order by user_id, recorded_at desc
  ) c where granted
)
"""


async def refresh_recipe_stats(session: AsyncSession, payload: dict[str, Any]) -> None:
    """Popularity and 7-day trending per country, from consenting households only."""
    await session.execute(text("delete from app.recipe_stats"))
    await session.execute(
        text(
            f"""
with {CONSENTING},
imp as (
  select i.recipe_id, p.country, count(*) as n from app.recommendation_impressions i
  join consenting c on c.user_id = i.user_id join app.profiles p on p.id = i.user_id
  where i.shown_at > now() - interval '90 days' group by 1, 2
),
fb as (
  select f.recipe_id, p.country,
    count(*) filter (where f.action = 'open') as opens,
    count(*) filter (where f.action = 'save') as saves
  from app.recommendation_feedback f join consenting c on c.user_id = f.user_id
  join app.profiles p on p.id = f.user_id
  where f.created_at > now() - interval '90 days' group by 1, 2
),
ck as (
  select v.recipe_id, p.country, count(*) as cooks from app.cook_events e
  join app.recipe_versions v on v.id = e.recipe_version_id
  join consenting c on c.user_id = e.actor_id join app.profiles p on p.id = e.actor_id
  where e.status = 'confirmed' and e.cooked_at > now() - interval '90 days' group by 1, 2
),
trend as (
  select recipe_id, country, sum(w * power(0.5, age_days / 3.0)) as score, count(distinct household_id) as hh
  from (
    select v.recipe_id, p.country, e.household_id, 3.0 as w,
      extract(epoch from now() - e.cooked_at) / 86400 as age_days
    from app.cook_events e join app.recipe_versions v on v.id = e.recipe_version_id
    join consenting c on c.user_id = e.actor_id join app.profiles p on p.id = e.actor_id
    where e.status = 'confirmed' and e.cooked_at > now() - interval '7 days'
    union all
    select f.recipe_id, p.country, f.household_id, case f.action when 'save' then 2.0 else 1.0 end,
      extract(epoch from now() - f.created_at) / 86400
    from app.recommendation_feedback f join consenting c on c.user_id = f.user_id
    join app.profiles p on p.id = f.user_id
    where f.action in ('save', 'open') and f.created_at > now() - interval '7 days'
  ) x group by 1, 2
),
keys as (
  select recipe_id, country from imp union select recipe_id, country from fb
  union select recipe_id, country from ck union select recipe_id, country from trend
)
insert into app.recipe_stats
  (recipe_id, country, impressions, opens, saves, cooks, trending_score, distinct_households_7d, updated_at)
select k.recipe_id, k.country, coalesce(imp.n, 0), coalesce(fb.opens, 0), coalesce(fb.saves, 0),
  coalesce(ck.cooks, 0), coalesce(trend.score, 0), coalesce(trend.hh, 0), now()
from keys k
left join imp using (recipe_id, country) left join fb using (recipe_id, country)
left join ck using (recipe_id, country) left join trend using (recipe_id, country)
"""
        )
    )


async def refresh_similarity(session: AsyncSession, payload: dict[str, Any]) -> None:
    """Item-to-item neighbours: 0.7 x non-staple ingredient Jaccard + 0.3 x normalised co-cook."""
    await session.execute(text("delete from app.recipe_similarity"))
    await session.execute(
        text(
            f"""
with {CONSENTING},
recs as (
  select r.id as recipe_id, v.id as version_id from app.recipes r
  join app.recipe_versions v on v.id = r.current_version_id
  where r.status = 'published' and r.trust_tier = 3
),
ings as (
  select recs.recipe_id, ri.ingredient_id from recs
  join app.recipe_ingredients ri on ri.recipe_version_id = recs.version_id
  join app.ingredients i on i.id = ri.ingredient_id
  where not ri.optional and not i.is_staple
),
sizes as (select recipe_id, count(*) as n from ings group by 1),
pairs as (
  select a.recipe_id as a, b.recipe_id as b, count(*) as shared from ings a
  join ings b on a.ingredient_id = b.ingredient_id and a.recipe_id <> b.recipe_id group by 1, 2
),
jac as (
  select p.a, p.b, p.shared::numeric / nullif(sa.n + sb.n - p.shared, 0) as j from pairs p
  join sizes sa on sa.recipe_id = p.a join sizes sb on sb.recipe_id = p.b
),
hh_cooks as (
  select distinct e.household_id, v.recipe_id from app.cook_events e
  join app.recipe_versions v on v.id = e.recipe_version_id join consenting c on c.user_id = e.actor_id
  where e.status = 'confirmed' and e.cooked_at > now() - interval '90 days'
),
co as (
  select x.recipe_id as a, y.recipe_id as b, count(*) as n from hh_cooks x
  join hh_cooks y on x.household_id = y.household_id and x.recipe_id <> y.recipe_id group by 1, 2
),
co_norm as (select a, b, n::numeric / nullif(max(n) over (), 0) as c from co),
blended as (
  select coalesce(j.a, c.a) as a, coalesce(j.b, c.b) as b,
    0.7 * coalesce(j.j, 0) + 0.3 * coalesce(c.c, 0) as score
  from jac j full join co_norm c on c.a = j.a and c.b = j.b
),
ranked as (select a, b, score, row_number() over (partition by a order by score desc) as rk from blended where score > 0)
insert into app.recipe_similarity (recipe_id, neighbour_id, score, updated_at)
select a, b, round(least(score, 1), 4), now() from ranked where rk <= 20
"""
        )
    )


async def on_cook_confirmed(session: AsyncSession, payload: dict[str, Any]) -> None:
    """A confirmed cook is the strongest signal: record feedback and update taste (with consent)."""
    actor = payload.get("actor_id")
    household = payload.get("household_id")
    recipe = payload.get("recipe_id")
    if not (actor and household and recipe):
        return
    consent = (
        await session.execute(
            text(
                "select granted from app.consent_events where user_id = :u and purpose = 'personalization'"
                " order by recorded_at desc limit 1"
            ),
            {"u": actor},
        )
    ).scalar_one_or_none()
    await session.execute(
        text(
            "insert into app.recommendation_feedback (impression_id, user_id, household_id, recipe_id, action)"
            " select cast(:imp as uuid), :u, :h, :r, 'cook'"
            " where cast(:imp as uuid) is null or exists"
            " (select 1 from app.recommendation_impressions where id = cast(:imp as uuid))"
        ),
        {"imp": payload.get("impression_id"), "u": actor, "h": household, "r": recipe},
    )
    if consent:
        await apply_taste_updates(session, uuid.UUID(household), uuid.UUID(recipe), "cook")


JOB_HANDLERS: dict[str, Handler] = {
    "recs.refresh_stats": refresh_recipe_stats,
    "recs.refresh_similarity": refresh_similarity,
}
TOPIC_HANDLERS: dict[str, list[Handler]] = {"cook.confirmed": [on_cook_confirmed]}
# (job kind, period seconds)
SCHEDULE = [("recs.refresh_stats", 3600), ("recs.refresh_similarity", 24 * 3600)]
