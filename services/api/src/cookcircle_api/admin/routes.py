"""Staff operations: kill switches, health, staff roles (FR-12, D-023, D-041).

Every route needs an MFA (aal2) staff session; every change is audited.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from cookcircle_api.auth.deps import Ctx, require_any_staff, require_staff
from cookcircle_api.common.errors import not_found
from cookcircle_api.common.ops import audit
from cookcircle_api.common.switches import DEFAULTS, load_switches, reset_cache
from cookcircle_api.settings import get_settings

router = APIRouter(prefix="/v1/admin", tags=["admin"])
Admin = Annotated[Ctx, Depends(require_staff("admin"))]
AnyStaff = Annotated[Ctx, Depends(require_any_staff)]


class SwitchOut(BaseModel):
    key: str
    enabled: bool
    default: bool
    reason: str | None
    updated_at: datetime | None


class SwitchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    reason: str = Field(min_length=3, max_length=300)


class HealthOut(BaseModel):
    environment: str
    integrations: dict[str, bool]
    pending_jobs: int
    dead_jobs: int
    outbox_backlog: int
    oldest_outbox_seconds: float | None


class StaffRoleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: uuid.UUID
    role: Literal["editor", "nutrition_reviewer", "support", "trust_safety", "admin"]


@router.get("/switches", operation_id="adminListSwitches")
async def list_switches(ctx: Admin) -> list[SwitchOut]:
    values = await load_switches(ctx.session, fresh=True)
    rows = {
        r.key: r
        for r in (
            await ctx.session.execute(text("select key, reason, updated_at from app.feature_switches"))
        ).all()
    }
    return [
        SwitchOut(
            key=k,
            enabled=v,
            default=DEFAULTS.get(k, False),
            reason=rows[k].reason if k in rows else None,
            updated_at=rows[k].updated_at if k in rows else None,
        )
        for k, v in sorted(values.items())
    ]


@router.put("/switches/{key}", operation_id="adminSetSwitch")
async def set_switch(ctx: Admin, key: str, body: SwitchIn) -> SwitchOut:
    if key not in DEFAULTS:
        raise not_found("Switch")
    await ctx.session.execute(
        text(
            "insert into app.feature_switches (key, enabled, reason, updated_by, updated_at)"
            " values (:k, :e, :r, :u, now())"
            " on conflict (key) do update set enabled = :e, reason = :r, updated_by = :u, updated_at = now()"
        ),
        {"k": key, "e": body.enabled, "r": body.reason, "u": ctx.user_id},
    )
    await audit(
        ctx.session,
        actor_id=ctx.user_id,
        role="admin",
        action="switch.set",
        resource_type="feature_switch",
        resource_id=key,
        delta={"enabled": body.enabled, "reason": body.reason},
    )
    reset_cache()
    return SwitchOut(
        key=key, enabled=body.enabled, default=DEFAULTS[key], reason=body.reason, updated_at=None
    )


@router.get("/health", operation_id="adminHealth")
async def health(ctx: AnyStaff) -> HealthOut:
    """Redacted service health: counts only, no payloads (FR-12)."""
    row = (
        await ctx.session.execute(
            text(
                "select"
                " (select count(*) from app.jobs where status = 'pending') as pending,"
                " (select count(*) from app.jobs where status = 'dead') as dead,"
                " (select count(*) from app.outbox_events where processed_at is null) as backlog,"
                " (select extract(epoch from now() - min(created_at)) from app.outbox_events"
                "   where processed_at is null) as oldest"
            )
        )
    ).one()
    settings = get_settings()
    return HealthOut(
        environment=settings.environment,
        integrations=settings.integrations(),
        pending_jobs=row.pending,
        dead_jobs=row.dead,
        outbox_backlog=row.backlog,
        oldest_outbox_seconds=float(row.oldest) if row.oldest is not None else None,
    )


class StaffMemberOut(BaseModel):
    user_id: uuid.UUID
    display_name: str | None
    role: str
    granted_at: datetime
    granted_by: uuid.UUID | None


@router.get("/staff-roles", operation_id="adminListStaffRoles")
async def list_roles(ctx: Admin) -> list[StaffMemberOut]:
    rows = (
        await ctx.session.execute(
            text(
                "select s.user_id, p.display_name, s.role, s.granted_at, s.granted_by from app.staff_roles s"
                " left join app.profiles p on p.id = s.user_id order by s.role, s.granted_at"
            )
        )
    ).all()
    return [StaffMemberOut.model_validate(dict(r._mapping)) for r in rows]


@router.post("/staff-roles", operation_id="adminGrantStaffRole", status_code=204)
async def grant_role(ctx: Admin, body: StaffRoleIn) -> Response:
    await ctx.session.execute(
        text(
            "insert into app.staff_roles (user_id, role, granted_by) values (:u, :r, :g) on conflict do nothing"
        ),
        {"u": body.user_id, "r": body.role, "g": ctx.user_id},
    )
    await audit(
        ctx.session,
        actor_id=ctx.user_id,
        role="admin",
        action="staff.grant",
        resource_type="staff_role",
        resource_id=str(body.user_id),
        delta={"role": body.role},
    )
    return Response(status_code=204)


@router.delete("/staff-roles/{user_id}/{role}", operation_id="adminRevokeStaffRole", status_code=204)
async def revoke_role(ctx: Admin, user_id: uuid.UUID, role: str) -> Response:
    await ctx.session.execute(
        text("delete from app.staff_roles where user_id = :u and role = :r"), {"u": user_id, "r": role}
    )
    await audit(
        ctx.session,
        actor_id=ctx.user_id,
        role="admin",
        action="staff.revoke",
        resource_type="staff_role",
        resource_id=str(user_id),
        delta={"role": role},
    )
    return Response(status_code=204)
