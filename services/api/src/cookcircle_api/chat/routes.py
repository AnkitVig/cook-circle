"""Chat API (E18), behind `chat.enabled` (default off; D-090). Every route needs a signed-in member."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text

from cookcircle_api import storage
from cookcircle_api.attestation.routes import require_attested
from cookcircle_api.auth.deps import Ctx, CtxDep, require_staff
from cookcircle_api.chat import schemas as s
from cookcircle_api.chat import service
from cookcircle_api.chat.jobs import scale_metrics
from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.idempotent import run_idempotent
from cookcircle_api.common.ratelimit import enforce
from cookcircle_api.media.service import private_key
from cookcircle_api.settings import get_settings
from cookcircle_api.social.common import check_switches, decode_cursor, encode_cursor, switch

CHAT = "chat.enabled"
ATTACHMENTS = "chat.attachments.enabled"  # also needs a CSAM provider (D-210); the app reads it (D-230)
router = APIRouter(prefix="/v1/chat", tags=["chat"], dependencies=[Depends(switch(CHAT))])
admin_router = APIRouter(prefix="/v1/admin/chat", tags=["admin"])
Attested = Depends(require_attested)
IdempotencyKey = Annotated[str | None, Header(description="Required; retries with the same key replay")]
Admin = Annotated[Ctx, Depends(require_staff("admin"))]


@router.post(
    "/conversations",
    operation_id="createConversation",
    status_code=201,
    response_model=s.ConversationOut,
    dependencies=[Attested],
)
async def create_conversation(
    ctx: CtxDep, body: s.ConversationIn, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    """DM: mutual follows or your household. Group (≤10): mutual follows only. No requests from strangers."""

    async def handler() -> tuple[int, Any]:
        cid = await service.create_conversation(ctx, body)
        return 201, await service.conversation_out(ctx, cid)

    # Only the id is stored for replay; names and previews are rebuilt under RLS (D-215).
    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        "chat.conversation",
        idempotency_key,
        body.model_dump(mode="json"),
        handler,
        stored=lambda b: {"id": b["id"]},
        rebuild=lambda b: service.conversation_out(ctx, uuid.UUID(b["id"])),
    )


@router.get("/conversations", operation_id="listConversations")
async def list_conversations(
    ctx: CtxDep, limit: Annotated[int, Query(ge=1, le=50)] = 30
) -> list[s.ConversationOut]:
    return [await service.conversation_out(ctx, cid) for cid in await service.my_conversation_ids(ctx, limit)]


@router.get("/conversations/{conversation_id}", operation_id="getConversation")
async def get_conversation(ctx: CtxDep, conversation_id: uuid.UUID) -> s.ConversationOut:
    return await service.conversation_out(ctx, conversation_id)


@router.get("/conversations/{conversation_id}/messages", operation_id="listMessages")
async def list_messages(
    ctx: CtxDep,
    conversation_id: uuid.UUID,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> s.MessagePage:
    """Newest first, keyset-paginated on (created_at, id)."""
    await service.require_member(ctx, conversation_id)
    c_at, c_id = decode_cursor(cursor)
    rows = (
        await ctx.session.execute(
            text(
                f"select {service.MESSAGE_COLUMNS} from app.messages where conversation_id = :c"
                " and (cast(:c_at as timestamptz) is null"
                "   or (created_at, id) < (cast(:c_at as timestamptz), cast(:c_id as uuid)))"
                " order by created_at desc, id desc limit :n"
            ),
            {"c": conversation_id, "c_at": c_at, "c_id": c_id, "n": limit + 1},
        )
    ).all()
    page = rows[:limit]
    names = {m.user_id: m.display_name for m in await service.members(ctx, conversation_id)}
    nxt = encode_cursor(page[-1].created_at, page[-1].id) if len(rows) > limit else None
    return s.MessagePage(items=[service.message_out(r, ctx.user_id, names) for r in page], next_cursor=nxt)


@router.post(
    "/conversations/{conversation_id}/messages",
    operation_id="sendMessage",
    status_code=201,
    response_model=s.MessageOut,
    dependencies=[Attested],
)
async def send_message(
    ctx: CtxDep, conversation_id: uuid.UUID, body: s.MessageIn, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    if body.media_id is not None:
        await check_switches(ctx.session, ATTACHMENTS)

    async def handler() -> tuple[int, Any]:
        return 201, await service.send(ctx, conversation_id, body)

    # Only ids are kept for replay; the text is re-read under the caller's RLS.
    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        f"chat.send:{conversation_id}",
        idempotency_key,
        body.model_dump(mode="json"),
        handler,
        stored=lambda b: {"id": b["id"]},
        rebuild=lambda b: service.one_message(ctx, uuid.UUID(b["id"])),
    )


@router.patch("/messages/{message_id}", operation_id="editMessage")
async def edit_message(ctx: CtxDep, message_id: uuid.UUID, body: s.MessageEdit) -> s.MessageOut:
    return await service.edit(ctx, message_id, body)


@router.delete("/messages/{message_id}", operation_id="deleteMessage", status_code=204)
async def delete_message(ctx: CtxDep, message_id: uuid.UUID) -> Response:
    await service.delete(ctx, message_id)
    return Response(status_code=204)


@router.post("/conversations/{conversation_id}/read", operation_id="markConversationRead", status_code=204)
async def mark_read(ctx: CtxDep, conversation_id: uuid.UUID, body: s.ReadIn) -> Response:
    await service.require_member(ctx, conversation_id)
    found = (
        await ctx.session.execute(
            text("select 1 from app.messages where id = :m and conversation_id = :c"),
            {"m": body.message_id, "c": conversation_id},
        )
    ).first()
    if found is None:
        raise ApiError(404, "not_found", "Message not found")
    await ctx.session.execute(
        text(
            "update app.conversation_members set last_read_message_id = :m"
            " where conversation_id = :c and user_id = :me"
        ),
        {"m": body.message_id, "c": conversation_id, "me": ctx.user_id},
    )
    ended = (
        await ctx.session.execute(
            text("select ended_at is not null from app.conversations where id = :c"), {"c": conversation_id}
        )
    ).scalar_one()
    if not ended:  # no read receipts into a DM that a block or deletion ended (D-216)
        await service.broadcast_later(
            ctx, conversation_id, "read", {"user_id": str(ctx.user_id), "message_id": str(body.message_id)}
        )
    return Response(status_code=204)


@router.put("/conversations/{conversation_id}/mute", operation_id="muteConversation", status_code=204)
async def mute(ctx: CtxDep, conversation_id: uuid.UUID, body: s.MuteIn) -> Response:
    await service.require_member(ctx, conversation_id)
    await ctx.session.execute(
        text("update app.conversation_members set muted = :m where conversation_id = :c and user_id = :me"),
        {"m": body.muted, "c": conversation_id, "me": ctx.user_id},
    )
    return Response(status_code=204)


@router.post("/conversations/{conversation_id}/leave", operation_id="leaveConversation", status_code=204)
async def leave(ctx: CtxDep, conversation_id: uuid.UUID) -> Response:
    """Groups only. A DM ends with a block instead (D-071)."""
    await service.require_member(ctx, conversation_id)
    kind = (
        await ctx.session.execute(
            text("select kind from app.conversations where id = :c"), {"c": conversation_id}
        )
    ).scalar_one()
    if kind != "group":
        raise ApiError(422, "cannot_leave_direct", "Block or mute this person instead")
    await ctx.session.execute(
        text(
            "update app.conversation_members set left_at = now() where conversation_id = :c and user_id = :me"
        ),
        {"c": conversation_id, "me": ctx.user_id},
    )
    return Response(status_code=204)


@router.post(
    "/messages/{message_id}/report",
    operation_id="reportMessage",
    status_code=201,
    response_model=s.MessageReportOut,
)
async def report_message(
    ctx: CtxDep, message_id: uuid.UUID, body: s.MessageReportIn, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    await enforce(ctx.session, "report", str(ctx.user_id))

    async def handler() -> tuple[int, Any]:
        return 201, await service.report(ctx, message_id, body.reason, body.details)

    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        f"chat.report:{message_id}",
        idempotency_key,
        body.model_dump(mode="json"),
        handler,
    )


@router.get("/messages/{message_id}/attachment/{size}", operation_id="getMessageAttachment")
async def get_attachment(ctx: CtxDep, message_id: uuid.UUID, size: int) -> Response:
    """Private media, served only to the conversation's members; never a public URL."""
    row = (
        await ctx.session.execute(text("select * from app.chat_attachment(:m)"), {"m": message_id})
    ).first()
    if row is None or str(size) not in (row.variants or {}).get("sizes", {}):
        raise ApiError(404, "not_found", "Attachment not found")
    settings = get_settings()
    try:
        data = await storage.get(
            settings.storage_private_bucket, private_key(row.owner_user_id, row.asset_id, size)
        )
    except (OSError, FileNotFoundError) as exc:
        raise ApiError(404, "not_found", "Attachment not found") from exc
    return Response(data, media_type="image/webp", headers={"Cache-Control": "private, no-store"})


@admin_router.get("/scale", operation_id="adminChatScale")
async def chat_scale(ctx: Admin) -> s.ScaleOut:
    """Gap 25: alert before Supabase Realtime connection limits force a managed provider."""
    return await scale_metrics(ctx.session)
