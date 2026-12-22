"""Worker needs pg_trgm again: receipt-line mapping (receipts.extract) runs `similarity()`.

0010 revoked the worker group's USAGE on `extensions` when nothing in the worker used it;
the Cycle 2 receipt extractor now does (D-126). Grant USAGE only (no new functions).

Revision ID: 0013
Revises: 0012
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("grant usage on schema extensions to cookcircle_worker_grp")


def downgrade() -> None:
    op.execute("revoke usage on schema extensions from cookcircle_worker_grp")
