"""Reports and appeals for members (FR-13, E14-T04; Apple guideline 1.2).

Every user-generated surface (posts, comments, profiles, community recipes) can be reported.
Reports are rate limited (`report`) and open or escalate one case per target; impersonation,
eating-disorder and similar reasons get priority review, CSAM is urgent and hidden at once
pending review.
"""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.idempotent import run_idempotent
from cookcircle_api.common.ops import emit, utcnow
from cookcircle_api.common.ratelimit import enforce
from cookcircle_api.moderation.service import APPEAL_SLA, REASON_PRIORITY, open_case, target_info
from cookcircle_api.social.common import SOCIAL, UGC, switch

router = APIRouter(
    prefix="/v1", tags=["moderation"], dependencies=[Depends(switch(SOCIAL, UGC, any_of=True))]
)

IdempotencyKey = Annotated[str | None, Header(description="Required; retries with the same key replay")]
TargetType = Literal["post", "comment", "profile", "recipe", "message"]
Reason = Literal[
    "spam",
    "harassment",
    "hate",
    "nudity",
    "violence",
    "eating_disorder",
    "self_harm",
    "impersonation",
    "copyright",
    "csam",
    "misinformation",
    "other",
]
APPEALABLE_ACTIONS = ("hide", "remove", "warn", "suspend_posting")
THANKS = "Thanks for telling us. You can also block or mute this account."


class ReportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_type: TargetType
    target_id: uuid.UUID
    reason: Reason
    details: str | None = Field(default=None, max_length=1000)


class ReportOut(BaseModel):
    id: uuid.UUID
    status: Literal["received"]
    message: str


class MyCaseOut(BaseModel):
    case_id: uuid.UUID
    target_type: str
    target_id: uuid.UUID
    status: str
    last_action: str | None
    opened_at: datetime
    closed_at: datetime | None
    appealable: bool
    appeal_status: str | None


class AppealIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(min_length=1, max_length=2000)


class AppealOut(BaseModel):
    id: uuid.UUID
    status: str
    sla_due_at: datetime


async def _report(ctx: CtxDep, body: ReportIn) -> ReportOut:
    if body.target_type == "message":
        # Chat reports carry a surrounding-messages snapshot; same path as the chat endpoint.
        from cookcircle_api.chat.service import report as report_message
        from cookcircle_api.common.switches import is_enabled

        if not await is_enabled(ctx.session, "chat.enabled"):
            raise ApiError(404, "not_found", "We couldn't find that")
        out = await report_message(ctx, body.target_id, body.reason, body.details)
        return ReportOut(id=out.id, status="received", message=out.message)
    info = await target_info(ctx.session, body.target_type, body.target_id)
    if info is None:
        raise ApiError(404, "not_found", "We couldn't find that")
    if info.owner is not None and info.owner == ctx.user_id:
        raise ApiError(422, "cannot_report_own", "You can delete or edit your own content instead")
    existing = (
        await ctx.session.execute(
            text(
                "select id from app.reports where reporter_id = :me and target_type = :t and target_id = :i"
                " and status = 'open'"
            ),
            {"me": ctx.user_id, "t": body.target_type, "i": body.target_id},
        )
    ).scalar_one_or_none()
    if existing is not None:
        return ReportOut(id=existing, status="received", message=THANKS)
    report_id = uuid.uuid4()
    case_id = await open_case(
        ctx.session,
        target_type=body.target_type,
        target_id=body.target_id,
        owner_id=info.owner,
        source="csam" if body.reason == "csam" else "report",
        priority=REASON_PRIORITY.get(body.reason, "normal"),
        reason=body.reason,
        evidence={"snapshot": (info.body or "")[:2000], f"report:{report_id}": body.reason},
    )
    # Reporters can insert but never edit reports, so the case link is written up front.
    await ctx.session.execute(
        text(
            "insert into app.reports (id, reporter_id, target_type, target_id, reason, details, case_id)"
            " values (:id, :me, :t, :i, :r, :d, :c)"
            " on conflict (reporter_id, target_type, target_id) where status = 'open' do nothing"
        ),
        {
            "id": report_id,
            "me": ctx.user_id,
            "t": body.target_type,
            "i": body.target_id,
            "r": body.reason,
            "d": body.details,
            "c": case_id,
        },
    )
    if REASON_PRIORITY.get(body.reason) == "urgent":
        await emit(
            ctx.session,
            "moderation.urgent_report",
            {
                "case_id": str(case_id),
                "target_type": body.target_type,
                "target_id": str(body.target_id),
                "owner_id": str(info.owner) if info.owner else None,
            },
        )
    return ReportOut(id=report_id, status="received", message=THANKS)


@router.post("/reports", operation_id="createReport", status_code=201, response_model=ReportOut)
async def create_report(ctx: CtxDep, body: ReportIn, idempotency_key: IdempotencyKey = None) -> JSONResponse:
    await enforce(ctx.session, "report", str(ctx.user_id))

    async def handler() -> tuple[int, Any]:
        return 201, await _report(ctx, body)

    return await run_idempotent(
        ctx.session, ctx.user_id, "moderation.report", idempotency_key, body.model_dump(mode="json"), handler
    )


@router.get("/me/moderation", operation_id="listMyModerationCases")
async def my_cases(ctx: CtxDep) -> list[MyCaseOut]:
    """Decisions about your content, so you can appeal. Open reports are never revealed."""
    rows = (await ctx.session.execute(text("select * from app.my_moderation_decisions()"))).all()
    return [
        MyCaseOut(
            case_id=r.case_id,
            target_type=r.target_type,
            target_id=r.target_id,
            status=r.status,
            last_action=r.last_action,
            opened_at=r.opened_at,
            closed_at=r.closed_at,
            appealable=r.appeal_status is None
            and (r.last_action in APPEALABLE_ACTIONS or r.source == "rights_notice"),
            appeal_status=r.appeal_status,
        )
        for r in rows
    ]


@router.post("/me/moderation/{case_id}/appeal", operation_id="appealModeration", status_code=201)
async def appeal(ctx: CtxDep, case_id: uuid.UUID, body: AppealIn) -> AppealOut:
    cases = {c.case_id: c for c in await my_cases(ctx)}
    case = cases.get(case_id)
    if case is None:
        raise ApiError(404, "not_found", "Decision not found")
    if not case.appealable:
        raise ApiError(409, "not_appealable", "This decision can't be appealed again")
    appeal_id = uuid.uuid4()
    due = utcnow() + APPEAL_SLA
    try:
        async with ctx.session.begin_nested():
            await ctx.session.execute(
                text(
                    "insert into app.appeals (id, case_id, appellant_id, body, sla_due_at)"
                    " values (:i, :c, :me, :b, :d)"
                ),
                {"i": appeal_id, "c": case_id, "me": ctx.user_id, "b": body.body, "d": due},
            )
    except IntegrityError as exc:
        raise ApiError(409, "not_appealable", "This decision can't be appealed again") from exc
    return AppealOut(id=appeal_id, status="open", sla_due_at=due)
