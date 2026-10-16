"""Let the worker role enqueue follow-up jobs (e.g. account deletion -> media object purge).

0003 granted `app.enqueue_job` to the API role only.

Revision ID: 0012
Revises: 0010
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0012"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "grant execute on function app.enqueue_job(text, jsonb, text, timestamptz) to cookcircle_worker_grp"
    )


def downgrade() -> None:
    op.execute(
        "revoke execute on function app.enqueue_job(text, jsonb, text, timestamptz) from cookcircle_worker_grp"
    )
