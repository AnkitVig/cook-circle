"""Database engines, base model and RLS-scoped sessions (D-022, D-094, D-095)."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime

from sqlalchemy import DateTime, MetaData, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from cookcircle_api.settings import get_settings

APP_SCHEMA = "app"

NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(schema=APP_SCHEMA, naming_convention=NAMING)


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )


def timestamp_now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def apply_server_defaults(metadata: MetaData) -> None:
    """Mirror simple Python-side defaults as database defaults.

    SQL functions, the worker and staff tools insert rows without the ORM, so every literal
    default must also exist in the database.
    """
    from sqlalchemy import Boolean, DefaultClause
    from sqlalchemy.dialects.postgresql import ARRAY, JSONB
    from sqlalchemy.sql.schema import CallableColumnDefault, ScalarElementColumnDefault

    for table in metadata.tables.values():
        for column in table.columns:
            if column.server_default is not None or column.default is None:
                continue
            default = column.default
            if isinstance(default, ScalarElementColumnDefault):
                value = default.arg
                if isinstance(column.type, Boolean):
                    DefaultClause(text("true" if value else "false"))._set_parent(column)
                elif isinstance(value, str):
                    DefaultClause(text("'" + value.replace("'", "''") + "'"))._set_parent(column)
                else:
                    DefaultClause(text(str(value)))._set_parent(column)
            elif isinstance(default, CallableColumnDefault):
                if isinstance(column.type, ARRAY):
                    DefaultClause(text("'{}'"))._set_parent(column)
                elif isinstance(column.type, JSONB):
                    DefaultClause(text("'{}'::jsonb"))._set_parent(column)


_engines: dict[str, AsyncEngine] = {}


def engine_for(url: str) -> AsyncEngine:
    if url not in _engines:
        _engines[url] = create_async_engine(
            url, pool_pre_ping=True, pool_size=get_settings().db_pool_size, hide_parameters=True
        )
    return _engines[url]


def api_engine() -> AsyncEngine:
    return engine_for(get_settings().database_url)


def worker_engine() -> AsyncEngine:
    return engine_for(get_settings().worker_database_url)


async def dispose_engines() -> None:
    for engine in _engines.values():
        await engine.dispose()
    _engines.clear()


async def set_rls_context(
    session: AsyncSession,
    user_id: uuid.UUID | None,
    household_id: uuid.UUID | None = None,
    aal: str | None = None,
) -> None:
    """Transaction-local settings read by `app.current_user_id()` and friends.

    `set_config(..., true)` scopes values to the current transaction, so a pooled
    connection can never carry one user's identity into another request (D-022).
    """
    await session.execute(
        text(
            "select set_config('app.user_id', :uid, true),"
            " set_config('app.household_id', :hid, true),"
            " set_config('app.aal', :aal, true)"
        ),
        {
            "uid": str(user_id) if user_id else "",
            "hid": str(household_id) if household_id else "",
            "aal": aal or "",
        },
    )


@asynccontextmanager
async def scoped_session(
    user_id: uuid.UUID | None,
    household_id: uuid.UUID | None = None,
    aal: str | None = None,
    engine: AsyncEngine | None = None,
) -> AsyncIterator[AsyncSession]:
    """One transaction with RLS context; commits on success, rolls back on error."""
    maker = async_sessionmaker(engine or api_engine(), expire_on_commit=False)
    async with maker() as session, session.begin():
        await set_rls_context(session, user_id, household_id, aal)
        yield session


@asynccontextmanager
async def worker_session() -> AsyncIterator[AsyncSession]:
    """Session for the worker role (BYPASSRLS, D-094). Never used for HTTP traffic."""
    maker = async_sessionmaker(worker_engine(), expire_on_commit=False)
    async with maker() as session, session.begin():
        yield session
