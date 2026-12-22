"""App Attest / Play Integrity challenge flow (gap 4, D-024). Log-only until Cycle 3.

Verdicts come from pluggable verifiers. Until a platform verifier is implemented and configured,
the verdict is recorded as `unverified` and nothing is blocked (`ATTESTATION_ENFORCE=false`).
"""

import base64
import hashlib
import secrets
from datetime import timedelta
from typing import Literal, Protocol

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.ops import utcnow
from cookcircle_api.settings import get_settings

router = APIRouter(prefix="/v1/attestation", tags=["attestation"])

Verdict = Literal["valid", "invalid", "unverified"]


class Verifier(Protocol):
    async def verify(self, challenge: bytes, attestation: bytes, key_id: str | None) -> Verdict: ...


class NotConfigured:
    async def verify(self, challenge: bytes, attestation: bytes, key_id: str | None) -> Verdict:
        return "unverified"


def verifier_for(platform: str) -> Verifier:
    # Apple App Attest (CBOR + certificate chain to Apple's root) and Google Play Integrity
    # (server-side token decode) plug in here; tracked as task E14-T02.
    return NotConfigured()


class ChallengeOut(BaseModel):
    challenge: str
    expires_in: int


class VerifyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: Literal["ios", "android"]
    challenge: str = Field(max_length=200)
    attestation: str = Field(max_length=20000)
    key_id: str | None = Field(default=None, max_length=200)


class VerifyOut(BaseModel):
    verdict: Verdict
    enforced: bool


@router.post("/challenge", operation_id="attestationChallenge")
async def challenge(ctx: CtxDep) -> ChallengeOut:
    nonce = secrets.token_bytes(32)
    await ctx.session.execute(
        text("insert into app.attestation_challenges (nonce_hash, user_id, expires_at) values (:n, :u, :e)"),
        {"n": hashlib.sha256(nonce).hexdigest(), "u": ctx.user_id, "e": utcnow() + timedelta(minutes=5)},
    )
    return ChallengeOut(challenge=base64.urlsafe_b64encode(nonce).decode(), expires_in=300)


@router.post("/verify", operation_id="attestationVerify")
async def verify(ctx: CtxDep, body: VerifyIn) -> VerifyOut:
    try:
        nonce = base64.urlsafe_b64decode(body.challenge.encode())
        blob = base64.b64decode(body.attestation.encode(), validate=False)
    except ValueError as exc:
        raise ApiError(422, "invalid_encoding", "Attestation must be base64") from exc
    used = (
        await ctx.session.execute(
            text(
                "update app.attestation_challenges set used_at = now()"
                " where nonce_hash = :n and user_id = :u and used_at is null and expires_at > now()"
                " returning nonce_hash"
            ),
            {"n": hashlib.sha256(nonce).hexdigest(), "u": ctx.user_id},
        )
    ).first()
    if used is None:
        raise ApiError(409, "challenge_invalid", "Request a new challenge and try again", retryable=True)
    verdict = await verifier_for(body.platform).verify(nonce, blob, body.key_id)
    await ctx.session.execute(
        text(
            "insert into app.device_attestations (user_id, platform, key_id, verdict, expires_at)"
            " values (:u, :p, :k, :v, now() + interval '30 days')"
        ),
        {"u": ctx.user_id, "p": body.platform, "k": body.key_id, "v": verdict},
    )
    return VerifyOut(verdict=verdict, enforced=get_settings().attestation_enforce)


async def require_attested(ctx: CtxDep) -> None:
    """Dependency for Cycle 3 write endpoints (posting, commenting, following, DMs). Gap 4, T23."""
    if not get_settings().attestation_enforce:
        return
    ok = (
        await ctx.session.execute(
            text(
                "select 1 from app.device_attestations where user_id = :u and verdict = 'valid'"
                " and expires_at > now() limit 1"
            ),
            {"u": ctx.user_id},
        )
    ).first()
    if ok is None:
        raise ApiError(403, "attestation_required", "This action needs a verified app install")
