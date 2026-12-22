"""Single-use invite links for circles and gatherings (spec 020 R5; T57).

A link carries a random token that is shown once; only its HMAC digest is stored. Redemption runs
in a definer function that refuses used, expired, revoked and blocked-pair links with the same
neutral 404 `invite_invalid`, so a link never reveals why it failed.
"""

import secrets
import uuid

from fastapi import APIRouter, Response
from sqlalchemy import text

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common import crypto
from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.ratelimit import enforce
from cookcircle_api.common.switches import is_enabled
from cookcircle_api.social import circle_schemas as cs
from cookcircle_api.social.common import (
    CIRCLES,
    GATHERINGS,
    SOCIAL,
    Attested,
    SocialOn,
    db_rule,
    feature_disabled,
    my_profile,
)

router = APIRouter(prefix="/v1", tags=["invites"], dependencies=[SocialOn])

PURPOSE = "social_invite"


async def create_link(ctx: CtxDep, target_kind: str, target_id: uuid.UUID) -> cs.InviteLinkOut:
    """Caller must be the circle's owner/admin or the gathering's host (checked by RLS on insert)."""
    await enforce(ctx.session, "social.invite", str(ctx.user_id))
    token = secrets.token_urlsafe(32)
    row = (
        await ctx.session.execute(
            text(
                "insert into app.social_invites (target_kind, target_id, created_by, token_hash)"
                " values (:k, :t, :me, :h) returning id, expires_at"
            ),
            {"k": target_kind, "t": target_id, "me": ctx.user_id, "h": crypto.digest(token, PURPOSE)},
        )
    ).one()
    return cs.InviteLinkOut(id=row.id, token=token, path=f"/join/{token}", expires_at=row.expires_at)


@router.post("/invites/redeem", operation_id="redeemInvite", dependencies=[Attested])
async def redeem(ctx: CtxDep, body: cs.RedeemIn) -> cs.RedeemOut:
    """Join a circle, or become a guest of a gathering (who then waits for the host's approval)."""
    await enforce(ctx.session, "social.redeem", str(ctx.user_id))
    await my_profile(ctx.session, ctx.user_id)
    row = (
        await db_rule(
            ctx.session,
            "select target_kind, target_id from app.redeem_social_invite(:h)",
            {"h": crypto.digest(body.token.strip(), PURPOSE)},
        )
    ).one()
    needed = CIRCLES if row.target_kind == "circle" else GATHERINGS
    if not (await is_enabled(ctx.session, SOCIAL) and await is_enabled(ctx.session, needed)):
        raise feature_disabled()
    return cs.RedeemOut(target_kind=row.target_kind, target_id=row.target_id)


@router.delete("/invites/{invite_id}", operation_id="revokeInvite", status_code=204)
async def revoke(ctx: CtxDep, invite_id: uuid.UUID) -> Response:
    done = (
        await ctx.session.execute(
            text(
                "update app.social_invites set revoked_at = now()"
                " where id = :i and created_by = :me and redeemed_at is null and revoked_at is null returning id"
            ),
            {"i": invite_id, "me": ctx.user_id},
        )
    ).first()
    if done is None:
        raise ApiError(404, "not_found", "Invite not found")
    return Response(status_code=204)
