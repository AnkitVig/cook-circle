"""Kitchen: count diary entries that depend on a cook batch, without exposing them (D-113).

Undoing a cook must tell the cook how many diary entries still reference the batch, but intake
is private (constitution II) and RLS hides other members' rows. This SECURITY DEFINER function
returns only a count, only for a batch in a household the caller actively belongs to. Additive:
no table changes.

Revision ID: 0005
Revises: 0003
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
create or replace function app.cook_dependent_intake_count(p_cook_event_id uuid)
  returns integer language sql stable security definer set search_path = app, pg_temp as
$$ select count(*)::int
     from app.intake_entries e
     join app.cook_events c on c.id = e.cook_event_id
    where e.cook_event_id = p_cook_event_id
      and e.status = 'active'
      and app.is_household_member(c.household_id) $$
"""
    )
    op.execute("revoke all on function app.cook_dependent_intake_count(uuid) from public")
    op.execute("grant execute on function app.cook_dependent_intake_count(uuid) to cookcircle_app")


def downgrade() -> None:
    op.execute("drop function if exists app.cook_dependent_intake_count(uuid)")
