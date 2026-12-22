"""Worker handlers for the social module (worker role, D-094). Every handler is idempotent.

- Counters are recomputed from source rows (never incremented), so replays and the hourly
  reconciliation always converge (gap 16, gap 15 "counters correct within 1 hour").
- Leaving or being removed from a household drops that person's tags on the household's posts (T29).
- Deleted posts and withdrawn community recipes are hard-deleted after 30 days (gap 15).
"""

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

RECOUNT_SQL = """
insert into app.activity_counters (activity_id, reactions, comments, updated_at)
select a.id,
       (select count(*) from app.activity_reactions r where r.activity_id = a.id),
       (select count(*) from app.activity_comments c where c.activity_id = a.id and c.status = 'active'),
       now()
from app.public_activities a
where a.id = any(:ids)
on conflict (activity_id) do update
  set reactions = excluded.reactions, comments = excluded.comments, updated_at = now()
"""

RECONCILE_SQL = """
with actual as (
  select a.id,
         (select count(*) from app.activity_reactions r where r.activity_id = a.id) as reactions,
         (select count(*) from app.activity_comments c where c.activity_id = a.id and c.status = 'active') as comments
  from app.public_activities a where a.status <> 'deleted'
)
insert into app.activity_counters (activity_id, reactions, comments, updated_at)
select x.id, x.reactions, x.comments, now() from actual x
left join app.activity_counters c on c.activity_id = x.id
where c.activity_id is null or c.reactions <> x.reactions or c.comments <> x.comments
on conflict (activity_id) do update
  set reactions = excluded.reactions, comments = excluded.comments, updated_at = now()
"""


async def worker_enqueue(
    session: AsyncSession,
    kind: str,
    payload: dict[str, Any],
    *,
    dedupe_key: str | None = None,
    available_at: datetime | None = None,
) -> None:
    """Enqueue from a worker transaction (`app.enqueue_job` is granted to the API role only)."""
    await session.execute(
        text(
            "insert into app.jobs (kind, payload, dedupe_key, available_at)"
            " values (:k, cast(:p as jsonb), :d, coalesce(:a, now())) on conflict (dedupe_key) do nothing"
        ),
        {"k": kind, "p": json.dumps(payload, default=str), "d": dedupe_key, "a": available_at},
    )


async def recount(session: AsyncSession, activity_ids: list[uuid.UUID] | list[str]) -> None:
    ids = [uuid.UUID(str(i)) for i in activity_ids]
    if ids:
        await session.execute(text(RECOUNT_SQL), {"ids": ids})


async def on_counter_event(session: AsyncSession, payload: dict[str, Any]) -> None:
    if payload.get("activity_id"):
        await recount(session, [payload["activity_id"]])


async def recount_counters(session: AsyncSession, payload: dict[str, Any]) -> None:
    """Job: recount the given activities, or reconcile every drifted counter."""
    ids = payload.get("activity_ids")
    if ids:
        await recount(session, ids)
    else:
        await session.execute(text(RECONCILE_SQL))


async def on_member_left(session: AsyncSession, payload: dict[str, Any]) -> None:
    user_id, household_id = payload.get("user_id"), payload.get("household_id")
    if not user_id or not household_id:
        return
    await session.execute(
        text(
            "delete from app.activity_tags t using app.public_activities a"
            " where a.id = t.activity_id and a.household_id = :h and t.tagged_user_id = :u"
        ),
        {"h": household_id, "u": user_id},
    )


async def purge_deleted(session: AsyncSession, payload: dict[str, Any]) -> None:
    """Hard-delete content removed more than 30 days ago (gap 15). Moderation evidence stays."""
    await session.execute(
        text(
            "delete from app.public_activities where status = 'deleted' and deleted_at < now() - interval '30 days'"
        )
    )
    # A withdrawn community recipe that a household cooked keeps its version for cook history.
    await session.execute(
        text(
            "delete from app.recipes r where r.owner_type = 'user' and r.status = 'withdrawn'"
            " and r.withdrawn_at < now() - interval '30 days'"
            " and not exists (select 1 from app.recipe_versions v join app.cook_events c"
            "   on c.recipe_version_id = v.id where v.recipe_id = r.id)"
        )
    )
    await session.execute(text("delete from app.handle_holds where held_until < now()"))


async def purge_gathering_addresses(session: AsyncSession, payload: dict[str, Any]) -> None:
    """Delete exact addresses and dietary notes 7 days after a gathering (spec 020 R7; T58).

    The end is `ends_at`, or `starts_at` + 6 hours when no end was given."""
    ended = (
        (
            await session.execute(
                text(
                    "update app.gatherings set address_purged_at = now()"
                    " where address_purged_at is null"
                    "   and coalesce(ends_at, starts_at + interval '6 hours') < now() - interval '7 days'"
                    " returning id"
                )
            )
        )
        .scalars()
        .all()
    )
    if ended:
        await session.execute(
            text("delete from app.gathering_addresses where gathering_id = any(:g)"), {"g": ended}
        )
        await session.execute(
            text("delete from app.gathering_dietary_notes where gathering_id = any(:g)"), {"g": ended}
        )


JOB_HANDLERS = {
    "social.recount_counters": recount_counters,
    "social.purge_deleted": purge_deleted,
    "social.purge_gathering_addresses": purge_gathering_addresses,
}
TOPIC_HANDLERS = {
    "social.reaction_changed": [on_counter_event],
    "social.comment_changed": [on_counter_event],
    "household.member_left": [on_member_left],
}
SCHEDULE = [
    ("social.recount_counters", 3600),
    ("social.purge_deleted", 24 * 3600),
    ("social.purge_gathering_addresses", 3600),
]
