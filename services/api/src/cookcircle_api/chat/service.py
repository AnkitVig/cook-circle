"""Chat domain logic (E18; D-070, D-071, D-190..D-199).

- Eligibility is decided in the database (`app.can_chat_with`, `app.is_mutual_follow`,
  `app.can_send`), so RLS and the API agree: DMs between mutual follows or members of the same
  active household; groups of up to 10 only from mutual follows; nobody across a block.
- Message text is returned only to active members (RLS). Staff see chat only through the
  snapshot a report copies into a moderation case.
- Delivery: the row commits first, then the worker broadcasts an ids-only event on the private
  Realtime topic `chat:<conversation_id>`; clients fetch the message through this API.
"""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from cookcircle_api.auth.deps import Ctx
from cookcircle_api.chat import schemas as s
from cookcircle_api.chat.media import purge_chat_media
from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.ops import emit, enqueue, utcnow
from cookcircle_api.common.ratelimit import Limit, PostgresRateLimiter, enforce
from cookcircle_api.moderation.service import REASON_PRIORITY, open_case

DELETED_USER = "Deleted user"
DELETED_MESSAGE = "Message deleted"
EDIT_WINDOW = timedelta(minutes=15)
MAX_GROUP = 10
SNAPSHOT_AROUND = 10
# Stricter than `chat.message`: starting conversations is where spam lives (gap 22).
FIRST_MESSAGE_LIMIT = Limit("chat.first_message", 3600, 10)
NOT_ELIGIBLE = "You can message people you both follow, or people in your household"


def direct_key(a: uuid.UUID, b: uuid.UUID) -> str:
    return ":".join(sorted([str(a), str(b)]))


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "Conversation not found")


async def _scalar(ctx: Ctx, sql: str, params: dict[str, Any]) -> Any:
    return (await ctx.session.execute(text(sql), params)).scalar_one_or_none()


async def _add_member(ctx: Ctx, cid: uuid.UUID, user_id: uuid.UUID, role: str) -> None:
    await ctx.session.execute(
        text(
            "insert into app.conversation_members (conversation_id, user_id, role) values (:c, :u, :r)"
            " on conflict (conversation_id, user_id) do nothing"
        ),
        {"c": cid, "u": user_id, "r": role},
    )


async def create_conversation(ctx: Ctx, body: s.ConversationIn) -> uuid.UUID:
    others = [u for u in dict.fromkeys(body.member_ids) if u != ctx.user_id]
    if not others:
        raise ApiError(422, "no_members", "Choose who to message")
    if body.kind == "direct":
        if len(others) != 1:
            raise ApiError(422, "direct_needs_one", "A direct message has exactly one other person")
        other = others[0]
        if not await _scalar(ctx, "select app.can_chat_with(:o)", {"o": other}):
            raise ApiError(403, "not_eligible", NOT_ELIGIBLE)
        key = direct_key(ctx.user_id, other)
        existing = (
            await ctx.session.execute(
                text("select id, ended_at from app.conversations where direct_key = :k"), {"k": key}
            )
        ).first()
        if existing is not None:
            if existing.ended_at is not None:
                # Eligible again (e.g. after an unblock): the same thread reopens (definer path, D-217).
                if not await _scalar(ctx, "select app.reopen_direct_conversation(:c)", {"c": existing.id}):
                    raise ApiError(403, "not_eligible", NOT_ELIGIBLE)
            return uuid.UUID(str(existing.id))
        cid = uuid.uuid4()
        try:
            async with ctx.session.begin_nested():
                # Plain INSERT: the read policy needs a membership row that doesn't exist yet.
                await ctx.session.execute(
                    text(
                        "insert into app.conversations (id, kind, direct_key, created_by)"
                        " values (:id, 'direct', :k, :me)"
                    ),
                    {"id": cid, "k": key, "me": ctx.user_id},
                )
        except IntegrityError as exc:
            raise ApiError(
                409, "conversation_exists", "This conversation already exists", retryable=True
            ) from exc
        await _add_member(ctx, cid, ctx.user_id, "owner")
        await _add_member(ctx, cid, other, "member")
        return cid
    if len(others) + 1 > MAX_GROUP:
        raise ApiError(422, "group_too_large", f"Groups have at most {MAX_GROUP} people")
    for other in others:
        if not await _scalar(ctx, "select app.is_mutual_follow(:o)", {"o": other}):
            raise ApiError(403, "not_eligible", "Group chats are for people you both follow")
    # No group may contain a blocked pair, in either direction, among any of its members (D-213).
    if await _scalar(
        ctx, "select app.any_blocked_pair(cast(:ids as uuid[]))", {"ids": [ctx.user_id, *others]}
    ):
        raise ApiError(403, "not_eligible", "Group chats are for people you both follow")
    cid = uuid.uuid4()
    await ctx.session.execute(
        text("insert into app.conversations (id, kind, title, created_by) values (:id, 'group', :t, :me)"),
        {"id": cid, "t": body.title, "me": ctx.user_id},
    )
    await _add_member(ctx, cid, ctx.user_id, "owner")
    for other in others:
        await _add_member(ctx, cid, other, "member")
    return cid


async def members(ctx: Ctx, cid: uuid.UUID) -> list[s.ConversationMemberOut]:
    rows = (await ctx.session.execute(text("select * from app.chat_members(:c)"), {"c": cid})).all()
    return [s.ConversationMemberOut.model_validate(r._mapping) for r in rows]


def preview_of(row: Any) -> str:
    if row.deleted_at is not None:
        return DELETED_MESSAGE
    if row.body:
        body = str(row.body)
        return body if len(body) <= 80 else body[:79] + "…"
    return "Photo"


async def conversation_out(ctx: Ctx, cid: uuid.UUID) -> s.ConversationOut:
    c = (
        await ctx.session.execute(
            text(
                "select c.id, c.kind, c.title, c.created_at, c.ended_at, m.muted, m.last_read_message_id"
                " from app.conversations c join app.conversation_members m on m.conversation_id = c.id"
                " and m.user_id = :me and m.left_at is null where c.id = :c"
            ),
            {"c": cid, "me": ctx.user_id},
        )
    ).first()
    if c is None:
        raise _not_found()
    people = await members(ctx, cid)
    names = {m.user_id: m.display_name for m in people}
    last = (
        await ctx.session.execute(
            text(
                "select sender_id, body, deleted_at, created_at from app.messages where conversation_id = :c"
                " order by created_at desc, id desc limit 1"
            ),
            {"c": cid},
        )
    ).first()
    unread = await _scalar(
        ctx,
        "select count(*) from app.messages m where m.conversation_id = :c and m.sender_id is distinct from :me"
        " and m.deleted_at is null and m.created_at > coalesce((select r.created_at from app.messages r"
        "   where r.id = cast(:last as uuid)), '-infinity'::timestamptz)",
        {"c": cid, "me": ctx.user_id, "last": c.last_read_message_id},
    )
    return s.ConversationOut(
        id=c.id,
        kind=c.kind,
        title=c.title,
        members=people,
        last_message=(
            s.LastMessage(
                preview=preview_of(last),
                sender_name=names.get(last.sender_id, DELETED_USER) if last.sender_id else DELETED_USER,
                created_at=last.created_at,
            )
            if last
            else None
        ),
        unread=int(unread or 0),
        muted=c.muted,
        ended=c.ended_at is not None,
        can_send=bool(await _scalar(ctx, "select app.can_send(:c)", {"c": cid})),
        created_at=c.created_at,
    )


async def my_conversation_ids(ctx: Ctx, limit: int) -> list[uuid.UUID]:
    rows = (
        await ctx.session.execute(
            text(
                "select c.id from app.conversations c join app.conversation_members m on m.conversation_id = c.id"
                " where m.user_id = :me and m.left_at is null"
                " order by coalesce(c.last_message_at, c.created_at) desc, c.id limit :n"
            ),
            {"me": ctx.user_id, "n": limit},
        )
    ).scalars()
    return [uuid.UUID(str(r)) for r in rows]


def message_out(row: Any, me: uuid.UUID, names: dict[uuid.UUID, str]) -> s.MessageOut:
    deleted = row.deleted_at is not None
    return s.MessageOut(
        id=row.id,
        conversation_id=row.conversation_id,
        sender_id=row.sender_id,
        sender_name=names.get(row.sender_id, DELETED_USER) if row.sender_id else DELETED_USER,
        body=None if deleted else row.body,
        has_attachment=not deleted and row.media_asset_id is not None,
        deleted=deleted,
        display=DELETED_MESSAGE if deleted else None,
        is_mine=row.sender_id == me,
        created_at=row.created_at,
        edited_at=row.edited_at,
    )


MESSAGE_COLUMNS = "id, conversation_id, sender_id, body, media_asset_id, created_at, edited_at, deleted_at"


async def require_member(ctx: Ctx, cid: uuid.UUID) -> None:
    if not await _scalar(ctx, "select app.is_conversation_member(:c)", {"c": cid}):
        raise _not_found()


async def broadcast_later(ctx: Ctx, cid: uuid.UUID, event: str, data: dict[str, Any]) -> None:
    """Queued in this transaction, sent by the worker only after it commits (D-191)."""
    await enqueue(
        ctx.session,
        "chat.broadcast",
        {"conversation_id": str(cid), "event": event, "data": data},
        dedupe_key=f"chat:{event}:{uuid.uuid4()}",
    )


async def send(ctx: Ctx, cid: uuid.UUID, body: s.MessageIn) -> s.MessageOut:
    if not body.body and body.media_id is None:
        raise ApiError(422, "empty_message", "Write something or add a photo")
    await require_member(ctx, cid)
    if not await _scalar(ctx, "select app.can_send(:c)", {"c": cid}):
        raise ApiError(403, "conversation_closed", "You can't send messages in this conversation")
    await enforce(ctx.session, "chat.message", str(ctx.user_id))
    first = not await _scalar(
        ctx,
        "select exists (select 1 from app.messages where conversation_id = :c and sender_id = :me)",
        {"c": cid, "me": ctx.user_id},
    )
    if first:
        allowed, retry = await PostgresRateLimiter(ctx.session).hit(FIRST_MESSAGE_LIMIT, str(ctx.user_id))
        if not allowed:
            raise ApiError(
                429,
                "rate_limited",
                "You're starting a lot of conversations; please try again later",
                retryable=True,
                headers={"Retry-After": str(retry)},
            )
    if body.media_id is not None:
        ok = await _scalar(
            ctx,
            # Only chat photos with a real CSAM check and a classifier pass (D-210).
            "select 1 from app.media_assets where id = :m and owner_user_id = :me and purpose = 'chat'"
            " and visibility = 'private' and scan_state = 'clean'"
            " and variants -> 'scan' ->> 'csam_checked' = 'true' and variants -> 'scan' ->> 'classifier' = 'pass'",
            {"m": body.media_id, "me": ctx.user_id},
        )
        if not ok:
            raise ApiError(422, "invalid_media", "Use one of your own photos that has finished processing")
    mid = uuid.uuid4()
    await ctx.session.execute(
        text(
            "insert into app.messages (id, conversation_id, sender_id, body, media_asset_id)"
            " values (:id, :c, :me, :b, :m)"
        ),
        {"id": mid, "c": cid, "me": ctx.user_id, "b": body.body, "m": body.media_id},
    )
    await broadcast_later(ctx, cid, "message.created", {"message_id": str(mid)})
    await emit(
        ctx.session,
        "chat.message_created",
        {"conversation_id": str(cid), "message_id": str(mid), "sender_id": str(ctx.user_id)},
    )
    return await one_message(ctx, mid)


async def one_message(ctx: Ctx, mid: uuid.UUID) -> s.MessageOut:
    row = (
        await ctx.session.execute(
            text(f"select {MESSAGE_COLUMNS} from app.messages where id = :m"), {"m": mid}
        )
    ).first()
    if row is None:
        raise ApiError(404, "not_found", "Message not found")
    names = {m.user_id: m.display_name for m in await members(ctx, row.conversation_id)}
    return message_out(row, ctx.user_id, names)


async def own_message(ctx: Ctx, mid: uuid.UUID) -> Any:
    row = (
        await ctx.session.execute(
            text(f"select {MESSAGE_COLUMNS} from app.messages where id = :m and sender_id = :me for update"),
            {"m": mid, "me": ctx.user_id},
        )
    ).first()
    if row is None or row.deleted_at is not None:
        raise ApiError(404, "not_found", "Message not found")
    return row


async def edit(ctx: Ctx, mid: uuid.UUID, body: s.MessageEdit) -> s.MessageOut:
    row = await own_message(ctx, mid)
    if not await _scalar(ctx, "select app.can_send(:c)", {"c": row.conversation_id}):
        raise ApiError(403, "conversation_closed", "You can't send messages in this conversation")
    if row.created_at < utcnow() - EDIT_WINDOW:
        raise ApiError(409, "edit_window_closed", "Messages can be edited for 15 minutes")
    await ctx.session.execute(
        text("update app.messages set body = :b, edited_at = now() where id = :m"), {"b": body.body, "m": mid}
    )
    await broadcast_later(ctx, row.conversation_id, "message.updated", {"message_id": str(mid)})
    return await one_message(ctx, mid)


async def delete(ctx: Ctx, mid: uuid.UUID) -> None:
    row = await own_message(ctx, mid)
    await ctx.session.execute(
        text("update app.messages set body = null, media_asset_id = null, deleted_at = now() where id = :m"),
        {"m": mid},
    )
    if row.media_asset_id is not None:
        await purge_chat_media(ctx.session, [row.media_asset_id])
    await broadcast_later(ctx, row.conversation_id, "message.deleted", {"message_id": str(mid)})


async def snapshot(ctx: Ctx, msg: Any) -> dict[str, Any]:
    """The reported message plus up to 10 surrounding ones (D-071), copied as evidence."""
    params = {"c": msg.conversation_id, "t": msg.created_at, "i": msg.id, "n": SNAPSHOT_AROUND}
    before = (
        await ctx.session.execute(
            text(
                f"select {MESSAGE_COLUMNS} from app.messages where conversation_id = :c"
                " and (created_at, id) < (:t, :i) order by created_at desc, id desc limit :n"
            ),
            params,
        )
    ).all()
    after = (
        await ctx.session.execute(
            text(
                f"select {MESSAGE_COLUMNS} from app.messages where conversation_id = :c"
                " and (created_at, id) > (:t, :i) order by created_at, id limit :n"
            ),
            params,
        )
    ).all()
    # Nearest first from both sides, at most 10 in total.
    take_before = min(len(before), max(SNAPSHOT_AROUND // 2, SNAPSHOT_AROUND - len(after)))
    take_after = min(len(after), SNAPSHOT_AROUND - take_before)
    rows = [*reversed(before[:take_before]), msg, *after[:take_after]]
    names = {m.user_id: m.display_name for m in await members(ctx, msg.conversation_id)}
    kind = await _scalar(ctx, "select kind from app.conversations where id = :c", {"c": msg.conversation_id})
    return {
        "conversation_id": str(msg.conversation_id),
        "conversation_kind": kind,
        "reported_message_id": str(msg.id),
        "messages": [
            {
                "id": str(r.id),
                "sender_id": str(r.sender_id) if r.sender_id else None,
                "sender": names.get(r.sender_id, DELETED_USER) if r.sender_id else DELETED_USER,
                "body": None if r.deleted_at else r.body,
                "attachment": r.media_asset_id is not None and r.deleted_at is None,
                "media_asset_id": str(r.media_asset_id)
                if r.media_asset_id and r.deleted_at is None
                else None,
                "deleted": r.deleted_at is not None,
                "created_at": r.created_at.isoformat(),
                "reported": r.id == msg.id,
            }
            for r in rows
        ],
    }


async def report(ctx: Ctx, mid: uuid.UUID, reason: str, details: str | None) -> s.MessageReportOut:
    msg = (
        await ctx.session.execute(
            text(f"select {MESSAGE_COLUMNS} from app.messages where id = :m"), {"m": mid}
        )
    ).first()
    if msg is None:
        raise ApiError(404, "not_found", "Message not found")
    if msg.sender_id == ctx.user_id:
        raise ApiError(422, "cannot_report_own", "You can delete your own message instead")
    thanks = "Thanks for telling us. You can also block this person, which ends the conversation."
    existing = await _scalar(
        ctx,
        "select id from app.message_reports where reporter_id = :me and message_id = :m",
        {"me": ctx.user_id, "m": mid},
    )
    if existing is not None:
        return s.MessageReportOut(id=existing, status="received", message=thanks)
    evidence = {"chat_snapshot": await snapshot(ctx, msg), "details": details}
    case_id = await open_case(
        ctx.session,
        target_type="message",
        target_id=mid,
        owner_id=msg.sender_id,
        source="csam" if reason == "csam" else "report",
        priority=REASON_PRIORITY.get(reason, "normal"),
        reason=reason,
        evidence=evidence,
    )
    report_id = uuid.uuid4()
    await ctx.session.execute(
        text(
            "insert into app.message_reports (id, message_id, conversation_id, reporter_id, reason, details, case_id)"
            " values (:id, :m, :c, :me, :r, :d, :case)"
        ),
        {
            "id": report_id,
            "m": mid,
            "c": msg.conversation_id,
            "me": ctx.user_id,
            "r": reason,
            "d": details,
            "case": case_id,
        },
    )
    if REASON_PRIORITY.get(reason) == "urgent":
        await emit(
            ctx.session,
            "moderation.urgent_report",
            {
                "case_id": str(case_id),
                "target_type": "message",
                "target_id": str(mid),
                "owner_id": str(msg.sender_id) if msg.sender_id else None,
                "reason": reason,
                "media_asset_id": str(msg.media_asset_id) if msg.media_asset_id else None,
            },
        )
    return s.MessageReportOut(id=report_id, status="received", message=thanks)
