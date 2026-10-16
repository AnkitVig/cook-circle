"""Accounts, households, invites, preferences, targets, consent and privacy (FR-01, FR-02, FR-04, FR-11)."""

import uuid
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Response
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import DBAPIError

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common import crypto
from cookcircle_api.common.errors import ApiError, forbidden, not_found, problem_response
from cookcircle_api.common.ops import audit, emit, enqueue, utcnow
from cookcircle_api.common.ratelimit import enforce
from cookcircle_api.identity import schemas as s
from cookcircle_api.identity.models import (
    AgeGateBlock,
    DeviceToken,
    DietPreferences,
    Household,
    HouseholdInvite,
    HouseholdMember,
    NotificationPreference,
    NutritionTarget,
    PrivacyRequest,
    Profile,
    StaffRole,
    UserExclusion,
)
from cookcircle_api.identity.service import (
    current_consents,
    current_targets,
    implied_kcal,
    load_preferences,
    record_consents,
)
from cookcircle_api.settings import get_settings

router = APIRouter(prefix="/v1", tags=["identity"])


async def _profile(ctx: CtxDep) -> Profile:
    profile = await ctx.session.get(Profile, ctx.user_id)
    if profile is None:
        raise not_found("Profile")
    return profile


def _profile_out(p: Profile) -> s.ProfileOut:
    return s.ProfileOut(
        id=p.id,
        display_name=p.display_name,
        locale=p.locale,
        time_zone=p.time_zone,
        country=p.country,
        unit_system=p.unit_system,
        status=p.status,
        adult_attested=p.adult_attested_at is not None,
        onboarded=p.onboarded_at is not None,
    )


async def _household_out(ctx: CtxDep) -> s.HouseholdOut:
    hh = await ctx.session.get(Household, ctx.household_id)
    if hh is None:
        raise not_found("Household")
    rows = (
        await ctx.session.execute(
            text(
                "select m.user_id, m.role, m.joined_at, p.display_name from app.household_members m"
                " left join app.profiles p on p.id = m.user_id"
                " where m.household_id = :h and m.status = 'active' order by m.joined_at"
            ),
            {"h": ctx.household_id},
        )
    ).all()
    members = [
        s.MemberOut(
            user_id=r.user_id,
            display_name=r.display_name,
            role=r.role,
            joined_at=r.joined_at,
            is_me=r.user_id == ctx.user_id,
        )
        for r in rows
    ]
    my_role: Literal["owner", "member"] = next((m.role for m in members if m.is_me), "member")
    return s.HouseholdOut(
        id=hh.id,
        name=hh.name,
        default_servings=hh.default_servings,
        currency=hh.currency,
        time_zone=hh.time_zone,
        pantry_revision=hh.pantry_revision,
        my_role=my_role,
        members=members,
    )


def _targets_out(t: NutritionTarget | None) -> s.TargetsOut | None:
    if t is None:
        return None
    return s.TargetsOut.model_validate(
        {
            "mode": t.mode,
            "kcal": t.kcal,
            "protein_g": t.protein_g,
            "carb_g": t.carb_g,
            "fat_g": t.fat_g,
            "effective_from": t.effective_from,
            "implied_kcal": implied_kcal(t),
        }
    )


async def _preferences_out(ctx: CtxDep) -> s.Preferences:
    prefs = await load_preferences(ctx.session, ctx.user_id)
    shared = (
        await ctx.session.execute(
            select(UserExclusion.share_for_household_cooking)
            .where(UserExclusion.user_id == ctx.user_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    return s.Preferences.model_validate(
        {
            "diet_pattern": prefs.diet_pattern,
            "cuisines": prefs.cuisines,
            "exclusions": sorted(prefs.exclusions),
            "allergens": sorted(prefs.allergens),
            "disliked_ingredient_ids": sorted(prefs.disliked_ingredient_ids),
            "spice_level": prefs.spice_level,
            "share_exclusions_with_household": True if shared is None else shared,
        }
    )


@router.get("/me", operation_id="getMe")
async def get_me(ctx: CtxDep) -> s.MeOut:
    profile = await _profile(ctx)
    roles = (
        await ctx.session.execute(select(StaffRole.role).where(StaffRole.user_id == ctx.user_id))
    ).scalars()
    deletion = (
        await ctx.session.execute(
            select(PrivacyRequest.due_at).where(
                PrivacyRequest.user_id == ctx.user_id,
                PrivacyRequest.kind == "delete_account",
                PrivacyRequest.status == "pending",
            )
        )
    ).scalar_one_or_none()
    return s.MeOut(
        profile=_profile_out(profile),
        household=await _household_out(ctx),
        preferences=await _preferences_out(ctx),
        targets=_targets_out(await current_targets(ctx.session, ctx.user_id)),
        consents=s.ConsentState(**await current_consents(ctx.session, ctx.user_id)),
        staff_roles=sorted(roles),
        pending_deletion_at=deletion,
    )


@router.patch("/me/profile", operation_id="updateProfile")
async def update_profile(ctx: CtxDep, body: s.ProfilePatch) -> s.ProfileOut:
    profile = await _profile(ctx)
    for field in ("display_name", "locale", "time_zone", "country", "unit_system"):
        value = getattr(body, field)
        if value is not None:
            setattr(profile, field, value)
    if body.onboarded and profile.onboarded_at is None:
        profile.onboarded_at = utcnow()
    return _profile_out(profile)


@router.post("/me/age-attestation", operation_id="attestAge", response_model=s.ProfileOut)
async def attest_age(ctx: CtxDep, body: s.AgeAttestation) -> s.ProfileOut | JSONResponse:
    """Neutral age screen (gap 14, A01). Stores only the attestation time, never the birth year."""
    install = crypto.digest(body.install_id, "install")
    block = await ctx.session.get(AgeGateBlock, install)
    if block and block.blocked_until > utcnow():
        raise ApiError(403, "age_gate_locked", "CookCircle is for adults 18 and over")
    # Conservative: someone born in this year minus 18 may not have had their birthday yet.
    if date.today().year - body.birth_year <= 18:
        ctx.session.add(AgeGateBlock(install_hash=install, blocked_until=utcnow() + timedelta(hours=24)))
        await ctx.session.flush()
        # Returned, not raised, so the 24 h lockout commits with the response (T38).
        return problem_response(ApiError(403, "under_age", "CookCircle is for adults 18 and over"))
    profile = await _profile(ctx)
    profile.adult_attested_at = profile.adult_attested_at or utcnow()
    return _profile_out(profile)


@router.put("/me/preferences", operation_id="updatePreferences")
async def update_preferences(ctx: CtxDep, body: s.Preferences) -> s.Preferences:
    row = await ctx.session.get(DietPreferences, ctx.user_id)
    if row is None:
        row = DietPreferences(user_id=ctx.user_id)
        ctx.session.add(row)
    row.diet_pattern = body.diet_pattern
    row.preferred_cuisines = list(body.cuisines)
    row.disliked_ingredient_ids = list(body.disliked_ingredient_ids)
    row.spice_level = body.spice_level
    row.version = (row.version or 0) + 1
    await ctx.session.execute(
        delete(UserExclusion).where(
            UserExclusion.user_id == ctx.user_id, UserExclusion.kind.in_(("allergen", "exclusion"))
        )
    )
    for kind, values in (("allergen", body.allergens), ("exclusion", body.exclusions)):
        for value in sorted(set(values)):
            ctx.session.add(
                UserExclusion(
                    user_id=ctx.user_id,
                    kind=kind,
                    value=value,
                    share_for_household_cooking=body.share_exclusions_with_household,
                )
            )
    await ctx.session.flush()
    await emit(
        ctx.session, "preferences.changed", {"user_id": str(ctx.user_id)}, household_id=ctx.household_id
    )
    return body


@router.put("/me/targets", operation_id="updateTargets")
async def update_targets(ctx: CtxDep, body: s.TargetsIn) -> s.TargetsOut:
    """Close the current version and open a new one; past logs keep their targets (FR-04)."""
    now = utcnow()
    current = await current_targets(ctx.session, ctx.user_id)
    if current is not None:
        current.effective_to = now
        await ctx.session.flush()
    custom = body.mode == "custom"
    if custom and body.kcal is None:
        raise ApiError(422, "kcal_required", "Set a calorie target or choose another option")
    new = NutritionTarget(
        user_id=ctx.user_id,
        mode=body.mode,
        kcal=body.kcal if custom else None,
        protein_g=body.protein_g if custom else None,
        carb_g=body.carb_g if custom else None,
        fat_g=body.fat_g if custom else None,
        effective_from=now,
    )
    ctx.session.add(new)
    await ctx.session.flush()
    out = _targets_out(new)
    assert out is not None
    return out


@router.put("/me/consents", operation_id="updateConsents")
async def update_consents(ctx: CtxDep, body: s.ConsentState) -> s.ConsentState:
    await record_consents(ctx.session, ctx.user_id, body.model_dump())
    await ctx.session.flush()
    return s.ConsentState(**await current_consents(ctx.session, ctx.user_id))


# ---- Household ----------------------------------------------------------------------------


@router.get("/household", operation_id="getHousehold")
async def get_household(ctx: CtxDep) -> s.HouseholdOut:
    return await _household_out(ctx)


async def _require_owner(ctx: CtxDep) -> None:
    is_owner = (
        await ctx.session.execute(text("select app.is_household_owner(:h)"), {"h": ctx.household_id})
    ).scalar()
    if not is_owner:
        raise forbidden("Only the household owner can do this")


@router.patch("/household", operation_id="updateHousehold")
async def update_household(ctx: CtxDep, body: s.HouseholdPatch) -> s.HouseholdOut:
    await _require_owner(ctx)
    hh = await ctx.session.get(Household, ctx.household_id)
    assert hh is not None
    if body.name is not None:
        hh.name = body.name
    if body.default_servings is not None:
        hh.default_servings = body.default_servings
    hh.version += 1
    await ctx.session.flush()
    return await _household_out(ctx)


@router.post("/household/invites", operation_id="createInvite", status_code=201)
async def create_invite(ctx: CtxDep, body: s.InviteIn) -> s.InviteCreated:
    await _require_owner(ctx)
    await enforce(ctx.session, "household.invite", str(ctx.user_id))
    settings = get_settings()
    token, code = crypto.new_token(), crypto.new_invite_code()
    invite = HouseholdInvite(
        household_id=ctx.household_id,
        email_digest=crypto.email_digest(body.email),
        token_hash=crypto.digest(token, "invite"),
        code_hash=crypto.digest(code, "invite_code"),
        invited_by=ctx.user_id,
        expires_at=utcnow() + timedelta(days=settings.invite_ttl_days),
    )
    ctx.session.add(invite)
    await ctx.session.flush()
    url = f"{settings.web_base_url}/invite/{token}"
    # The raw address and token travel only in this one email job, then the job row is deleted.
    await enqueue(
        ctx.session,
        "email.invite",
        {"to": body.email, "url": url, "code": code, "invite_id": str(invite.id)},
        dedupe_key=f"invite:{invite.id}",
    )
    await audit(
        ctx.session,
        actor_id=ctx.user_id,
        role="user",
        action="invite.create",
        resource_type="household",
        resource_id=str(ctx.household_id),
    )
    return s.InviteCreated(id=invite.id, code=code, url=url, expires_at=invite.expires_at)


@router.get("/household/invites", operation_id="listInvites")
async def list_invites(ctx: CtxDep) -> list[s.InviteOut]:
    await _require_owner(ctx)
    rows = (
        await ctx.session.execute(
            select(HouseholdInvite)
            .where(HouseholdInvite.household_id == ctx.household_id)
            .order_by(HouseholdInvite.created_at.desc())
        )
    ).scalars()
    return [
        s.InviteOut(id=i.id, expires_at=i.expires_at, accepted_at=i.accepted_at, revoked_at=i.revoked_at)
        for i in rows
    ]


@router.delete("/household/invites/{invite_id}", operation_id="revokeInvite", status_code=204)
async def revoke_invite(ctx: CtxDep, invite_id: uuid.UUID) -> Response:
    await _require_owner(ctx)
    result = await ctx.session.execute(
        update(HouseholdInvite)
        .where(HouseholdInvite.id == invite_id, HouseholdInvite.household_id == ctx.household_id)
        .values(revoked_at=utcnow())
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        raise not_found("Invite")
    return Response(status_code=204)


@router.post("/invites/accept", operation_id="acceptInvite")
async def accept_invite(ctx: CtxDep, body: s.AcceptInvite) -> s.HouseholdOut:
    """Explicit acceptance only (FR-02). Codes are rate limited because they are short."""
    if bool(body.token) == bool(body.code):
        raise ApiError(422, "token_or_code", "Provide either the invite link token or the code")
    await enforce(ctx.session, "invite.accept", str(ctx.user_id))
    by_code = body.code is not None
    value = crypto.normalize_code(body.code) if body.code else (body.token or "")
    digest = crypto.digest(value, "invite_code" if by_code else "invite")
    try:
        async with ctx.session.begin_nested():
            hid = (
                await ctx.session.execute(
                    text("select app.accept_invite(:d, :c)"), {"d": digest, "c": by_code}
                )
            ).scalar_one()
    except DBAPIError as exc:
        message = str(exc.orig)
        if "transfer ownership" in message:
            raise ApiError(
                409, "transfer_ownership_first", "Make someone else the owner before you leave"
            ) from exc
        raise ApiError(404, "invite_invalid", "This invite has expired or was already used") from exc
    ctx.household_id = hid
    await ctx.session.execute(text("select set_config('app.household_id', :h, true)"), {"h": str(hid)})
    await emit(ctx.session, "household.member_joined", {"user_id": str(ctx.user_id)}, household_id=hid)
    return await _household_out(ctx)


@router.delete("/household/members/{user_id}", operation_id="removeMember", status_code=204)
async def remove_member(ctx: CtxDep, user_id: uuid.UUID) -> Response:
    """Removed members lose access immediately but keep their private history (FR-02)."""
    await _require_owner(ctx)
    if user_id == ctx.user_id:
        raise ApiError(422, "use_leave", "Use leave household to remove yourself")
    result = await ctx.session.execute(
        update(HouseholdMember)
        .where(
            HouseholdMember.household_id == ctx.household_id,
            HouseholdMember.user_id == user_id,
            HouseholdMember.status == "active",
        )
        .values(status="removed", left_at=utcnow())
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        raise not_found("Member")
    await audit(
        ctx.session,
        actor_id=ctx.user_id,
        role="user",
        action="member.remove",
        resource_type="household",
        resource_id=str(ctx.household_id),
        delta={"removed": str(user_id)},
    )
    await emit(ctx.session, "household.member_left", {"user_id": str(user_id)}, household_id=ctx.household_id)
    return Response(status_code=204)


@router.post("/household/transfer-ownership", operation_id="transferOwnership")
async def transfer_ownership(ctx: CtxDep, body: s.TransferOwnership) -> s.HouseholdOut:
    await _require_owner(ctx)
    target = (
        await ctx.session.execute(
            select(HouseholdMember).where(
                HouseholdMember.household_id == ctx.household_id,
                HouseholdMember.user_id == body.user_id,
                HouseholdMember.status == "active",
            )
        )
    ).scalar_one_or_none()
    if target is None or body.user_id == ctx.user_id:
        raise not_found("Member")
    target.role = "owner"
    await ctx.session.flush()
    await ctx.session.execute(
        update(HouseholdMember)
        .where(HouseholdMember.household_id == ctx.household_id, HouseholdMember.user_id == ctx.user_id)
        .values(role="member")
    )
    await audit(
        ctx.session,
        actor_id=ctx.user_id,
        role="user",
        action="household.transfer",
        resource_type="household",
        resource_id=str(ctx.household_id),
        delta={"to": str(body.user_id)},
    )
    return await _household_out(ctx)


@router.post("/household/leave", operation_id="leaveHousehold", status_code=204)
async def leave_household(ctx: CtxDep) -> Response:
    """The last owner cannot leave others behind without transferring first (FR-02)."""
    members = (
        (
            await ctx.session.execute(
                select(HouseholdMember).where(
                    HouseholdMember.household_id == ctx.household_id, HouseholdMember.status == "active"
                )
            )
        )
        .scalars()
        .all()
    )
    if len(members) == 1:
        raise ApiError(422, "only_member", "You're the only member; this is already your own kitchen")
    me = next(m for m in members if m.user_id == ctx.user_id)
    other_owner = any(m.role == "owner" and m.user_id != ctx.user_id for m in members)
    if me.role == "owner" and not other_owner:
        raise ApiError(409, "transfer_ownership_first", "Make someone else the owner before you leave")
    me.status, me.left_at = "left", utcnow()
    await ctx.session.flush()
    await emit(
        ctx.session, "household.member_left", {"user_id": str(ctx.user_id)}, household_id=ctx.household_id
    )
    return Response(status_code=204)


# ---- Privacy: deletion and export (FR-01, §14, App Store 5.1.1(v)) ------------------------


@router.post("/me/deletion", operation_id="requestAccountDeletion", status_code=202)
async def request_deletion(ctx: CtxDep) -> s.PrivacyRequestOut:
    """Starts deletion. Cancellable for a short grace period, then the worker deletes."""
    existing = (
        await ctx.session.execute(
            select(PrivacyRequest).where(
                PrivacyRequest.user_id == ctx.user_id,
                PrivacyRequest.kind == "delete_account",
                PrivacyRequest.status == "pending",
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        due = utcnow() + timedelta(days=get_settings().deletion_grace_days)
        existing = PrivacyRequest(user_id=ctx.user_id, kind="delete_account", due_at=due)
        ctx.session.add(existing)
        await ctx.session.flush()
        await enqueue(
            ctx.session,
            "privacy.delete_account",
            {"request_id": str(existing.id), "user_id": str(ctx.user_id)},
            dedupe_key=f"delete:{existing.id}",
            delay=due - utcnow(),
        )
        profile = await _profile(ctx)
        profile.status = "deleting"
    return _privacy_out(existing)


@router.delete("/me/deletion", operation_id="cancelAccountDeletion", status_code=204)
async def cancel_deletion(ctx: CtxDep) -> Response:
    result = await ctx.session.execute(
        update(PrivacyRequest)
        .where(
            PrivacyRequest.user_id == ctx.user_id,
            PrivacyRequest.kind == "delete_account",
            PrivacyRequest.status == "pending",
        )
        .values(status="cancelled", completed_at=utcnow())
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        raise not_found("Deletion request")
    profile = await _profile(ctx)
    profile.status = "active"
    return Response(status_code=204)


@router.post("/me/export", operation_id="requestExport", status_code=202)
async def request_export(ctx: CtxDep) -> s.PrivacyRequestOut:
    req = PrivacyRequest(user_id=ctx.user_id, kind="export", due_at=utcnow() + timedelta(days=30))
    ctx.session.add(req)
    await ctx.session.flush()
    await enqueue(
        ctx.session,
        "privacy.export",
        {"request_id": str(req.id), "user_id": str(ctx.user_id), "household_id": str(ctx.household_id)},
        dedupe_key=f"export:{req.id}",
    )
    return _privacy_out(req)


@router.get("/me/privacy-requests", operation_id="listPrivacyRequests")
async def list_privacy_requests(ctx: CtxDep) -> list[s.PrivacyRequestOut]:
    rows = (
        await ctx.session.execute(
            select(PrivacyRequest)
            .where(PrivacyRequest.user_id == ctx.user_id)
            .order_by(PrivacyRequest.requested_at.desc())
        )
    ).scalars()
    return [_privacy_out(r) for r in rows]


def _privacy_out(r: PrivacyRequest) -> s.PrivacyRequestOut:
    return s.PrivacyRequestOut.model_validate(
        {
            "id": r.id,
            "kind": r.kind,
            "status": r.status,
            "requested_at": r.requested_at,
            "due_at": r.due_at,
            "completed_at": r.completed_at,
        }
    )


# ---- Devices and notifications ------------------------------------------------------------


@router.post("/me/device-tokens", operation_id="registerDeviceToken", status_code=204)
async def register_device_token(ctx: CtxDep, body: s.DeviceTokenIn) -> Response:
    await ctx.session.execute(
        text(
            "insert into app.device_tokens (user_id, token, platform) values (:u, :t, :p)"
            " on conflict (token) do update set last_seen_at = now(), disabled_at = null"
            " where app.device_tokens.user_id = :u"
        ),
        {"u": ctx.user_id, "t": body.token, "p": body.platform},
    )
    return Response(status_code=204)


@router.delete("/me/device-tokens/{token}", operation_id="removeDeviceToken", status_code=204)
async def remove_device_token(ctx: CtxDep, token: str) -> Response:
    await ctx.session.execute(
        delete(DeviceToken).where(DeviceToken.user_id == ctx.user_id, DeviceToken.token == token)
    )
    return Response(status_code=204)


@router.get("/me/notification-preferences", operation_id="getNotificationPreferences")
async def get_notification_prefs(ctx: CtxDep) -> list[s.NotificationPref]:
    rows = (
        await ctx.session.execute(
            select(NotificationPreference).where(NotificationPreference.user_id == ctx.user_id)
        )
    ).scalars()
    return [
        s.NotificationPref.model_validate(
            {
                "kind": r.kind,
                "channel": r.channel,
                "enabled": r.enabled,
                "quiet_start": r.quiet_start,
                "quiet_end": r.quiet_end,
            }
        )
        for r in rows
    ]


@router.put("/me/notification-preferences", operation_id="updateNotificationPreferences")
async def put_notification_prefs(ctx: CtxDep, body: list[s.NotificationPref]) -> list[s.NotificationPref]:
    await ctx.session.execute(
        delete(NotificationPreference).where(NotificationPreference.user_id == ctx.user_id)
    )
    for p in body:
        ctx.session.add(NotificationPreference(user_id=ctx.user_id, **p.model_dump()))
    await ctx.session.flush()
    return body
