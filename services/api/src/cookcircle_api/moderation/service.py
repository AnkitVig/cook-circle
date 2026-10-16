"""Moderation service: cases, holds, actions and owner notices (FR-13, E14-T04).

Humans decide every action; automated signals (watch list, near-duplicates, rights notices)
only open or escalate cases. Cases, actions, reports and notices are retained as evidence when an
account is deleted (gap 15).
"""

import json
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.common.ops import emit, enqueue, utcnow
from cookcircle_api.moderation import watchlist

# Reports that need priority review (gap 9 impersonation, gap 13 eating disorder, CSAM urgent).
REASON_PRIORITY = {
    "csam": "urgent",
    "self_harm": "urgent",
    "eating_disorder": "high",
    "impersonation": "high",
    "copyright": "high",
    "harassment": "high",
    "hate": "high",
}
APPEAL_SLA = timedelta(hours=72)
HOLDABLE = {"post", "comment", "profile", "recipe"}

TARGET_SQL = {
    "post": "select author_id as owner, caption as body, 'user' as owner_type from app.public_activities"
    " where id = :t and status <> 'deleted'",
    "comment": "select author_id as owner, body, 'user' as owner_type from app.activity_comments"
    " where id = :t and status <> 'deleted'",
    "profile": "select user_id as owner, concat_ws(' ', handle::text, display_name, bio) as body,"
    " 'user' as owner_type from app.public_profiles where user_id = :t",
    "recipe": "select r.author_id as owner, concat_ws(' ', v.title, v.summary, array_to_string(v.steps, ' '))"
    " as body, r.owner_type from app.recipes r left join app.recipe_versions v on v.id = r.current_version_id"
    " where r.id = :t and r.status <> 'withdrawn'",
}


async def target_info(session: AsyncSession, target_type: str, target_id: uuid.UUID) -> Any:
    """Owner and text of a target, as visible to this session (RLS for users; all for the worker)."""
    sql = TARGET_SQL.get(target_type)
    if sql is None:
        return None
    return (await session.execute(text(sql), {"t": target_id})).first()


async def open_case(
    session: AsyncSession,
    *,
    target_type: str,
    target_id: uuid.UUID,
    owner_id: uuid.UUID | None,
    source: str,
    priority: str,
    reason: str,
    evidence: dict[str, Any] | None = None,
) -> uuid.UUID:
    """One open case per target; new signals raise its priority and shorten its SLA."""
    case_id = (
        await session.execute(
            text("select app.open_moderation_case(:t, :i, :o, :s, :p, :r, cast(:e as jsonb))"),
            {
                "t": target_type,
                "i": target_id,
                "o": owner_id,
                "s": source,
                "p": priority,
                "r": reason,
                "e": json.dumps(evidence or {}, default=str),
            },
        )
    ).scalar_one()
    return uuid.UUID(str(case_id))


async def flag_watchlist(
    session: AsyncSession,
    target_type: str,
    target_id: uuid.UUID,
    owner_id: uuid.UUID | None,
    *texts: str | None,
) -> bool:
    """Watch-list matches go to priority review; the content itself is not blocked (gap 13)."""
    found = watchlist.matches(*texts)
    if not found:
        return False
    await open_case(
        session,
        target_type=target_type,
        target_id=target_id,
        owner_id=owner_id,
        source="watchlist",
        priority="high",
        reason="diet_safety_watchlist",
        evidence={"watchlist_terms": found},
    )
    return True


async def notify(
    session: AsyncSession,
    recipient_id: uuid.UUID,
    *,
    kind: str,
    group_key: str,
    object_ref: str,
    actor_id: uuid.UUID | None = None,
    data: dict[str, Any] | None = None,
) -> None:
    """Notifications are written by the worker from the outbox (never in this transaction)."""
    await emit(
        session,
        "notifications.deliver",
        {
            "recipient_id": str(recipient_id),
            "kind": kind,
            "group_key": group_key,
            "object_ref": object_ref,
            "actor_id": str(actor_id) if actor_id else None,
            "data": data or {},
        },
    )


async def place_hold(
    session: AsyncSession,
    target_type: str,
    target_id: uuid.UUID,
    owner_id: uuid.UUID | None,
    reason: str,
    source_id: uuid.UUID | None,
) -> None:
    exists = (
        await session.execute(
            text(
                "select 1 from app.content_holds where target_type = :t and target_id = :i and reason = :r"
                " and released_at is null"
            ),
            {"t": target_type, "i": target_id, "r": reason},
        )
    ).first()
    if exists is None:
        await session.execute(
            text(
                "insert into app.content_holds (target_type, target_id, target_owner_id, reason, source_id)"
                " values (:t, :i, :o, :r, :s)"
            ),
            {"t": target_type, "i": target_id, "o": owner_id, "r": reason, "s": source_id},
        )


async def release_holds(session: AsyncSession, target_type: str, target_id: uuid.UUID, reason: str) -> None:
    await session.execute(
        text(
            "update app.content_holds set released_at = now() where target_type = :t and target_id = :i"
            " and reason = :r and released_at is null"
        ),
        {"t": target_type, "i": target_id, "r": reason},
    )


async def _comment_activity(session: AsyncSession, comment_id: uuid.UUID) -> uuid.UUID | None:
    return (
        await session.execute(
            text("select activity_id from app.activity_comments where id = :c"), {"c": comment_id}
        )
    ).scalar_one_or_none()


async def _recount_comment(session: AsyncSession, comment_id: uuid.UUID) -> None:
    activity_id = await _comment_activity(session, comment_id)
    if activity_id:
        await emit(
            session,
            "social.comment_changed",
            {"activity_id": str(activity_id), "comment_id": str(comment_id), "created": False},
        )


async def moderate_chat(session: AsyncSession, message_id: uuid.UUID, action: str) -> None:
    """Staff act on a message without reading the conversation (D-214, D-218)."""
    from cookcircle_api.chat.media import purge_chat_media

    row = (
        await session.execute(
            text("select * from app.moderate_chat_message(:m, :a)"), {"m": message_id, "a": action}
        )
    ).first()
    if row is None:
        return
    if action == "remove" and row.media_asset_id is not None:
        await purge_chat_media(session, [row.media_asset_id])
    await enqueue(
        session,
        "chat.broadcast",
        {
            "conversation_id": str(row.conversation_id),
            "event": "message.created" if action == "restore" else "message.deleted",
            "data": {"message_id": str(message_id)},
        },
        dedupe_key=f"chat:moderation:{message_id}:{action}:{uuid.uuid4()}",
    )


async def hide(session: AsyncSession, case: Any) -> None:
    t, tid = case.target_type, case.target_id
    if t == "message":
        await moderate_chat(session, tid, "hide")
        return
    if t == "post":
        await session.execute(
            text(
                "update app.public_activities set status = 'hidden_by_moderation' where id = :i and status = 'active'"
            ),
            {"i": tid},
        )
    elif t == "comment":
        await session.execute(
            text(
                "update app.activity_comments set status = 'hidden_by_moderation' where id = :i and status = 'active'"
            ),
            {"i": tid},
        )
        await _recount_comment(session, tid)
    elif t in HOLDABLE:
        await place_hold(session, t, tid, case.target_owner_id, "moderation", case.id)


async def restore(session: AsyncSession, case: Any) -> None:
    t, tid = case.target_type, case.target_id
    if t == "message":
        await moderate_chat(session, tid, "restore")
        return
    if t == "post":
        await session.execute(
            text(
                "update app.public_activities set status = 'active' where id = :i and status = 'hidden_by_moderation'"
            ),
            {"i": tid},
        )
    elif t == "comment":
        await session.execute(
            text(
                "update app.activity_comments set status = 'active' where id = :i and status = 'hidden_by_moderation'"
            ),
            {"i": tid},
        )
        await _recount_comment(session, tid)
    if t in HOLDABLE:
        await release_holds(session, t, tid, "moderation")


async def remove(session: AsyncSession, case: Any) -> None:
    t, tid = case.target_type, case.target_id
    if t == "message":
        await moderate_chat(session, tid, "remove")
        return
    if t == "post":
        await session.execute(
            text(
                "update app.public_activities set status = 'deleted', deleted_at = now() where id = :i"
                " and status <> 'deleted'"
            ),
            {"i": tid},
        )
    elif t == "comment":
        # The case evidence keeps the text; the thread keeps a tombstone.
        await session.execute(
            text(
                "update app.activity_comments set status = 'deleted', body = null, deleted_at = now()"
                " where id = :i and status <> 'deleted'"
            ),
            {"i": tid},
        )
        await _recount_comment(session, tid)
    elif t == "recipe":
        await session.execute(
            text(
                "update app.recipes set status = 'withdrawn', withdrawn_at = now() where id = :i"
                " and owner_type = 'user' and status <> 'withdrawn'"
            ),
            {"i": tid},
        )
        await session.execute(
            text(
                "update app.ugc_recipe_state set check_status = 'failed', updated_at = now() where recipe_id = :i"
            ),
            {"i": tid},
        )
    elif t == "profile":
        await place_hold(session, t, tid, case.target_owner_id, "moderation", case.id)


async def promote_reviewed_recipe(session: AsyncSession, recipe_id: uuid.UUID) -> None:
    """A recipe sent to review by its tier checks is promoted when staff find no problem."""
    await session.execute(
        text(
            "update app.recipes r set trust_tier = s.requested_tier, status = 'published',"
            " published_at = coalesce(r.published_at, now())"
            " from app.ugc_recipe_state s where s.recipe_id = r.id and r.id = :i"
            " and s.check_status = 'in_review' and s.requested_tier in (1, 2) and r.status <> 'withdrawn'"
        ),
        {"i": recipe_id},
    )
    await session.execute(
        text(
            "update app.ugc_recipe_state set check_status = 'passed', updated_at = now()"
            " where recipe_id = :i and check_status = 'in_review'"
        ),
        {"i": recipe_id},
    )


async def suspend_posting(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    reason: str,
    case_id: uuid.UUID | None,
    days: int | None,
    actor_id: uuid.UUID | None,
) -> None:
    await session.execute(
        text(
            "insert into app.user_restrictions (user_id, kind, reason, case_id, ends_at, created_by)"
            " values (:u, 'posting', :r, :c, :e, :a)"
        ),
        {
            "u": user_id,
            "r": reason,
            "c": case_id,
            "e": None if days is None else utcnow() + timedelta(days=days),
            "a": actor_id,
        },
    )
