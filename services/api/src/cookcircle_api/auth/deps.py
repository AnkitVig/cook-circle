"""Request context: verified identity + one RLS-scoped transaction per request."""

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.auth.jwt import Claims, verify_token
from cookcircle_api.common.errors import ApiError
from cookcircle_api.db import scoped_session, set_rls_context


@dataclass
class Ctx:
    claims: Claims
    session: AsyncSession
    household_id: uuid.UUID
    status: str

    @property
    def user_id(self) -> uuid.UUID:
        return self.claims.user_id


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ApiError(401, "unauthorized", "Sign in to continue", headers={"WWW-Authenticate": "Bearer"})
    return authorization.split(" ", 1)[1].strip()


async def _load_account(session: AsyncSession, claims: Claims) -> tuple[uuid.UUID, str]:
    row = (
        await session.execute(
            text(
                "select p.status, m.household_id from app.profiles p"
                " left join app.household_members m on m.user_id = p.id and m.status = 'active'"
                " where p.id = :uid"
            ),
            {"uid": claims.user_id},
        )
    ).first()
    if row is None or row.household_id is None:
        # First request after sign-up, or after leaving a household: profile + household of one.
        meta = claims.raw.get("user_metadata") or {}
        hid = (
            await session.execute(
                text("select app.bootstrap_account(:name, :locale, :tz, :country)"),
                {
                    "name": meta.get("full_name") or meta.get("name"),
                    "locale": meta.get("locale"),
                    "tz": None,
                    "country": None,
                },
            )
        ).scalar_one()
        return hid, row.status if row else "active"
    return row.household_id, row.status


async def get_ctx(authorization: Annotated[str | None, Header()] = None) -> AsyncIterator[Ctx]:
    claims = await verify_token(_bearer(authorization))
    async with scoped_session(claims.user_id, None, claims.aal) as session:
        household_id, status = await _load_account(session, claims)
        if status in ("suspended", "deleted"):
            raise ApiError(403, "account_inactive", "This account is not active")
        await set_rls_context(session, claims.user_id, household_id, claims.aal)
        yield Ctx(claims=claims, session=session, household_id=household_id, status=status)


async def get_public_session() -> AsyncIterator[AsyncSession]:
    """Anonymous reads (published catalog, public pages). RLS sees no user."""
    async with scoped_session(None) as session:
        yield session


def require_staff(role: str) -> Callable[..., Awaitable[Ctx]]:
    async def dependency(ctx: Annotated[Ctx, Depends(get_ctx)]) -> Ctx:
        if ctx.claims.aal != "aal2":
            raise ApiError(403, "mfa_required", "Staff actions need a two-factor verified session")
        allowed = (await ctx.session.execute(text("select app.is_staff(:r)"), {"r": role})).scalar_one()
        if not allowed:
            raise ApiError(403, "forbidden", "You don't have access to this")
        return ctx

    return dependency


async def require_any_staff(ctx: Annotated[Ctx, Depends(get_ctx)]) -> Ctx:
    """Any staff role with an MFA session (for read-only, redacted views like system health)."""
    if ctx.claims.aal != "aal2":
        raise ApiError(403, "mfa_required", "Staff actions need a two-factor verified session")
    allowed = (
        await ctx.session.execute(
            text("select exists (select 1 from app.staff_roles where user_id = app.current_user_id())")
        )
    ).scalar_one()
    if not allowed:
        raise ApiError(403, "forbidden", "You don't have access to this")
    return ctx


CtxDep = Annotated[Ctx, Depends(get_ctx)]
PublicSession = Annotated[AsyncSession, Depends(get_public_session)]
