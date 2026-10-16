"""Catalog and nutrition pipeline additions (E03, Part 1d).

Additive only (constitution VI):
- `nutrient_code_map`: provider nutrient ids -> our nutrient codes, seeded for the CNF.
- `food_import_runs`: one row per import of a source release (checksum, counts).
- `staging.cnf_rows`: raw CNF rows exactly as published, keyed by release/file/row.
- `ingredient_food_mappings`: review metadata and the superseded-by chain (T52).
- `recipe_versions`: `published_at` (snapshot freeze point) and nutrition assumptions.
- Public read of content rights referenced by a viewable recipe (attribution, FR-07).
- Trigram index for food search (FR-09).

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STAFF_NUTRITION = "(app.is_staff('nutrition_reviewer') or app.is_staff('editor'))"

# CNF 2015 NutrientID -> our code. Extend by inserting rows; never repurpose a code.
CNF_CODES = [
    ("208", "energy_kcal", "kcal"),
    ("203", "protein_g", "g"),
    ("205", "carb_g", "g"),
    ("204", "fat_g", "g"),
    ("291", "fibre_g", "g"),
    ("269", "sugars_g", "g"),
    ("606", "sat_fat_g", "g"),
    ("307", "sodium_mg", "mg"),
]


def upgrade() -> None:
    op.create_table(
        "nutrient_code_map",
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("source_nutrient_id", sa.Text(), nullable=False),
        sa.Column("nutrient_code", sa.Text(), nullable=False),
        sa.Column("unit", sa.Text(), nullable=False),
        sa.Column("factor", sa.Numeric(12, 6), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint("factor > 0", name=op.f("ck_nutrient_code_map_factor")),
        sa.CheckConstraint("provider in ('CNF','FDC')", name=op.f("ck_nutrient_code_map_provider")),
        sa.PrimaryKeyConstraint("provider", "source_nutrient_id", name=op.f("pk_nutrient_code_map")),
        sa.UniqueConstraint("provider", "nutrient_code", name=op.f("uq_nutrient_code_map_provider")),
        schema="app",
    )
    op.create_table(
        "food_import_runs",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("data_version", sa.Text(), nullable=False),
        sa.Column("source_name", sa.Text(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=True),
        sa.Column("counts", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_food_import_runs")),
        schema="app",
    )
    op.add_column(
        "ingredient_food_mappings",
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        schema="app",
    )
    op.add_column(
        "ingredient_food_mappings", sa.Column("review_note", sa.Text(), nullable=True), schema="app"
    )
    op.add_column(
        "ingredient_food_mappings",
        sa.Column(
            "supersedes_id",
            sa.UUID(),
            sa.ForeignKey(
                "app.ingredient_food_mappings.id", name="fk_ingredient_food_mappings_supersedes_id"
            ),
            nullable=True,
        ),
        schema="app",
    )
    op.add_column(
        "recipe_versions", sa.Column("published_at", sa.DateTime(timezone=True), nullable=True), schema="app"
    )
    op.add_column(
        "recipe_versions",
        sa.Column(
            "nutrition_assumptions",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        schema="app",
    )

    rows = ", ".join(f"('CNF', '{nid}', '{code}', '{unit}')" for nid, code, unit in CNF_CODES)
    op.execute(
        "insert into app.nutrient_code_map (provider, source_nutrient_id, nutrient_code, unit)"
        f" values {rows} on conflict do nothing"
    )

    # Raw staging: only the schema owner (migrations, importer CLI) can touch it.
    op.execute("create schema if not exists staging")
    op.execute("revoke all on schema staging from public")
    op.execute(
        "create table if not exists staging.cnf_rows ("
        " release text not null, file text not null, row_no integer not null, data jsonb not null,"
        " primary key (release, file, row_no))"
    )
    op.execute("alter table staging.cnf_rows enable row level security")

    for stmt in (
        # Typeahead calls pg_trgm (similarity, %) from the API role.
        "grant usage on schema extensions to cookcircle_app, cookcircle_worker_grp",
        "alter table app.nutrient_code_map enable row level security",
        "create policy code_map_read on app.nutrient_code_map for select using (true)",
        f"create policy code_map_write on app.nutrient_code_map for all using ({STAFF_NUTRITION})"
        f" with check ({STAFF_NUTRITION})",
        "alter table app.food_import_runs enable row level security",
        f"create policy import_runs_read on app.food_import_runs for select using ({STAFF_NUTRITION})",
        # Attribution of rights-cleared content travels with the recipe it covers (FR-07).
        "create policy rights_public_read on app.content_rights for select using ("
        " exists (select 1 from app.recipe_versions v"
        "   where v.rights_id = content_rights.id and app.can_view_recipe(v.recipe_id)))",
        # Nutrition reviewers map draft ingredients too (role separation from editors, D-023).
        "create policy ingredients_read_reviewer on app.ingredients for select"
        " using (app.is_staff('nutrition_reviewer'))",
        # Controlled landing for withdrawn catalog recipes (FR-10, FR-12): reveals only the fact.
        "create or replace function app.is_withdrawn_catalog_recipe(p_id uuid, p_slug text) returns boolean"
        " language sql stable security definer set search_path = app, pg_temp as"
        " $$ select exists (select 1 from app.recipes r where r.owner_type = 'catalog'"
        "   and r.status = 'withdrawn' and (r.id = p_id or r.slug = p_slug)) $$",
        "revoke all on function app.is_withdrawn_catalog_recipe(uuid, text) from public",
        "grant execute on function app.is_withdrawn_catalog_recipe(uuid, text) to cookcircle_app",
        "create index if not exists food_source_desc_trgm on app.food_sources"
        " using gin (lower(description) extensions.gin_trgm_ops)",
        "create index if not exists mappings_by_status on app.ingredient_food_mappings (review_status)",
    ):
        op.execute(stmt)


def downgrade() -> None:
    op.execute("drop index if exists app.mappings_by_status")
    op.execute("drop index if exists app.food_source_desc_trgm")
    op.execute("drop policy if exists rights_public_read on app.content_rights")
    op.execute("drop policy if exists ingredients_read_reviewer on app.ingredients")
    op.execute("drop function if exists app.is_withdrawn_catalog_recipe(uuid, text)")
    op.execute("drop table if exists staging.cnf_rows")
    op.execute("drop schema if exists staging")
    op.drop_column("recipe_versions", "nutrition_assumptions", schema="app")
    op.drop_column("recipe_versions", "published_at", schema="app")
    op.drop_column("ingredient_food_mappings", "supersedes_id", schema="app")
    op.drop_column("ingredient_food_mappings", "review_note", schema="app")
    op.drop_column("ingredient_food_mappings", "reviewed_at", schema="app")
    op.drop_table("food_import_runs", schema="app")
    op.drop_table("nutrient_code_map", schema="app")
