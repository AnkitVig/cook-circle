"""Roles, RLS context functions, row-level security policies and integrity triggers.

Security model (D-022, D-094, D-095):
- `cookcircle_app` (NOLOGIN, no BYPASSRLS) holds table privileges for user traffic; the
  `cookcircle_api` login is created outside migrations with its password from the environment.
- `cookcircle_worker_grp` holds privileges for the worker login, which has BYPASSRLS.
- Every table in `app` has RLS enabled. Policies read the transaction-local identity set by
  the API after verifying the access token.

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


ROLES = """
do $$ begin
  if not exists (select from pg_roles where rolname = 'cookcircle_app') then
    create role cookcircle_app nologin nobypassrls;
  end if;
  if not exists (select from pg_roles where rolname = 'cookcircle_worker_grp') then
    create role cookcircle_worker_grp nologin;
  end if;
end $$;

revoke all on schema app from public;
grant usage on schema app to cookcircle_app, cookcircle_worker_grp;
grant select, insert, update, delete on all tables in schema app to cookcircle_app, cookcircle_worker_grp;
alter default privileges in schema app
  grant select, insert, update, delete on tables to cookcircle_app, cookcircle_worker_grp;

create schema if not exists extensions;
create extension if not exists pg_trgm with schema extensions;
"""

FUNCTIONS = """
create or replace function app.current_user_id() returns uuid
  language sql stable as
$$ select nullif(current_setting('app.user_id', true), '')::uuid $$;

create or replace function app.current_household_id() returns uuid
  language sql stable as
$$ select nullif(current_setting('app.household_id', true), '')::uuid $$;

create or replace function app.current_aal() returns text
  language sql stable as
$$ select coalesce(nullif(current_setting('app.aal', true), ''), 'aal1') $$;

-- SECURITY DEFINER helpers avoid recursive RLS on household_members / staff_roles.
create or replace function app.is_household_member(hid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (
     select 1 from app.household_members m
     where m.household_id = hid and m.user_id = app.current_user_id() and m.status = 'active') $$;

create or replace function app.is_household_owner(hid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (
     select 1 from app.household_members m
     where m.household_id = hid and m.user_id = app.current_user_id()
       and m.status = 'active' and m.role = 'owner') $$;

create or replace function app.shares_household(other uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (
     select 1 from app.household_members a join app.household_members b using (household_id)
     where a.user_id = app.current_user_id() and b.user_id = other
       and a.status = 'active' and b.status = 'active') $$;

-- Staff actions require an MFA-verified session (aal2), D-023.
create or replace function app.is_staff(required text) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select app.current_aal() = 'aal2' and exists (
     select 1 from app.staff_roles s
     where s.user_id = app.current_user_id() and s.role in (required, 'admin')) $$;

create or replace function app.can_view_recipe(rid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (
     select 1 from app.recipes r
     where r.id = rid and (
       (r.status = 'published' and r.trust_tier >= 2)
       or r.author_id = app.current_user_id()
       or (r.household_id is not null and app.is_household_member(r.household_id))
       or (r.status = 'published' and r.trust_tier = 1 and r.author_id is not null)
       or app.is_staff('editor')
       or app.is_staff('trust_safety'))) $$;

-- Creates the caller's profile and household of one (FR-02). Acts only on the verified caller.
create or replace function app.bootstrap_account(
  p_display_name text, p_locale text, p_time_zone text, p_country text)
  returns uuid language plpgsql security definer set search_path = app, pg_temp as
$$
declare
  uid uuid := app.current_user_id();
  hid uuid;
begin
  if uid is null then raise exception 'no authenticated user' using errcode = '28000'; end if;
  insert into app.profiles (id, display_name, locale, time_zone, country)
    values (uid, p_display_name, coalesce(p_locale, 'en-CA'), coalesce(p_time_zone, 'America/Toronto'),
            coalesce(p_country, 'CA'))
    on conflict (id) do nothing;
  select household_id into hid from app.household_members where user_id = uid and status = 'active';
  if hid is null then
    insert into app.households (name, time_zone) values ('My kitchen', coalesce(p_time_zone, 'America/Toronto'))
      returning id into hid;
    insert into app.household_members (household_id, user_id, role, status) values (hid, uid, 'owner', 'active');
  end if;
  return hid;
end $$;

-- Accept an invite by token or code digest (FR-02): single-use, unexpired, not revoked.
-- The caller leaves their previous household (a household of one is archived) and joins.
create or replace function app.accept_invite(p_digest text, p_by_code boolean)
  returns uuid language plpgsql security definer set search_path = app, pg_temp as
$$
declare
  uid uuid := app.current_user_id();
  inv app.household_invites%rowtype;
  old_hid uuid;
  old_count int;
begin
  if uid is null then raise exception 'no authenticated user' using errcode = '28000'; end if;
  select * into inv from app.household_invites
    where (case when p_by_code then code_hash else token_hash end) = p_digest
    for update;
  if not found or inv.accepted_at is not null or inv.revoked_at is not null or inv.expires_at < now() then
    raise exception 'invite invalid' using errcode = 'P0002';
  end if;
  select household_id into old_hid from app.household_members where user_id = uid and status = 'active';
  if old_hid = inv.household_id then return old_hid; end if;
  if old_hid is not null then
    select count(*) into old_count from app.household_members where household_id = old_hid and status = 'active';
    if old_count > 1 and exists (select 1 from app.household_members
        where household_id = old_hid and user_id = uid and role = 'owner')
      and not exists (select 1 from app.household_members
        where household_id = old_hid and user_id <> uid and role = 'owner' and status = 'active') then
      raise exception 'transfer ownership first' using errcode = 'P0003';
    end if;
    update app.household_members set status = 'left', left_at = now()
      where household_id = old_hid and user_id = uid;
    if old_count = 1 then update app.households set archived_at = now() where id = old_hid; end if;
  end if;
  insert into app.household_members (household_id, user_id, role, status)
    values (inv.household_id, uid, 'member', 'active')
    on conflict (household_id, user_id) do update set status = 'active', left_at = null, role = 'member',
      joined_at = now();
  update app.household_invites set accepted_at = now(), accepted_by = uid where id = inv.id;
  return inv.household_id;
end $$;

-- A household with active members always keeps at least one active owner.
create or replace function app.check_household_owner() returns trigger
  language plpgsql security definer set search_path = app, pg_temp as
$$
declare hid uuid := coalesce(new.household_id, old.household_id);
begin
  if exists (select 1 from app.household_members where household_id = hid and status = 'active')
     and not exists (select 1 from app.household_members
                     where household_id = hid and status = 'active' and role = 'owner') then
    raise exception 'household % would have no owner', hid using errcode = 'P0004';
  end if;
  return null;
end $$;

create constraint trigger household_keeps_owner
  after update or delete on app.household_members
  deferrable initially deferred
  for each row execute function app.check_household_owner();

revoke all on function app.bootstrap_account(text, text, text, text) from public;
revoke all on function app.accept_invite(text, boolean) from public;
grant execute on function app.bootstrap_account(text, text, text, text) to cookcircle_app;
grant execute on function app.accept_invite(text, boolean) to cookcircle_app;
"""

# (table, policy SQL). Each table gets RLS enabled; anything not granted is denied.
OWN = "user_id = app.current_user_id()"
HH = "app.is_household_member(household_id)"
STAFF_EDIT = "app.is_staff('editor')"
STAFF_NUTRITION = "(app.is_staff('nutrition_reviewer') or app.is_staff('editor'))"

POLICIES: list[tuple[str, list[str]]] = [
    (
        "profiles",
        [
            "create policy profiles_read on app.profiles for select"
            " using (id = app.current_user_id() or app.shares_household(id) or app.is_staff('support'))",
            "create policy profiles_update on app.profiles for update"
            " using (id = app.current_user_id()) with check (id = app.current_user_id())",
        ],
    ),
    (
        "households",
        [
            "create policy households_read on app.households for select using (app.is_household_member(id))",
            "create policy households_update on app.households for update"
            " using (app.is_household_member(id)) with check (app.is_household_member(id))",
        ],
    ),
    (
        "household_members",
        [
            f"create policy members_read on app.household_members for select using ({HH})",
            "create policy members_owner_write on app.household_members for update"
            " using (app.is_household_owner(household_id) or user_id = app.current_user_id())"
            " with check (app.is_household_owner(household_id) or user_id = app.current_user_id())",
        ],
    ),
    (
        "household_invites",
        [
            "create policy invites_owner on app.household_invites for all"
            " using (app.is_household_owner(household_id)) with check (app.is_household_owner(household_id))",
        ],
    ),
    (
        "diet_preferences",
        [
            f"create policy diet_own on app.diet_preferences for all using ({OWN}) with check ({OWN})",
        ],
    ),
    (
        "user_exclusions",
        [
            f"create policy exclusions_own on app.user_exclusions for all using ({OWN}) with check ({OWN})",
            # Household cooking sees only exclusions the member chose to share (§11 household_constraints).
            "create policy exclusions_household on app.user_exclusions for select"
            " using (share_for_household_cooking and app.shares_household(user_id))",
        ],
    ),
    (
        "nutrition_targets",
        [f"create policy targets_own on app.nutrition_targets for all using ({OWN}) with check ({OWN})"],
    ),
    (
        "consent_events",
        [
            f"create policy consent_read on app.consent_events for select using ({OWN})",
            f"create policy consent_insert on app.consent_events for insert with check ({OWN})",
        ],
    ),
    (
        "privacy_requests",
        [
            f"create policy privacy_read on app.privacy_requests for select using ({OWN})",
            f"create policy privacy_insert on app.privacy_requests for insert with check ({OWN})",
            f"create policy privacy_cancel on app.privacy_requests for update using ({OWN}) with check ({OWN})",
        ],
    ),
    (
        "device_tokens",
        [f"create policy tokens_own on app.device_tokens for all using ({OWN}) with check ({OWN})"],
    ),
    (
        "notification_preferences",
        [f"create policy notif_own on app.notification_preferences for all using ({OWN}) with check ({OWN})"],
    ),
    (
        "device_attestations",
        [f"create policy attest_own on app.device_attestations for all using ({OWN}) with check ({OWN})"],
    ),
    (
        "attestation_challenges",
        [
            f"create policy challenge_own on app.attestation_challenges for all using ({OWN}) with check ({OWN})"
        ],
    ),
    (
        "staff_roles",
        [
            "create policy staff_read on app.staff_roles for select"
            " using (user_id = app.current_user_id() or app.is_staff('admin'))",
            "create policy staff_admin on app.staff_roles for all"
            " using (app.is_staff('admin')) with check (app.is_staff('admin'))",
        ],
    ),
    (
        "age_gate_blocks",
        ["create policy agegate_all on app.age_gate_blocks for all using (true) with check (true)"],
    ),
    # Catalog: published content is readable by anyone; writes need an MFA staff session.
    (
        "allergens",
        [
            "create policy allergens_read on app.allergens for select using (true)",
            f"create policy allergens_write on app.allergens for all using ({STAFF_EDIT}) with check ({STAFF_EDIT})",
        ],
    ),
    (
        "ingredients",
        [
            "create policy ingredients_read on app.ingredients for select"
            f" using (review_status = 'reviewed' or {STAFF_EDIT})",
            f"create policy ingredients_write on app.ingredients for all using ({STAFF_EDIT}) with check ({STAFF_EDIT})",
        ],
    ),
    (
        "ingredient_aliases",
        [
            "create policy aliases_read on app.ingredient_aliases for select using (true)",
            f"create policy aliases_write on app.ingredient_aliases for all using ({STAFF_EDIT}) with check ({STAFF_EDIT})",
        ],
    ),
    (
        "ingredient_allergens",
        [
            "create policy ing_allergens_read on app.ingredient_allergens for select using (true)",
            f"create policy ing_allergens_write on app.ingredient_allergens for all using ({STAFF_NUTRITION})"
            f" with check ({STAFF_NUTRITION})",
        ],
    ),
    (
        "food_sources",
        [
            "create policy foods_read on app.food_sources for select using (true)",
            f"create policy foods_write on app.food_sources for all using ({STAFF_NUTRITION}) with check ({STAFF_NUTRITION})",
        ],
    ),
    (
        "food_nutrients",
        [
            "create policy nutrients_read on app.food_nutrients for select using (true)",
            f"create policy nutrients_write on app.food_nutrients for all using ({STAFF_NUTRITION})"
            f" with check ({STAFF_NUTRITION})",
        ],
    ),
    (
        "ingredient_food_mappings",
        [
            "create policy mappings_read on app.ingredient_food_mappings for select using (true)",
            f"create policy mappings_write on app.ingredient_food_mappings for all using ({STAFF_NUTRITION})"
            f" with check ({STAFF_NUTRITION})",
        ],
    ),
    (
        "unit_conversions",
        [
            "create policy conversions_read on app.unit_conversions for select using (true)",
            f"create policy conversions_write on app.unit_conversions for all using ({STAFF_NUTRITION})"
            f" with check ({STAFF_NUTRITION})",
        ],
    ),
    (
        "content_rights",
        [
            f"create policy rights_staff on app.content_rights for all using ({STAFF_EDIT}) with check ({STAFF_EDIT})",
        ],
    ),
    (
        "media_assets",
        [
            "create policy media_read on app.media_assets for select using ("
            " owner_user_id = app.current_user_id()"
            " or (visibility = 'public' and scan_state = 'published')"
            " or app.is_staff('editor') or app.is_staff('trust_safety'))",
            "create policy media_own_write on app.media_assets for insert"
            " with check (owner_user_id = app.current_user_id() or app.is_staff('editor'))",
            "create policy media_own_delete on app.media_assets for delete"
            " using (owner_user_id = app.current_user_id() or app.is_staff('trust_safety'))",
            f"create policy media_staff_update on app.media_assets for update using ({STAFF_EDIT})"
            f" with check ({STAFF_EDIT})",
        ],
    ),
    (
        "recipes",
        [
            "create policy recipes_read on app.recipes for select using (app.can_view_recipe(id))",
            "create policy recipes_author_insert on app.recipes for insert with check ("
            " (owner_type = 'user' and author_id = app.current_user_id()"
            "  and (household_id is null or app.is_household_member(household_id)))"
            f" or {STAFF_EDIT})",
            "create policy recipes_author_update on app.recipes for update using ("
            f" (owner_type = 'user' and author_id = app.current_user_id()) or {STAFF_EDIT}"
            " or app.is_staff('trust_safety'))"
            f" with check ((owner_type = 'user' and author_id = app.current_user_id()) or {STAFF_EDIT}"
            " or app.is_staff('trust_safety'))",
            "create policy recipes_author_delete on app.recipes for delete using ("
            f" (owner_type = 'user' and author_id = app.current_user_id()) or {STAFF_EDIT})",
        ],
    ),
    (
        "recipe_versions",
        [
            "create policy versions_read on app.recipe_versions for select using (app.can_view_recipe(recipe_id))",
            "create policy versions_write on app.recipe_versions for all using ("
            " exists (select 1 from app.recipes r where r.id = recipe_id"
            "   and r.owner_type = 'user' and r.author_id = app.current_user_id())"
            f" or {STAFF_EDIT}) with check ("
            " exists (select 1 from app.recipes r where r.id = recipe_id"
            "   and r.owner_type = 'user' and r.author_id = app.current_user_id())"
            f" or {STAFF_EDIT})",
        ],
    ),
    (
        "recipe_ingredients",
        [
            "create policy recipe_ings_read on app.recipe_ingredients for select using ("
            " exists (select 1 from app.recipe_versions v where v.id = recipe_version_id"
            "   and app.can_view_recipe(v.recipe_id)))",
            "create policy recipe_ings_write on app.recipe_ingredients for all using ("
            " exists (select 1 from app.recipe_versions v join app.recipes r on r.id = v.recipe_id"
            "   where v.id = recipe_version_id and r.owner_type = 'user' and r.author_id = app.current_user_id())"
            f" or {STAFF_EDIT}) with check ("
            " exists (select 1 from app.recipe_versions v join app.recipes r on r.id = v.recipe_id"
            "   where v.id = recipe_version_id and r.owner_type = 'user' and r.author_id = app.current_user_id())"
            f" or {STAFF_EDIT})",
        ],
    ),
    # Household-shared kitchen data.
    (
        "pantry_lots",
        [f"create policy pantry_household on app.pantry_lots for all using ({HH}) with check ({HH})"],
    ),
    (
        "inventory_movements",
        [
            f"create policy movements_read on app.inventory_movements for select using ({HH})",
            f"create policy movements_insert on app.inventory_movements for insert with check ({HH})",
        ],
    ),
    (
        "cook_events",
        [f"create policy cooks_household on app.cook_events for all using ({HH}) with check ({HH})"],
    ),
    (
        "cook_ingredient_usage",
        [
            "create policy usage_household on app.cook_ingredient_usage for all using ("
            " exists (select 1 from app.cook_events c where c.id = cook_event_id"
            "   and app.is_household_member(c.household_id))) with check ("
            " exists (select 1 from app.cook_events c where c.id = cook_event_id"
            "   and app.is_household_member(c.household_id)))",
        ],
    ),
    (
        "taste_profiles",
        [f"create policy taste_household on app.taste_profiles for all using ({HH}) with check ({HH})"],
    ),
    # Private to the user (constitution II).
    (
        "intake_entries",
        [f"create policy intake_own on app.intake_entries for all using ({OWN}) with check ({OWN})"],
    ),
    (
        "intake_revisions",
        [
            "create policy intake_rev_own on app.intake_revisions for all using ("
            " exists (select 1 from app.intake_entries e where e.id = intake_entry_id"
            "   and e.user_id = app.current_user_id())) with check (actor_id = app.current_user_id())",
        ],
    ),
    (
        "saved_recipes",
        [f"create policy saved_own on app.saved_recipes for all using ({OWN}) with check ({OWN})"],
    ),
    (
        "recipe_hides",
        [f"create policy hides_own on app.recipe_hides for all using ({OWN}) with check ({OWN})"],
    ),
    (
        "recommendation_sessions",
        [
            f"create policy rec_sessions_own on app.recommendation_sessions for all using ({OWN}) with check ({OWN})"
        ],
    ),
    (
        "recommendation_impressions",
        [
            f"create policy rec_imp_own on app.recommendation_impressions for all using ({OWN}) with check ({OWN})"
        ],
    ),
    (
        "recommendation_feedback",
        [f"create policy rec_fb_own on app.recommendation_feedback for all using ({OWN}) with check ({OWN})"],
    ),
    # Aggregates written by the worker only; readable by everyone (no personal data).
    ("recipe_stats", ["create policy stats_read on app.recipe_stats for select using (true)"]),
    ("recipe_similarity", ["create policy similarity_read on app.recipe_similarity for select using (true)"]),
    # Operational tables.
    ("jobs", ["create policy jobs_insert on app.jobs for insert with check (true)"]),
    ("outbox_events", ["create policy outbox_insert on app.outbox_events for insert with check (true)"]),
    (
        "audit_events",
        [
            "create policy audit_insert on app.audit_events for insert with check (true)",
            "create policy audit_read on app.audit_events for select"
            " using (app.is_staff('admin') or app.is_staff('trust_safety'))",
        ],
    ),
    (
        "idempotency_keys",
        [f"create policy idem_own on app.idempotency_keys for all using ({OWN}) with check ({OWN})"],
    ),
    (
        "rate_limit_counters",
        ["create policy limits_all on app.rate_limit_counters for all using (true) with check (true)"],
    ),
    (
        "feature_switches",
        [
            "create policy switches_read on app.feature_switches for select using (true)",
            "create policy switches_admin on app.feature_switches for all"
            " using (app.is_staff('admin')) with check (app.is_staff('admin'))",
        ],
    ),
]

INDEXES = """
create index if not exists ingredient_alias_trgm on app.ingredient_aliases
  using gin (normalized_alias extensions.gin_trgm_ops);
create index if not exists ingredient_name_trgm on app.ingredients
  using gin (lower(canonical_name) extensions.gin_trgm_ops);
create index if not exists ready_jobs on app.jobs (available_at) where status = 'pending';
create index if not exists outbox_unprocessed on app.outbox_events (created_at) where processed_at is null;
create index if not exists impressions_by_user_time on app.recommendation_impressions (user_id, shown_at);
create index if not exists cook_events_by_household_time on app.cook_events (household_id, cooked_at desc);
"""

SEED = """
insert into app.allergens (code, name) values
  ('peanut','Peanuts'), ('tree_nut','Tree nuts'), ('milk','Milk'), ('egg','Eggs'),
  ('wheat','Wheat and gluten'), ('soy','Soy'), ('fish','Fish'), ('shellfish','Crustaceans and molluscs'),
  ('sesame','Sesame'), ('mustard','Mustard'), ('sulphites','Sulphites')
on conflict do nothing;
"""


def _statements(sql: str) -> list[str]:
    """Split a script on top-level semicolons, keeping $$-quoted bodies intact (asyncpg runs one statement per call)."""
    out, buf, in_dollar = [], [], False
    for line in sql.splitlines():
        if line.count("$$") % 2 == 1:
            in_dollar = not in_dollar
        buf.append(line)
        if not in_dollar and line.rstrip().endswith(";"):
            stmt = "\n".join(buf).strip().rstrip(";").strip()
            if stmt:
                out.append(stmt)
            buf = []
    tail = "\n".join(buf).strip()
    if tail:
        out.append(tail)
    return out


def _run(sql: str) -> None:
    for stmt in _statements(sql):
        op.execute(stmt)


def upgrade() -> None:
    _run(ROLES)
    _run(FUNCTIONS)
    for table, policies in POLICIES:
        op.execute(f"alter table app.{table} enable row level security")
        for policy in policies:
            op.execute(policy)
    _run(INDEXES)
    _run(SEED)


def downgrade() -> None:
    for table, _ in POLICIES:
        op.execute(f"alter table app.{table} disable row level security")
        op.execute(
            f"do $$ declare p record; begin for p in select policyname from pg_policies"
            f" where schemaname = 'app' and tablename = '{table}' loop"
            f" execute format('drop policy %I on app.{table}', p.policyname); end loop; end $$"
        )
    op.execute("drop trigger if exists household_keeps_owner on app.household_members")
    for fn in (
        "check_household_owner()",
        "accept_invite(text, boolean)",
        "bootstrap_account(text, text, text, text)",
        "can_view_recipe(uuid)",
        "is_staff(text)",
        "shares_household(uuid)",
        "is_household_owner(uuid)",
        "is_household_member(uuid)",
        "current_aal()",
        "current_household_id()",
        "current_user_id()",
    ):
        op.execute(f"drop function if exists app.{fn}")
