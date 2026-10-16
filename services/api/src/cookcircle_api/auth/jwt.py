"""Access-token verification against the issuer's JWKS (D-021).

Checks signature, algorithm allow-list, issuer, audience, expiry and subject. The JWKS is
cached and refreshed when a token carries an unknown key id (key rotation).
"""

import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx
import jwt
from jwt import PyJWK

from cookcircle_api.common.errors import ApiError
from cookcircle_api.settings import Settings, get_settings


@dataclass(frozen=True)
class Claims:
    user_id: uuid.UUID
    email: str | None
    aal: str
    session_id: str | None
    raw: dict[str, Any] = field(repr=False)


def _unauthorized(detail: str) -> ApiError:
    return ApiError(
        401, "unauthorized", "Sign in again to continue", detail, headers={"WWW-Authenticate": "Bearer"}
    )


class JWKSCache:
    REFRESH_SECONDS = 600.0
    MIN_REFETCH_SECONDS = 30.0

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._keys: dict[str, PyJWK] = {}
        self._fetched_at = 0.0

    def _load(self, document: dict[str, Any]) -> None:
        keys = {}
        for jwk in document.get("keys", []):
            if jwk.get("use", "sig") == "sig" and "kid" in jwk:
                keys[jwk["kid"]] = PyJWK(jwk)
        self._keys = keys
        self._fetched_at = time.monotonic()

    async def _refresh(self) -> None:
        if self.settings.jwt_jwks_json:
            self._load(json.loads(self.settings.jwt_jwks_json))
            return
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(self.settings.jwks_url)
            response.raise_for_status()
            self._load(response.json())

    async def key_for(self, kid: str) -> PyJWK:
        stale = time.monotonic() - self._fetched_at > self.REFRESH_SECONDS
        if stale or (
            kid not in self._keys and time.monotonic() - self._fetched_at > self.MIN_REFETCH_SECONDS
        ):
            try:
                await self._refresh()
            except (httpx.HTTPError, ValueError) as exc:
                if not self._keys:
                    raise ApiError(
                        503, "auth_unavailable", "Sign-in is temporarily unavailable", retryable=True
                    ) from exc
        key = self._keys.get(kid)
        if key is None:
            raise _unauthorized("unknown signing key")
        return key


_cache: JWKSCache | None = None


def jwks_cache() -> JWKSCache:
    global _cache
    if _cache is None:
        _cache = JWKSCache(get_settings())
    return _cache


def reset_jwks_cache() -> None:
    global _cache
    _cache = None


async def verify_token(token: str) -> Claims:
    settings = get_settings()
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise _unauthorized("malformed token") from exc
    alg = header.get("alg")
    if alg not in settings.jwt_algorithms:
        raise _unauthorized("algorithm not allowed")
    kid = header.get("kid")
    if not kid:
        raise _unauthorized("missing key id")
    key = await jwks_cache().key_for(kid)
    try:
        payload = jwt.decode(
            token,
            key=key.key,
            algorithms=[alg],
            audience=settings.jwt_audience,
            issuer=settings.issuer,
            options={"require": ["exp", "iat", "sub", "aud", "iss"]},
            leeway=30,
        )
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("token expired") from exc
    except jwt.PyJWTError as exc:
        raise _unauthorized("invalid token") from exc
    if payload.get("role") not in (None, "authenticated"):
        raise _unauthorized("unexpected role")
    try:
        user_id = uuid.UUID(payload["sub"])
    except ValueError as exc:
        raise _unauthorized("invalid subject") from exc
    return Claims(
        user_id=user_id,
        email=payload.get("email"),
        aal=payload.get("aal", "aal1"),
        session_id=payload.get("session_id"),
        raw=payload,
    )
