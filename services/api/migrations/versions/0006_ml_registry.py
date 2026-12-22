"""ML dataset versions, per-user lineage and model registry (E16, gap 19).

Revision ID: 0006
Revises: 0005
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
create table app.ml_dataset_versions (
  id text primary key,
  created_at timestamptz not null default now(),
  row_count integer not null,
  feature_names text[] not null,
  consent_purpose text not null default 'model_training',
  notes text
)"""
    )
    op.execute(
        """
create table app.ml_dataset_lineage (
  dataset_version text not null references app.ml_dataset_versions(id) on delete cascade,
  user_id uuid not null,
  primary key (dataset_version, user_id)
)"""
    )
    op.execute(
        """
create table app.ml_model_versions (
  id text primary key,
  dataset_version text not null references app.ml_dataset_versions(id),
  created_at timestamptz not null default now(),
  status text not null default 'candidate' check (status in ('candidate','shadow','promoted','retired')),
  metrics jsonb not null default '{}'::jsonb,
  artifact_path text not null
)"""
    )
    op.execute(
        "create unique index one_promoted_model on app.ml_model_versions (status) where status = 'promoted'"
    )
    for table in ("ml_dataset_versions", "ml_dataset_lineage", "ml_model_versions"):
        op.execute(f"alter table app.{table} enable row level security")
    # The API reads only which model is active; datasets and lineage are worker/staff only.
    op.execute("create policy models_read on app.ml_model_versions for select using (true)")
    op.execute(
        "create policy models_staff on app.ml_model_versions for all"
        " using (app.is_staff('admin')) with check (app.is_staff('admin'))"
    )
    op.execute(
        "create policy datasets_staff on app.ml_dataset_versions for select using (app.is_staff('admin'))"
    )


def downgrade() -> None:
    op.execute("drop table if exists app.ml_model_versions")
    op.execute("drop table if exists app.ml_dataset_lineage")
    op.execute("drop table if exists app.ml_dataset_versions")
