"""Add explicit, follower-only food updates to the community feed."""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

CONSTRAINT = "ck_public_activities_food_update_projection"
CONDITION = (
    "not is_food_update or (cook_event_id is null and household_id is null "
    "and recipe_version_id is null and macro_snapshot is null and not show_macros "
    "and visibility = 'followers' and caption is not null and caption ~ '[^[:space:]]')"
)


def upgrade() -> None:
    op.add_column(
        "public_activities",
        sa.Column("is_food_update", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema="app",
    )
    op.create_check_constraint(op.f(CONSTRAINT), "public_activities", CONDITION, schema="app")


def downgrade() -> None:
    # Preserve already-shared text posts and their existing audience.
    op.drop_constraint(op.f(CONSTRAINT), "public_activities", schema="app", type_="check")
    op.drop_column("public_activities", "is_food_update", schema="app")
