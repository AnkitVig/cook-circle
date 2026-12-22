"""Tighten intake_revisions: a revision can only be written for the caller's own entry.

Follow-up from the privacy review of E06 (D-119).

Revision ID: 0007
Revises: 0006
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OWNED = (
    "exists (select 1 from app.intake_entries e where e.id = intake_entry_id"
    " and e.user_id = app.current_user_id())"
)


def upgrade() -> None:
    op.execute("drop policy if exists intake_rev_own on app.intake_revisions")
    op.execute(
        f"create policy intake_rev_own on app.intake_revisions for all using ({OWNED})"
        f" with check (actor_id = app.current_user_id() and {OWNED})"
    )


def downgrade() -> None:
    op.execute("drop policy if exists intake_rev_own on app.intake_revisions")
    op.execute(
        f"create policy intake_rev_own on app.intake_revisions for all using ({OWNED})"
        " with check (actor_id = app.current_user_id())"
    )
