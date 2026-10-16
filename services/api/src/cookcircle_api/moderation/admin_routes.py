"""Staff moderation tools (E14-T04, FR-13, D-023): queue, actions, appeals, notices, tiers.

Every route needs the `trust_safety` role in an MFA (aal2) session, and every call, including
reads of evidence, writes an audit record. Humans decide every action; automated signals only
open or prioritise cases.
"""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import text

from cookcircle_api.auth.deps import Ctx, require_staff
from cookcircle_api.common.errors import ApiError, not_found
from cookcircle_api.common.idempotent import run_idempotent
from cookcircle_api.common.ops import audit, utcnow
from cookcircle_api.moderation import service
from cookcircle_api.moderation.rights import apply_repeat_infringer_rule

router = APIRouter(prefix="/v1/admin/moderation", tags=["admin"])
TrustSafety = Annotated[Ctx, Depends(require_staff("trust_safety"))]
IdempotencyKey = Annotated[str | None, Header(description="Required; retries with the same key replay")]
Action = Literal["hide", "restore", "remove", "warn", "suspend_posting", "dismiss"]
TargetType = Literal["post", "comment", "profile", "recipe", "message"]


class CaseOut(BaseModel):
    id: uuid.UUID
    target_type: str
    target_id: uuid.UUID
    target_owner_id: uuid.UUID | None
    source: str
    priority: str
    status: str
    reason: str
    report_count: int
    opened_at: datetime
    sla_due_at: datetime
    overdue: bool
    first_response_at: datetime | None
    closed_at: datetime | None
    restricted: bool = Field(
        description="Child-safety (CSAM) case: evidence is withheld from every staff view (D-220)"
    )


class ReportBrief(BaseModel):
    id: uuid.UUID
    reason: str
    details: str | None
    created_at: datetime


class ActionBrief(BaseModel):
    action: str
    note: str | None
    actor_id: uuid.UUID | None
    created_at: datetime


class CaseDetail(CaseOut):
    evidence: dict[str, Any] = Field(description="Snapshot taken when the case opened; empty when restricted")
    reports: list[ReportBrief]
    actions: list[ActionBrief]
    target_preview: str | None
    target_hidden: bool


class CaseAuditEntry(BaseModel):
    """One audit row about a case: who did what, when. Deltas (notes, terms) are not returned."""

    action: str
    actor_id: uuid.UUID | None
    role: str
    created_at: datetime


class ActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Action
    note: str | None = Field(default=None, max_length=1000)
    suspend_days: int | None = Field(default=7, ge=1, le=365)

    @model_validator(mode="after")
    def _bounded_suspension(self) -> "ActionIn":
        # A null length means a permanent suspension, reserved for the repeat-infringer rule.
        if self.action == "suspend_posting" and self.suspend_days is None:
            raise ValueError("suspend_days (1-365) is required to suspend posting")
        return self


class AppealAdminOut(BaseModel):
    id: uuid.UUID
    case_id: uuid.UUID
    body: str
    status: str
    created_at: datetime
    sla_due_at: datetime
    overdue: bool
    decided_at: datetime | None


class AppealDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["upheld", "overturned"]
    note: str | None = Field(default=None, max_length=1000)


class NoticeOut(BaseModel):
    id: uuid.UUID
    claimant_name: str
    claimant_email: str
    target_type: str
    target_id: uuid.UUID
    target_owner_id: uuid.UUID | None
    work_claimed: str
    complete: bool
    status: str
    received_at: datetime
    actioned_at: datetime | None
    decided_at: datetime | None


class NoticeDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["upheld", "rejected"]
    note: str | None = Field(default=None, max_length=1000)


class FeatureIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rights_confirmed: bool
    note: str | None = Field(default=None, max_length=1000)


class VerificationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verified_kind: Literal["staff", "creator", "brand"] | None


# A case is restricted when any signal on it is child safety, including a later report merged into
# a case opened for another reason (open_moderation_case keeps the first source and reason).
RESTRICTED_SQL = (
    "(c.source = 'csam' or c.reason = 'csam'"
    " or exists (select 1 from app.reports r where r.case_id = c.id and r.reason = 'csam')"
    " or exists (select 1 from app.message_reports m where m.case_id = c.id and m.reason = 'csam'))"
)
CASE_COLUMNS = (
    "c.id, c.target_type, c.target_id, c.target_owner_id, c.source, c.priority, c.status, c.reason,"
    " c.report_count, c.opened_at, c.sla_due_at, c.first_response_at, c.closed_at, c.evidence,"
    f" {RESTRICTED_SQL} as restricted"
)


def _case_out(r: Any) -> dict[str, Any]:
    return {
        "id": r.id,
        "target_type": r.target_type,
        "target_id": r.target_id,
        "target_owner_id": r.target_owner_id,
        "source": r.source,
        "priority": r.priority,
        "status": r.status,
        "reason": r.reason,
        "report_count": r.report_count,
        "opened_at": r.opened_at,
        "sla_due_at": r.sla_due_at,
        "overdue": r.status == "open" and r.sla_due_at < utcnow(),
        "first_response_at": r.first_response_at,
        "closed_at": r.closed_at,
        "restricted": bool(r.restricted),
    }


async def _audit(
    ctx: Ctx, action: str, resource_type: str, resource_id: Any, delta: dict[str, Any] | None = None
) -> None:
    await audit(
        ctx.session,
        actor_id=ctx.user_id,
        role="trust_safety",
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id else None,
        delta=delta or {},
    )


@router.get("/cases", operation_id="adminListModerationCases")
async def list_cases(
    ctx: TrustSafety,
    status: Literal["open", "actioned", "dismissed"] = "open",
    priority: Literal["normal", "high", "urgent"] | None = None,
    target_type: TargetType | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[CaseOut]:
    """The queue: most urgent first, then the earliest SLA."""
    rows = (
        await ctx.session.execute(
            text(
                f"select {CASE_COLUMNS} from app.moderation_cases c where c.status = :s"  # noqa: S608
                " and (cast(:p as text) is null or c.priority = :p)"
                " and (cast(:t as text) is null or c.target_type = :t)"
                " order by array_position(array['urgent','high','normal'], c.priority), c.sla_due_at, c.id"
                " limit :n"
            ),
            {"s": status, "p": priority, "t": target_type, "n": limit},
        )
    ).all()
    await _audit(
        ctx,
        "moderation.queue_viewed",
        "moderation_case",
        None,
        {"status": status, "priority": priority, "target_type": target_type, "count": len(rows)},
    )
    return [CaseOut.model_validate(_case_out(r)) for r in rows]


async def _case(ctx: Ctx, case_id: uuid.UUID, *, lock: bool = False) -> Any:
    row = (
        await ctx.session.execute(
            text(
                f"select {CASE_COLUMNS} from app.moderation_cases c where c.id = :i"  # noqa: S608
                + (" for update of c" if lock else "")
            ),
            {"i": case_id},
        )
    ).first()
    if row is None:
        raise not_found("Case")
    return row


@router.get("/cases/{case_id}", operation_id="adminGetModerationCase")
async def get_case(ctx: TrustSafety, case_id: uuid.UUID) -> CaseDetail:
    """Restricted (CSAM) cases never return evidence, report details or a preview, and the target
    is not read at all: staff follow docs/runbooks/csam-response.md instead (D-220)."""
    r = await _case(ctx, case_id)
    restricted = bool(r.restricted)
    # Chat reports live in message_reports; both kinds are listed together.
    reports = (
        await ctx.session.execute(
            text(
                "select id, reason, details, created_at from app.reports where case_id = :c"
                " union all select id, reason, details, created_at from app.message_reports where case_id = :c"
                " order by created_at, id"
            ),
            {"c": case_id},
        )
    ).all()
    actions = (
        await ctx.session.execute(
            text(
                "select action, note, actor_id, created_at from app.moderation_actions where case_id = :c"
                " order by created_at"
            ),
            {"c": case_id},
        )
    ).all()
    info = None if restricted else await service.target_info(ctx.session, r.target_type, r.target_id)
    hidden = False
    if r.target_type in service.HOLDABLE:
        hidden = bool(
            (
                await ctx.session.execute(
                    text("select app.is_content_held(:t, :i)"), {"t": r.target_type, "i": r.target_id}
                )
            ).scalar_one()
        )
    await _audit(ctx, "moderation.case_viewed", "moderation_case", case_id, {"restricted": restricted})
    return CaseDetail.model_validate(
        {
            **_case_out(r),
            "evidence": {} if restricted else dict(r.evidence or {}),
            "reports": [
                ReportBrief.model_validate({**x._mapping, "details": None if restricted else x.details})
                for x in reports
            ],
            "actions": [ActionBrief.model_validate(x._mapping) for x in actions],
            "target_preview": (info.body or "")[:2000] if info else None,
            "target_hidden": hidden,
        }
    )


@router.get("/cases/{case_id}/audit", operation_id="adminGetModerationCaseAudit")
async def get_case_audit(ctx: TrustSafety, case_id: uuid.UUID) -> list[CaseAuditEntry]:
    """Audit trail of a case (views, actions, appeal and notice decisions), newest first."""
    await _case(ctx, case_id)
    rows = (
        await ctx.session.execute(
            text(
                "select action, actor_id, role, created_at from app.audit_events"
                " where (resource_type = 'moderation_case' and resource_id = :c)"
                # Only staff rows: a member-side row carrying case_id must never expose its actor.
                " or (role in ('trust_safety', 'admin') and delta ->> 'case_id' = :c)"
                " order by created_at desc, id limit 200"
            ),
            {"c": str(case_id)},
        )
    ).all()
    await _audit(ctx, "moderation.case_audit_viewed", "moderation_case", case_id, {"count": len(rows)})
    return [CaseAuditEntry.model_validate(x._mapping) for x in rows]


async def _apply(ctx: Ctx, case_id: uuid.UUID, body: ActionIn) -> CaseOut:
    case = await _case(ctx, case_id, lock=True)
    if case.target_type == "message" and body.action == "restore":
        raise ApiError(422, "unsupported_target", "A removed message can't be restored")
    if case.restricted and body.action in ("restore", "dismiss"):
        # Nobody can see the evidence, so nobody may make it visible again from here (D-220).
        raise ApiError(
            409,
            "restricted_case",
            "Child-safety cases can't be restored or dismissed here",
            "Escalate to the trust & safety lead, who follows the CSAM runbook",
        )
    if body.action == "hide":
        await service.hide(ctx.session, case)
    elif body.action == "restore":
        await service.restore(ctx.session, case)
        await ctx.session.execute(
            text(
                "update app.user_restrictions set lifted_at = now() where case_id = :c and lifted_at is null"
            ),
            {"c": case.id},
        )
    elif body.action == "remove":
        await service.remove(ctx.session, case)
    elif body.action == "suspend_posting":
        if case.target_owner_id is None:
            raise ApiError(422, "no_owner", "This content has no owner to suspend")
        await service.suspend_posting(
            ctx.session,
            case.target_owner_id,
            reason=case.reason,
            case_id=case.id,
            days=body.suspend_days,
            actor_id=ctx.user_id,
        )
    elif body.action == "dismiss" and case.target_type == "recipe":
        await service.promote_reviewed_recipe(ctx.session, case.target_id)
    await ctx.session.execute(
        text("insert into app.moderation_actions (case_id, actor_id, action, note) values (:c, :a, :x, :n)"),
        {"c": case.id, "a": ctx.user_id, "x": body.action, "n": body.note},
    )
    await ctx.session.execute(
        text(
            "update app.moderation_cases set status = :s, first_response_at = coalesce(first_response_at, now()),"
            " closed_at = now() where id = :c"
        ),
        {"s": "dismissed" if body.action == "dismiss" else "actioned", "c": case.id},
    )
    await ctx.session.execute(
        text("update app.reports set status = 'closed' where case_id = :c and status = 'open'"),
        {"c": case.id},
    )
    if case.target_owner_id and body.action in ("hide", "remove", "warn", "suspend_posting"):
        await service.notify(
            ctx.session,
            case.target_owner_id,
            kind="system",
            group_key=f"system:moderation:{case.id}:{body.action}",
            object_ref=f"{case.target_type}:{case.target_id}",
            data={"message_key": "moderation_action", "action": body.action, "case_id": str(case.id)},
        )
    await _audit(
        ctx,
        f"moderation.{body.action}",
        case.target_type,
        case.target_id,
        {"case_id": str(case.id), "note": body.note, "suspend_days": body.suspend_days},
    )
    return CaseOut.model_validate(_case_out(await _case(ctx, case_id)))


@router.post("/cases/{case_id}/actions", operation_id="adminModerationAction", response_model=CaseOut)
async def act(
    ctx: TrustSafety, case_id: uuid.UUID, body: ActionIn, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    async def handler() -> tuple[int, Any]:
        return 200, await _apply(ctx, case_id, body)

    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        f"moderation.action:{case_id}",
        idempotency_key,
        body.model_dump(mode="json"),
        handler,
    )


@router.get("/appeals", operation_id="adminListAppeals")
async def list_appeals(
    ctx: TrustSafety, status: Literal["open", "upheld", "overturned"] = "open"
) -> list[AppealAdminOut]:
    rows = (
        await ctx.session.execute(
            text(
                "select id, case_id, body, status, created_at, sla_due_at, decided_at from app.appeals"
                " where status = :s order by sla_due_at, id"
            ),
            {"s": status},
        )
    ).all()
    await _audit(ctx, "moderation.appeals_viewed", "appeal", None, {"status": status})
    now = utcnow()
    return [
        AppealAdminOut.model_validate({**r._mapping, "overdue": r.status == "open" and r.sla_due_at < now})
        for r in rows
    ]


@router.post("/appeals/{appeal_id}/decision", operation_id="adminDecideAppeal")
async def decide_appeal(ctx: TrustSafety, appeal_id: uuid.UUID, body: AppealDecisionIn) -> AppealAdminOut:
    """`overturned` restores the content and lifts restrictions from that case."""
    row = (
        await ctx.session.execute(
            text("select id, case_id, appellant_id, status from app.appeals where id = :i for update"),
            {"i": appeal_id},
        )
    ).first()
    if row is None:
        raise not_found("Appeal")
    if row.status != "open":
        raise ApiError(409, "already_decided", "This appeal was already decided")
    if body.decision == "overturned":
        case = await _case(ctx, row.case_id, lock=True)
        await service.restore(ctx.session, case)
        await ctx.session.execute(
            text(
                "update app.user_restrictions set lifted_at = now() where case_id = :c and lifted_at is null"
            ),
            {"c": case.id},
        )
        await ctx.session.execute(
            text(
                "insert into app.moderation_actions (case_id, actor_id, action, note) values (:c, :a, 'restore', :n)"
            ),
            {"c": case.id, "a": ctx.user_id, "n": body.note},
        )
    await ctx.session.execute(
        text(
            "update app.appeals set status = :s, decided_at = now(), decided_by = :a, decision_note = :n where id = :i"
        ),
        {"s": body.decision, "a": ctx.user_id, "n": body.note, "i": appeal_id},
    )
    if row.appellant_id:
        await service.notify(
            ctx.session,
            row.appellant_id,
            kind="system",
            group_key=f"system:appeal:{appeal_id}",
            object_ref=f"appeal:{appeal_id}",
            data={"message_key": "appeal_decided", "decision": body.decision},
        )
    await _audit(ctx, f"appeal.{body.decision}", "appeal", appeal_id, {"case_id": str(row.case_id)})
    out = (
        await ctx.session.execute(
            text(
                "select id, case_id, body, status, created_at, sla_due_at, decided_at from app.appeals where id = :i"
            ),
            {"i": appeal_id},
        )
    ).one()
    return AppealAdminOut.model_validate({**out._mapping, "overdue": False})


@router.get("/rights-notices", operation_id="adminListRightsNotices")
async def list_notices(
    ctx: TrustSafety,
    status: Literal["received", "incomplete", "hidden_pending_review", "upheld", "rejected"] | None = None,
) -> list[NoticeOut]:
    rows = (
        await ctx.session.execute(
            text(
                "select id, claimant_name, claimant_email, target_type, target_id, target_owner_id, work_claimed,"
                " complete, status, received_at, actioned_at, decided_at from app.rights_notices"
                " where cast(:s as text) is null or status = :s order by received_at desc limit 200"
            ),
            {"s": status},
        )
    ).all()
    await _audit(ctx, "rights.notices_viewed", "rights_notice", None, {"status": status})
    return [NoticeOut.model_validate(r._mapping) for r in rows]


@router.post("/rights-notices/{notice_id}/decision", operation_id="adminDecideRightsNotice")
async def decide_notice(ctx: TrustSafety, notice_id: uuid.UUID, body: NoticeDecisionIn) -> NoticeOut:
    n = (
        await ctx.session.execute(
            text("select * from app.rights_notices where id = :i for update"), {"i": notice_id}
        )
    ).first()
    if n is None:
        raise not_found("Notice")
    if n.status in ("upheld", "rejected"):
        raise ApiError(409, "already_decided", "This notice was already decided")
    await ctx.session.execute(
        text("update app.rights_notices set status = :s, decided_at = now() where id = :i"),
        {"s": body.decision, "i": notice_id},
    )
    if body.decision == "rejected":
        await ctx.session.execute(
            text(
                "update app.content_holds set released_at = now() where reason = 'rights_notice'"
                " and source_id = :i and released_at is null"
            ),
            {"i": notice_id},
        )
    if n.case_id:
        await ctx.session.execute(
            text(
                "insert into app.moderation_actions (case_id, actor_id, action, note) values (:c, :a, :x, :n)"
            ),
            {
                "c": n.case_id,
                "a": ctx.user_id,
                "x": "uphold_notice" if body.decision == "upheld" else "reject_notice",
                "n": body.note,
            },
        )
        await ctx.session.execute(
            text(
                "update app.moderation_cases set status = :s, first_response_at = coalesce(first_response_at, now()),"
                " closed_at = now() where id = :c and status = 'open'"
            ),
            {"s": "actioned" if body.decision == "upheld" else "dismissed", "c": n.case_id},
        )
    suspended = False
    if n.target_owner_id:
        if body.decision == "upheld":
            suspended = await apply_repeat_infringer_rule(
                ctx.session, n.target_owner_id, n.case_id, ctx.user_id
            )
        await service.notify(
            ctx.session,
            n.target_owner_id,
            kind="system",
            group_key=f"system:rights_decision:{notice_id}",
            object_ref=f"{n.target_type}:{n.target_id}",
            data={"message_key": f"rights_notice_{body.decision}"},
        )
    await _audit(
        ctx, f"rights.{body.decision}", "rights_notice", notice_id, {"repeat_infringer_suspension": suspended}
    )
    out = (
        await ctx.session.execute(
            text(
                "select id, claimant_name, claimant_email, target_type, target_id, target_owner_id, work_claimed,"
                " complete, status, received_at, actioned_at, decided_at from app.rights_notices where id = :i"
            ),
            {"i": notice_id},
        )
    ).one()
    return NoticeOut.model_validate(out._mapping)


@router.post("/recipes/{recipe_id}/feature", operation_id="adminFeatureRecipe", status_code=204)
async def feature_recipe(ctx: TrustSafety, recipe_id: uuid.UUID, body: FeatureIn) -> Response:
    """Tier 3 only through staff review: published Tier 2, rights confirmed, every macro mapped."""
    row = (
        await ctx.session.execute(
            text(
                "select r.owner_type, r.trust_tier, r.status, s.nutrition_status from app.recipes r"
                " left join app.ugc_recipe_state s on s.recipe_id = r.id where r.id = :i for update of r"
            ),
            {"i": recipe_id},
        )
    ).first()
    if row is None or row.owner_type != "user":
        raise not_found("Recipe")
    blockers = []
    if not (row.status == "published" and row.trust_tier == 2):
        blockers.append("not_public_tier_2")
    if row.nutrition_status != "complete":
        blockers.append("nutrition_incomplete")
    if not body.rights_confirmed:
        blockers.append("rights_not_confirmed")
    held = (
        await ctx.session.execute(text("select app.is_content_held('recipe', :i)"), {"i": recipe_id})
    ).scalar_one()
    if held:
        blockers.append("under_hold")
    if blockers:
        raise ApiError(
            409, "feature_blocked", "This recipe can't be featured yet", extra={"blockers": blockers}
        )
    await ctx.session.execute(text("update app.recipes set trust_tier = 3 where id = :i"), {"i": recipe_id})
    await _audit(ctx, "recipe.featured", "recipe", recipe_id, {"note": body.note})
    return Response(status_code=204)


@router.put("/profiles/{user_id}/verification", operation_id="adminSetVerification", status_code=204)
async def set_verification(ctx: TrustSafety, user_id: uuid.UUID, body: VerificationIn) -> Response:
    result = await ctx.session.execute(
        text("update app.public_profiles set verified_kind = :k, updated_at = now() where user_id = :u"),
        {"k": body.verified_kind, "u": user_id},
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        raise not_found("Profile")
    await _audit(
        ctx, "profile.verification", "public_profile", user_id, {"verified_kind": body.verified_kind}
    )
    return Response(status_code=204)


@router.delete("/restrictions/{restriction_id}", operation_id="adminLiftRestriction", status_code=204)
async def lift_restriction(ctx: TrustSafety, restriction_id: uuid.UUID) -> Response:
    result = await ctx.session.execute(
        text("update app.user_restrictions set lifted_at = now() where id = :i and lifted_at is null"),
        {"i": restriction_id},
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        raise not_found("Restriction")
    await _audit(ctx, "restriction.lifted", "user_restriction", restriction_id)
    return Response(status_code=204)
