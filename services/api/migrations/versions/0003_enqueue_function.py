"""Insert-only job enqueue for the API role.

`INSERT ... ON CONFLICT` needs SELECT visibility under RLS, which the API role must not have
on the job queue. This SECURITY DEFINER function only inserts (deduplicated) and returns nothing.

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
create or replace function app.enqueue_job(
  p_kind text, p_payload jsonb, p_dedupe_key text, p_available_at timestamptz)
  returns void language sql security definer set search_path = app, pg_temp as
$$ insert into app.jobs (kind, payload, dedupe_key, available_at)
   values (p_kind, p_payload, p_dedupe_key, coalesce(p_available_at, now()))
   on conflict (dedupe_key) do nothing $$
"""
    )
    op.execute("revoke all on function app.enqueue_job(text, jsonb, text, timestamptz) from public")
    op.execute("grant execute on function app.enqueue_job(text, jsonb, text, timestamptz) to cookcircle_app")


def downgrade() -> None:
    op.execute("drop function if exists app.enqueue_job(text, jsonb, text, timestamptz)")
