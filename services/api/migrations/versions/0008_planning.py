"""Cycle 2 pantry automation and planning: meal plans, soft reservations, shopping lists,
leftovers, the isolated barcode cache and private receipt imports (C2-A..C2-D).

Additive only (expand): new tables, RLS on every one of them, a guard trigger that keeps soft
reservations within a lot's known quantity, and USAGE on the `extensions` schema so the API and
worker can call pg_trgm's `similarity()` for receipt-line mapping.

- Household-shared: meal_plans, meal_plan_items, inventory_reservations, shopping_lists,
  shopping_items, leftover_batches (active members only).
- Private to the uploader: receipt_imports, receipt_lines (constitution II).
- Global, non-personal: external_food_cache (ODbL data kept apart from food_sources, T51).

Revision ID: 0008
Revises: 0007
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

HH = "app.is_household_member(household_id)"
OWN = "user_id = app.current_user_id()"

POLICIES: list[tuple[str, list[str]]] = [
    (
        "meal_plans",
        [f"create policy plans_household on app.meal_plans for all using ({HH}) with check ({HH})"],
    ),
    (
        "meal_plan_items",
        [f"create policy plan_items_household on app.meal_plan_items for all using ({HH}) with check ({HH})"],
    ),
    (
        "inventory_reservations",
        [
            f"create policy reservations_household on app.inventory_reservations for all"
            f" using ({HH}) with check ({HH})"
        ],
    ),
    (
        "shopping_lists",
        [f"create policy lists_household on app.shopping_lists for all using ({HH}) with check ({HH})"],
    ),
    (
        "shopping_items",
        [f"create policy list_items_household on app.shopping_items for all using ({HH}) with check ({HH})"],
    ),
    (
        "leftover_batches",
        [f"create policy leftovers_household on app.leftover_batches for all using ({HH}) with check ({HH})"],
    ),
    # Receipt image, raw text and lines are private to the uploader, even within the household.
    (
        "receipt_imports",
        [
            f"create policy receipts_own on app.receipt_imports for all using ({OWN})"
            f" with check ({OWN} and {HH})"
        ],
    ),
    (
        "receipt_lines",
        [
            f"create policy receipt_lines_own on app.receipt_lines for all using ({OWN}) with check ({OWN}"
            " and exists (select 1 from app.receipt_imports r where r.id = receipt_import_id"
            " and r.user_id = app.current_user_id()))"
        ],
    ),
    # Non-personal product data; any signed-in request may read or refresh the cache.
    (
        "external_food_cache",
        [
            "create policy food_cache_read on app.external_food_cache for select using (true)",
            "create policy food_cache_insert on app.external_food_cache for insert"
            " with check (app.current_user_id() is not null)",
            "create policy food_cache_update on app.external_food_cache for update"
            " using (app.current_user_id() is not null) with check (app.current_user_id() is not null)",
        ],
    ),
]

# Defence in depth for the Cycle 2 gate: active reservations on a lot can never exceed its
# known quantity at the time they are written. The service checks first under the lot's row
# lock (FOR UPDATE), so this only fires on a bug. Cooking may later reduce the lot below its
# reservations; physical stock always wins and availability is clamped at zero.
RESERVATION_GUARD = """
create or replace function app.check_reservation_within_stock() returns trigger
  language plpgsql set search_path = app, pg_temp as
$$
declare
  lot record;
  reserved numeric;
begin
  if new.status <> 'active' then return new; end if;
  select household_id, ingredient_id, quantity, unit into lot from app.pantry_lots where id = new.pantry_lot_id;
  if not found or lot.household_id <> new.household_id or lot.ingredient_id <> new.ingredient_id
     or lot.unit <> new.unit or lot.quantity is null then
    raise exception 'reservation must reference known stock of the same ingredient and unit'
      using errcode = 'P0010';
  end if;
  select coalesce(sum(quantity), 0) into reserved from app.inventory_reservations
    where pantry_lot_id = new.pantry_lot_id and status = 'active' and id <> new.id;
  if reserved + new.quantity > lot.quantity then
    raise exception 'reservation exceeds available stock' using errcode = 'P0011';
  end if;
  return new;
end $$
"""


def upgrade() -> None:
    op.create_table(
        "external_food_cache",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("gtin", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("licence", sa.Text(), nullable=False),
        sa.Column("attribution", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("product_name", sa.Text(), nullable=True),
        sa.Column("brand", sa.Text(), nullable=True),
        sa.Column("serving_size", sa.Text(), nullable=True),
        sa.Column("serving_quantity", sa.Numeric(precision=10, scale=3), nullable=True),
        sa.Column("serving_unit", sa.Text(), nullable=True),
        sa.Column(
            "nutrients_per_100g",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("fetched_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("gtin ~ '^[0-9]{14}$'", name=op.f("ck_external_food_cache_gtin")),
        sa.CheckConstraint("provider in ('open_food_facts')", name=op.f("ck_external_food_cache_provider")),
        sa.CheckConstraint("status in ('found','not_found')", name=op.f("ck_external_food_cache_status")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_external_food_cache")),
        sa.UniqueConstraint("gtin", "provider", name="gtin_provider"),
        schema="app",
    )
    op.create_table(
        "meal_plans",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("household_id", sa.UUID(), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["app.households.id"],
            name=op.f("fk_meal_plans_household_id_households"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meal_plans")),
        sa.UniqueConstraint("household_id", "week_start", name="household_week"),
        schema="app",
    )
    op.create_table(
        "receipt_imports",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("household_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'processing'"), nullable=False),
        sa.Column("image_sha256", sa.Text(), nullable=False),
        sa.Column("image_key", sa.Text(), nullable=True),
        sa.Column("content_type", sa.Text(), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("retailer", sa.Text(), nullable=True),
        sa.Column("purchased_on", sa.Date(), nullable=True),
        sa.Column("extractor", sa.Text(), nullable=True),
        sa.Column("fallback_reason", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("image_deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "content_type in ('image/jpeg','image/png','image/heic','image/webp')",
            name=op.f("ck_receipt_imports_type"),
        ),
        sa.CheckConstraint(
            "status in ('processing','ready_for_review','needs_manual_entry','completed')",
            name=op.f("ck_receipt_imports_status"),
        ),
        sa.CheckConstraint("byte_size > 0 and byte_size <= 10485760", name=op.f("ck_receipt_imports_size")),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["app.households.id"],
            name=op.f("fk_receipt_imports_household_id_households"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app.profiles.id"],
            name=op.f("fk_receipt_imports_user_id_profiles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_receipt_imports")),
        sa.UniqueConstraint("household_id", "image_sha256", name="household_image"),
        schema="app",
    )
    op.create_index(
        "receipt_imports_by_user", "receipt_imports", ["user_id", "created_at"], unique=False, schema="app"
    )
    op.create_table(
        "receipt_lines",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("receipt_import_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("proposed_ingredient_id", sa.UUID(), nullable=True),
        sa.Column("confidence", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("ingredient_id", sa.UUID(), nullable=True),
        sa.Column("quantity", sa.Numeric(precision=12, scale=3), nullable=True),
        sa.Column("unit", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'proposed'"), nullable=False),
        sa.Column("pantry_lot_id", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status in ('proposed','accepted','rejected','edited')", name=op.f("ck_receipt_lines_status")
        ),
        sa.CheckConstraint(
            "unit is null or unit in ('g','ml','pcs','tbsp','tsp','cup')", name=op.f("ck_receipt_lines_unit")
        ),
        sa.CheckConstraint("char_length(raw_text) <= 500", name=op.f("ck_receipt_lines_raw_text")),
        sa.CheckConstraint(
            "confidence is null or (confidence >= 0 and confidence <= 1)",
            name=op.f("ck_receipt_lines_confidence"),
        ),
        sa.CheckConstraint("quantity is null or quantity > 0", name=op.f("ck_receipt_lines_quantity")),
        sa.ForeignKeyConstraint(
            ["ingredient_id"], ["app.ingredients.id"], name=op.f("fk_receipt_lines_ingredient_id_ingredients")
        ),
        sa.ForeignKeyConstraint(
            ["pantry_lot_id"],
            ["app.pantry_lots.id"],
            name=op.f("fk_receipt_lines_pantry_lot_id_pantry_lots"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["proposed_ingredient_id"],
            ["app.ingredients.id"],
            name=op.f("fk_receipt_lines_proposed_ingredient_id_ingredients"),
        ),
        sa.ForeignKeyConstraint(
            ["receipt_import_id"],
            ["app.receipt_imports.id"],
            name=op.f("fk_receipt_lines_receipt_import_id_receipt_imports"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_receipt_lines")),
        schema="app",
    )
    op.create_index(
        "receipt_lines_by_import",
        "receipt_lines",
        ["receipt_import_id", "position"],
        unique=False,
        schema="app",
    )
    op.create_table(
        "shopping_lists",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("household_id", sa.UUID(), nullable=False),
        sa.Column("meal_plan_id", sa.UUID(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status in ('active','archived')", name=op.f("ck_shopping_lists_status")),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["app.households.id"],
            name=op.f("fk_shopping_lists_household_id_households"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["meal_plan_id"],
            ["app.meal_plans.id"],
            name=op.f("fk_shopping_lists_meal_plan_id_meal_plans"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shopping_lists")),
        schema="app",
    )
    op.create_table(
        "shopping_items",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("shopping_list_id", sa.UUID(), nullable=False),
        sa.Column("household_id", sa.UUID(), nullable=False),
        sa.Column("position", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("ingredient_id", sa.UUID(), nullable=True),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=12, scale=3), nullable=True),
        sa.Column("unit", sa.Text(), nullable=True),
        sa.Column("kind", sa.Text(), server_default=sa.text("'to_buy'"), nullable=False),
        sa.Column("source", sa.Text(), server_default=sa.text("'manual'"), nullable=False),
        sa.Column("checked", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("checked_by", sa.UUID(), nullable=True),
        sa.Column("added_to_pantry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pantry_lot_id", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "kind <> 'check_pantry' or quantity is null", name=op.f("ck_shopping_items_check_has_no_amount")
        ),
        sa.CheckConstraint("kind in ('to_buy','check_pantry')", name=op.f("ck_shopping_items_kind")),
        sa.CheckConstraint("source in ('plan','manual')", name=op.f("ck_shopping_items_source")),
        sa.CheckConstraint(
            "unit is null or unit in ('g','ml','pcs','tbsp','tsp','cup')", name=op.f("ck_shopping_items_unit")
        ),
        sa.CheckConstraint("char_length(label) between 1 and 200", name=op.f("ck_shopping_items_label")),
        sa.CheckConstraint("quantity is null or quantity > 0", name=op.f("ck_shopping_items_quantity")),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["app.households.id"],
            name=op.f("fk_shopping_items_household_id_households"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["ingredient_id"],
            ["app.ingredients.id"],
            name=op.f("fk_shopping_items_ingredient_id_ingredients"),
        ),
        sa.ForeignKeyConstraint(
            ["pantry_lot_id"],
            ["app.pantry_lots.id"],
            name=op.f("fk_shopping_items_pantry_lot_id_pantry_lots"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["shopping_list_id"],
            ["app.shopping_lists.id"],
            name=op.f("fk_shopping_items_shopping_list_id_shopping_lists"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shopping_items")),
        schema="app",
    )
    op.create_table(
        "leftover_batches",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("household_id", sa.UUID(), nullable=False),
        sa.Column("cook_event_id", sa.UUID(), nullable=False),
        sa.Column("portions", sa.Numeric(precision=6, scale=2), nullable=False),
        sa.Column("location", sa.Text(), server_default=sa.text("'fridge'"), nullable=False),
        sa.Column("stored_on", sa.Date(), nullable=False),
        sa.Column("use_by_hint", sa.Date(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "location in ('fridge','freezer','counter','other')", name=op.f("ck_leftover_batches_location")
        ),
        sa.CheckConstraint(
            "status in ('active','finished','discarded')", name=op.f("ck_leftover_batches_status")
        ),
        sa.CheckConstraint("portions >= 0", name=op.f("ck_leftover_batches_portions")),
        sa.ForeignKeyConstraint(
            ["cook_event_id"],
            ["app.cook_events.id"],
            name=op.f("fk_leftover_batches_cook_event_id_cook_events"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["app.households.id"],
            name=op.f("fk_leftover_batches_household_id_households"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_leftover_batches")),
        schema="app",
    )
    op.create_index(
        "leftovers_by_household", "leftover_batches", ["household_id", "status"], unique=False, schema="app"
    )
    op.create_table(
        "meal_plan_items",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("meal_plan_id", sa.UUID(), nullable=False),
        sa.Column("household_id", sa.UUID(), nullable=False),
        sa.Column("planned_on", sa.Date(), nullable=False),
        sa.Column("meal_slot", sa.Text(), nullable=False),
        sa.Column("recipe_version_id", sa.UUID(), nullable=False),
        sa.Column("servings", sa.Numeric(precision=6, scale=2), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'planned'"), nullable=False),
        sa.Column("cook_event_id", sa.UUID(), nullable=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "meal_slot in ('breakfast','lunch','dinner','snack')", name=op.f("ck_meal_plan_items_slot")
        ),
        sa.CheckConstraint(
            "status in ('planned','cooked','skipped')", name=op.f("ck_meal_plan_items_status")
        ),
        sa.CheckConstraint("servings > 0", name=op.f("ck_meal_plan_items_servings")),
        sa.ForeignKeyConstraint(
            ["cook_event_id"],
            ["app.cook_events.id"],
            name=op.f("fk_meal_plan_items_cook_event_id_cook_events"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["app.households.id"],
            name=op.f("fk_meal_plan_items_household_id_households"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["meal_plan_id"],
            ["app.meal_plans.id"],
            name=op.f("fk_meal_plan_items_meal_plan_id_meal_plans"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["recipe_version_id"],
            ["app.recipe_versions.id"],
            name=op.f("fk_meal_plan_items_recipe_version_id_recipe_versions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meal_plan_items")),
        schema="app",
    )
    op.create_index(
        "meal_plan_items_by_plan",
        "meal_plan_items",
        ["meal_plan_id", "planned_on"],
        unique=False,
        schema="app",
    )
    op.create_table(
        "inventory_reservations",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("household_id", sa.UUID(), nullable=False),
        sa.Column("meal_plan_item_id", sa.UUID(), nullable=False),
        sa.Column("pantry_lot_id", sa.UUID(), nullable=False),
        sa.Column("ingredient_id", sa.UUID(), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("unit", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("release_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "release_reason is null or release_reason in ('cooked','skipped','changed','removed')",
            name=op.f("ck_inventory_reservations_reason"),
        ),
        sa.CheckConstraint("status in ('active','released')", name=op.f("ck_inventory_reservations_status")),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_inventory_reservations_quantity")),
        sa.ForeignKeyConstraint(
            ["household_id"],
            ["app.households.id"],
            name=op.f("fk_inventory_reservations_household_id_households"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["ingredient_id"],
            ["app.ingredients.id"],
            name=op.f("fk_inventory_reservations_ingredient_id_ingredients"),
        ),
        sa.ForeignKeyConstraint(
            ["meal_plan_item_id"],
            ["app.meal_plan_items.id"],
            name=op.f("fk_inventory_reservations_meal_plan_item_id_meal_plan_items"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["pantry_lot_id"],
            ["app.pantry_lots.id"],
            name=op.f("fk_inventory_reservations_pantry_lot_id_pantry_lots"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inventory_reservations")),
        schema="app",
    )
    op.create_index(
        "active_reservations_by_lot",
        "inventory_reservations",
        ["pantry_lot_id"],
        unique=False,
        schema="app",
        postgresql_where=sa.text("status = 'active'"),
    )
    op.execute(RESERVATION_GUARD)
    op.execute(
        "create trigger reservation_within_stock before insert or update on app.inventory_reservations"
        " for each row execute function app.check_reservation_within_stock()"
    )
    op.execute("grant usage on schema extensions to cookcircle_app, cookcircle_worker_grp")
    for table, policies in POLICIES:
        op.execute(f"alter table app.{table} enable row level security")
        for policy in policies:
            op.execute(policy)


def downgrade() -> None:
    op.execute("drop trigger if exists reservation_within_stock on app.inventory_reservations")
    op.execute("drop function if exists app.check_reservation_within_stock()")
    for table in (
        "inventory_reservations",
        "meal_plan_items",
        "leftover_batches",
        "shopping_items",
        "shopping_lists",
        "receipt_lines",
        "receipt_imports",
        "meal_plans",
        "external_food_cache",
    ):
        op.execute(f"drop table if exists app.{table}")
