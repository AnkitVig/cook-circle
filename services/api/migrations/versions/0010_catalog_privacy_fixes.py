"""Catalog privacy-review fixes (E03 review items 1, 6, note 9).

- Rights rows are readable only for the current version of a published catalog recipe whose
  rights allow display and have not expired (least privilege, FR-07).
- Anonymous and ordinary callers no longer see unpublished draft versions of published recipes;
  the current version and any version that was ever published stay visible (cook history).
- The worker group no longer gets USAGE on the `extensions` schema (only the API needs pg_trgm).

Revision ID: 0010
Revises: 0007
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0010"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CAN_VIEW_VERSION = """
create or replace function app.can_view_version(vid uuid, rid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select app.can_view_recipe(rid) and exists (
     select 1 from app.recipes r join app.recipe_versions v on v.id = vid
     where r.id = rid and (
       v.id = r.current_version_id
       or v.published_at is not null
       or r.author_id = app.current_user_id()
       or (r.household_id is not null and app.is_household_member(r.household_id))
       or app.is_staff('editor') or app.is_staff('nutrition_reviewer') or app.is_staff('trust_safety'))) $$
"""


def upgrade() -> None:
    op.execute("drop policy if exists rights_public_read on app.content_rights")
    op.execute(
        "create policy rights_public_read on app.content_rights for select using ("
        " display_allowed and (expires_at is null or expires_at > now()) and exists ("
        "  select 1 from app.recipes r join app.recipe_versions v on v.id = r.current_version_id"
        "  where v.rights_id = content_rights.id and r.owner_type = 'catalog' and r.status = 'published'))"
    )
    op.execute(CAN_VIEW_VERSION)
    op.execute("revoke all on function app.can_view_version(uuid, uuid) from public")
    op.execute(
        "grant execute on function app.can_view_version(uuid, uuid) to cookcircle_app, cookcircle_worker_grp"
    )
    op.execute("drop policy if exists versions_read on app.recipe_versions")
    op.execute(
        "create policy versions_read on app.recipe_versions for select using (app.can_view_version(id, recipe_id))"
    )
    op.execute("revoke usage on schema extensions from cookcircle_worker_grp")


def downgrade() -> None:
    op.execute("grant usage on schema extensions to cookcircle_worker_grp")
    op.execute("drop policy if exists versions_read on app.recipe_versions")
    op.execute(
        "create policy versions_read on app.recipe_versions for select using (app.can_view_recipe(recipe_id))"
    )
    op.execute("drop function if exists app.can_view_version(uuid, uuid)")
    op.execute("drop policy if exists rights_public_read on app.content_rights")
    op.execute(
        "create policy rights_public_read on app.content_rights for select using ("
        " exists (select 1 from app.recipe_versions v"
        "   where v.rights_id = content_rights.id and app.can_view_recipe(v.recipe_id)))"
    )
