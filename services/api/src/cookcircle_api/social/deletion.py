"""Social deletion semantics, run inside the account-deletion job (gap 15, T39, D-096).

| Object | On account deletion |
| --- | --- |
| Posts, community recipes (Tier 0-3) | Off every surface now; hard-deleted after 30 days |
| Comments | Text removed; a "Deleted comment" tombstone keeps reply threads |
| Reactions, follows, requests, blocks, mutes | Deleted; counters recalculated by a job |
| Remixes others made of their recipes | Kept; attribution reads "Original recipe removed" |
| Tags of them, and on their posts | Removed |
| Profile, handle | Profile removed; the handle is held for 14 days |
| Moderation cases, reports, notices, restrictions | Retained as evidence |
"""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.common.ops import utcnow
from cookcircle_api.social.jobs import worker_enqueue

STATEMENTS = [
    # Posts: off every surface immediately.
    "update app.public_activities set status = 'deleted', deleted_at = coalesce(deleted_at, now()),"
    " caption = null, show_macros = false, macro_snapshot = null where author_id = :u",
    "delete from app.public_activity_media where activity_id in"
    " (select id from app.public_activities where author_id = :u)",
    "delete from app.activity_tags where tagged_user_id = :u"
    " or activity_id in (select id from app.public_activities where author_id = :u)",
    # Comments: tombstones keep threads intact (gap 15).
    "update app.activity_comments set status = 'deleted', body = null,"
    " deleted_at = coalesce(deleted_at, now()), author_id = null where author_id = :u",
    "delete from app.activity_reactions where user_id = :u",
    "delete from app.follows where follower_id = :u or followee_id = :u",
    "delete from app.follow_requests where requester_id = :u or target_id = :u",
    "delete from app.blocks where blocker_id = :u or blocked_id = :u",
    "delete from app.mutes where muter_id = :u or muted_id = :u",
    # Community and private user recipes: withdrawn now, detached from the household so a
    # household-of-one cascade cannot take other households' cook history with it.
    "update app.recipes set status = 'withdrawn', withdrawn_at = coalesce(withdrawn_at, now()),"
    " household_id = null where owner_type = 'user' and author_id = :u",
    "update app.media_assets set visibility = 'private' where owner_user_id = :u",
    # Notifications: theirs go; they disappear from everyone else's actor lists.
    "delete from app.notifications where recipient_id = :u",
    "update app.notifications set actor_ids = array_remove(actor_ids, cast(:u as uuid)),"
    " actor_count = greatest(actor_count - 1, 0) where cast(:u as uuid) = any(actor_ids)",
    "delete from app.social_notification_prefs where user_id = :u",
    # Chat (D-071, gap 15): content removed, sender shown as "Deleted user", their DMs end.
    "update app.messages set body = null, media_asset_id = null, deleted_at = coalesce(deleted_at, now()),"
    " sender_id = null where sender_id = :u",
    "update app.conversations set ended_at = coalesce(ended_at, now()) where kind = 'direct'"
    " and id in (select conversation_id from app.conversation_members where user_id = :u)",
    "update app.conversation_members set left_at = coalesce(left_at, now()) where user_id = :u",
]


async def remove_social_footprint(session: AsyncSession, user_id: str | uuid.UUID) -> None:
    uid = str(user_id)
    affected = (
        (
            await session.execute(
                text(
                    "select activity_id from app.activity_reactions where user_id = :u"
                    " union select activity_id from app.activity_comments where author_id = :u"
                ),
                {"u": uid},
            )
        )
        .scalars()
        .all()
    )
    handle = (
        await session.execute(
            text("select handle::text from app.public_profiles where user_id = :u"), {"u": uid}
        )
    ).scalar_one_or_none()
    for statement in STATEMENTS:
        await session.execute(text(statement), {"u": uid})
    if handle:
        await session.execute(
            text(
                "insert into app.handle_holds (handle, user_id, held_until) values (:h, :u, :t)"
                " on conflict (handle) do update set user_id = excluded.user_id, held_until = excluded.held_until"
            ),
            {"h": handle, "u": uid, "t": utcnow() + timedelta(days=14)},
        )
    await session.execute(text("delete from app.public_profiles where user_id = :u"), {"u": uid})
    payload: dict[str, Any] = {"activity_ids": [str(a) for a in affected]}
    if affected:
        await worker_enqueue(session, "social.recount_counters", payload, dedupe_key=f"recount:deleted:{uid}")
