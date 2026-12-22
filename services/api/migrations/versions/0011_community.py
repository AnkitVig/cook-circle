"""Cycle 3 community: public identity, posts, feed, UGC recipes, rights, moderation, notifications.

Additive only (constitution VI). Every new table has RLS enabled. Visibility rules live in
SECURITY DEFINER helpers with a pinned search_path (D-095) so policies never recurse:

- Blocks are symmetric in effect for content (`is_blocked_between`); a profile row is hidden
  only from people its owner blocked, so the blocker can still find and unblock (D-061).
- Posts are visible to their author and trust & safety staff; to others only when active,
  not under a content hold, not blocked, and either followed or public from a public account.
- `can_view_recipe` is replaced so community recipes follow their trust tier (gap 10): Tier 1
  is followers-only, Tier 2 is public, a held recipe is hidden from everyone but its author and
  moderators (T33). Catalog behaviour is unchanged.
- Non-staff can never set a user recipe to Tier 3 or grant profile verification (triggers).

Revision ID: 0011
Revises: 0013
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0011"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UNITS = "('g','ml','pcs','tbsp','tsp','cup')"

TABLES = """
create extension if not exists citext with schema extensions;

create table app.public_profiles (
  user_id uuid primary key references app.profiles(id) on delete cascade,
  handle extensions.citext not null,
  display_name text not null,
  bio text,
  avatar_media_id uuid references app.media_assets(id) on delete set null,
  is_private boolean not null default false,
  verified_kind text,
  handle_changed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint uq_public_profiles_handle unique (handle),
  constraint ck_public_profiles_handle check (handle::text ~ '^[a-z0-9_.]{3,24}$'),
  constraint ck_public_profiles_display_name check (char_length(display_name) between 1 and 50),
  constraint ck_public_profiles_bio check (bio is null or char_length(bio) <= 280),
  constraint ck_public_profiles_verified check (verified_kind is null or verified_kind in ('staff','creator','brand'))
);

create table app.reserved_handles (
  handle extensions.citext primary key,
  reason text not null
);

create table app.handle_holds (
  handle extensions.citext primary key,
  user_id uuid not null references app.profiles(id) on delete cascade,
  held_until timestamptz not null
);

create table app.follows (
  follower_id uuid not null references app.profiles(id) on delete cascade,
  followee_id uuid not null references app.profiles(id) on delete cascade,
  created_at timestamptz not null default now(),
  constraint pk_follows primary key (follower_id, followee_id),
  constraint ck_follows_not_self check (follower_id <> followee_id)
);
create index follows_by_followee on app.follows (followee_id);

create table app.follow_requests (
  requester_id uuid not null references app.profiles(id) on delete cascade,
  target_id uuid not null references app.profiles(id) on delete cascade,
  status text not null default 'pending',
  created_at timestamptz not null default now(),
  decided_at timestamptz,
  constraint pk_follow_requests primary key (requester_id, target_id),
  constraint ck_follow_requests_status check (status in ('pending','approved','declined')),
  constraint ck_follow_requests_not_self check (requester_id <> target_id)
);
create index follow_requests_by_target on app.follow_requests (target_id) where status = 'pending';

create table app.blocks (
  blocker_id uuid not null references app.profiles(id) on delete cascade,
  blocked_id uuid not null references app.profiles(id) on delete cascade,
  created_at timestamptz not null default now(),
  constraint pk_blocks primary key (blocker_id, blocked_id),
  constraint ck_blocks_not_self check (blocker_id <> blocked_id)
);
create index blocks_by_blocked on app.blocks (blocked_id);

create table app.mutes (
  muter_id uuid not null references app.profiles(id) on delete cascade,
  muted_id uuid not null references app.profiles(id) on delete cascade,
  created_at timestamptz not null default now(),
  constraint pk_mutes primary key (muter_id, muted_id),
  constraint ck_mutes_not_self check (muter_id <> muted_id)
);

create table app.public_activities (
  id uuid primary key default gen_random_uuid(),
  author_id uuid not null references app.profiles(id) on delete cascade,
  household_id uuid references app.households(id) on delete set null,
  cook_event_id uuid references app.cook_events(id) on delete set null,
  recipe_version_id uuid references app.recipe_versions(id) on delete set null,
  caption text,
  visibility text not null,
  show_macros boolean not null default false,
  macro_snapshot jsonb,
  status text not null default 'active',
  created_at timestamptz not null default now(),
  edited_at timestamptz,
  deleted_at timestamptz,
  constraint ck_public_activities_caption check (caption is null or char_length(caption) <= 500),
  constraint ck_public_activities_visibility check (visibility in ('followers','public')),
  constraint ck_public_activities_status check (status in ('active','hidden_by_moderation','deleted')),
  constraint ck_public_activities_macros check (show_macros or macro_snapshot is null)
);
create index activities_by_author_time on app.public_activities (author_id, created_at desc, id desc)
  where status = 'active';
create index activities_public_time on app.public_activities (created_at desc, id desc)
  where status = 'active' and visibility = 'public';

create table app.public_activity_media (
  activity_id uuid not null references app.public_activities(id) on delete cascade,
  media_asset_id uuid not null references app.media_assets(id),
  position smallint not null,
  constraint pk_public_activity_media primary key (activity_id, position),
  constraint ck_public_activity_media_position check (position between 0 and 3)
);

create table app.activity_tags (
  activity_id uuid not null references app.public_activities(id) on delete cascade,
  tagged_user_id uuid not null references app.profiles(id) on delete cascade,
  status text not null default 'pending',
  created_at timestamptz not null default now(),
  decided_at timestamptz,
  constraint pk_activity_tags primary key (activity_id, tagged_user_id),
  constraint ck_activity_tags_status check (status in ('pending','accepted','declined'))
);
create index activity_tags_by_user on app.activity_tags (tagged_user_id);

create table app.activity_reactions (
  activity_id uuid not null references app.public_activities(id) on delete cascade,
  user_id uuid not null references app.profiles(id) on delete cascade,
  kind text not null default 'like',
  created_at timestamptz not null default now(),
  constraint pk_activity_reactions primary key (activity_id, user_id),
  constraint ck_activity_reactions_kind check (kind in ('like','yum','want_to_cook'))
);
create index reactions_by_user on app.activity_reactions (user_id);

create table app.activity_comments (
  id uuid primary key default gen_random_uuid(),
  activity_id uuid not null references app.public_activities(id) on delete cascade,
  author_id uuid references app.profiles(id) on delete set null,
  parent_id uuid references app.activity_comments(id) on delete cascade,
  body text,
  status text not null default 'active',
  created_at timestamptz not null default now(),
  edited_at timestamptz,
  deleted_at timestamptz,
  constraint ck_activity_comments_body check (body is null or char_length(body) between 1 and 1000),
  constraint ck_activity_comments_status check (status in ('active','hidden_by_moderation','deleted')),
  constraint ck_activity_comments_tombstone check (status = 'deleted' or body is not null)
);
create index comments_by_activity on app.activity_comments (activity_id, created_at, id);
create index comments_by_author on app.activity_comments (author_id);

create table app.activity_counters (
  activity_id uuid primary key references app.public_activities(id) on delete cascade,
  reactions integer not null default 0,
  comments integer not null default 0,
  updated_at timestamptz not null default now()
);

create table app.user_restrictions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references app.profiles(id) on delete cascade,
  kind text not null default 'posting',
  reason text not null,
  case_id uuid,
  starts_at timestamptz not null default now(),
  ends_at timestamptz,
  lifted_at timestamptz,
  created_by uuid,
  constraint ck_user_restrictions_kind check (kind in ('posting'))
);
create index restrictions_by_user on app.user_restrictions (user_id) where lifted_at is null;

create table app.content_holds (
  id uuid primary key default gen_random_uuid(),
  target_type text not null,
  target_id uuid not null,
  target_owner_id uuid,
  reason text not null,
  source_id uuid,
  created_at timestamptz not null default now(),
  released_at timestamptz,
  constraint ck_content_holds_target check (target_type in ('post','comment','profile','recipe')),
  constraint ck_content_holds_reason check (reason in ('rights_notice','moderation'))
);
create index holds_active on app.content_holds (target_type, target_id) where released_at is null;

create table app.moderation_cases (
  id uuid primary key default gen_random_uuid(),
  target_type text not null,
  target_id uuid not null,
  target_owner_id uuid,
  source text not null,
  priority text not null default 'normal',
  status text not null default 'open',
  reason text not null,
  evidence jsonb not null default '{}'::jsonb,
  report_count integer not null default 0,
  opened_at timestamptz not null default now(),
  sla_due_at timestamptz not null,
  first_response_at timestamptz,
  closed_at timestamptz,
  assigned_to uuid,
  constraint ck_moderation_cases_target check (target_type in ('post','comment','profile','recipe','message')),
  constraint ck_moderation_cases_source check
    (source in ('report','watchlist','rights_notice','duplicate_check','tier_review','csam')),
  constraint ck_moderation_cases_priority check (priority in ('normal','high','urgent')),
  constraint ck_moderation_cases_status check (status in ('open','actioned','dismissed'))
);
create unique index one_open_case_per_target on app.moderation_cases (target_type, target_id)
  where status = 'open';
create index cases_queue on app.moderation_cases (status, priority, sla_due_at);
create index cases_by_owner on app.moderation_cases (target_owner_id);

create table app.reports (
  id uuid primary key default gen_random_uuid(),
  reporter_id uuid references app.profiles(id) on delete set null,
  target_type text not null,
  target_id uuid not null,
  reason text not null,
  details text,
  status text not null default 'open',
  case_id uuid references app.moderation_cases(id),
  created_at timestamptz not null default now(),
  constraint ck_reports_target check (target_type in ('post','comment','profile','recipe','message')),
  constraint ck_reports_reason check (reason in ('spam','harassment','hate','nudity','violence',
    'eating_disorder','self_harm','impersonation','copyright','csam','misinformation','other')),
  constraint ck_reports_details check (details is null or char_length(details) <= 1000),
  constraint ck_reports_status check (status in ('open','closed'))
);
create unique index one_open_report_per_target on app.reports (reporter_id, target_type, target_id)
  where status = 'open';

create table app.moderation_actions (
  id uuid primary key default gen_random_uuid(),
  case_id uuid not null references app.moderation_cases(id),
  actor_id uuid,
  action text not null,
  note text,
  created_at timestamptz not null default now(),
  constraint ck_moderation_actions_action check (action in ('hide','restore','remove','warn',
    'suspend_posting','dismiss','feature','uphold_notice','reject_notice')),
  constraint ck_moderation_actions_note check (note is null or char_length(note) <= 1000)
);

create table app.appeals (
  id uuid primary key default gen_random_uuid(),
  case_id uuid not null references app.moderation_cases(id),
  appellant_id uuid references app.profiles(id) on delete set null,
  body text not null,
  status text not null default 'open',
  created_at timestamptz not null default now(),
  sla_due_at timestamptz not null,
  decided_at timestamptz,
  decided_by uuid,
  decision_note text,
  constraint uq_appeals_case_appellant unique (case_id, appellant_id),
  constraint ck_appeals_body check (char_length(body) between 1 and 2000),
  constraint ck_appeals_status check (status in ('open','upheld','overturned'))
);

create table app.rights_notices (
  id uuid primary key,
  claimant_name text not null,
  claimant_email text not null,
  target_type text not null,
  target_id uuid not null,
  work_claimed text not null,
  good_faith boolean not null default false,
  accuracy_attested boolean not null default false,
  signature text,
  complete boolean not null,
  status text not null default 'received',
  target_owner_id uuid,
  case_id uuid,
  ip_digest text,
  received_at timestamptz not null default now(),
  actioned_at timestamptz,
  decided_at timestamptz,
  constraint ck_rights_notices_target check (target_type in ('post','comment','profile','recipe')),
  constraint ck_rights_notices_status check
    (status in ('received','incomplete','hidden_pending_review','upheld','rejected')),
  constraint ck_rights_notices_sizes check (char_length(claimant_name) <= 200
    and char_length(claimant_email) <= 320 and char_length(work_claimed) <= 2000
    and (signature is null or char_length(signature) <= 200))
);
create index notices_by_owner on app.rights_notices (target_owner_id, status, decided_at);

create table app.ugc_recipe_lines (
  id uuid primary key default gen_random_uuid(),
  recipe_version_id uuid not null references app.recipe_versions(id) on delete cascade,
  position smallint not null,
  original_text text not null,
  ingredient_id uuid references app.ingredients(id),
  amount numeric(10,3),
  unit text,
  preparation_note text,
  confidence numeric(3,2) not null default 0,
  status text not null,
  constraint uq_ugc_recipe_lines_position unique (recipe_version_id, position),
  constraint ck_ugc_recipe_lines_text check (char_length(original_text) between 1 and 200),
  constraint ck_ugc_recipe_lines_amount check (amount is null or amount > 0),
  constraint ck_ugc_recipe_lines_unit check (unit is null or unit in __UNITS__),
  constraint ck_ugc_recipe_lines_confidence check (confidence between 0 and 1),
  constraint ck_ugc_recipe_lines_status check (status in ('auto','needs_confirmation','confirmed','unmapped'))
);

create table app.ugc_recipe_state (
  recipe_id uuid primary key references app.recipes(id) on delete cascade,
  requested_tier smallint,
  check_status text not null default 'none',
  check_results jsonb not null default '{}'::jsonb,
  near_duplicate_score numeric(4,3),
  nutrition_status text not null default 'incomplete',
  updated_at timestamptz not null default now(),
  constraint ck_ugc_recipe_state_check check (check_status in ('none','pending','passed','failed','in_review')),
  constraint ck_ugc_recipe_state_nutrition check (nutrition_status in ('complete','incomplete'))
);

create table app.notifications (
  id uuid primary key default gen_random_uuid(),
  recipient_id uuid not null references app.profiles(id) on delete cascade,
  kind text not null,
  group_key text not null,
  actor_ids uuid[] not null default '{}',
  actor_count integer not null default 0,
  object_ref text not null,
  data jsonb not null default '{}'::jsonb,
  read_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  pushed_at timestamptz,
  push_state text not null default 'pending',
  constraint ck_notifications_kind check
    (kind in ('reaction','comment','reply','follow','follow_request','tag','system')),
  constraint ck_notifications_push check (push_state in ('pending','sent','skipped','deferred'))
);
create index notifications_by_recipient on app.notifications (recipient_id, created_at desc, id desc);
create index notifications_open_group on app.notifications (recipient_id, group_key) where read_at is null;

create table app.social_notification_prefs (
  user_id uuid not null references app.profiles(id) on delete cascade,
  kind text not null,
  channel text not null,
  enabled boolean not null,
  constraint pk_social_notification_prefs primary key (user_id, kind, channel),
  constraint ck_social_notification_prefs_kind check
    (kind in ('reaction','comment','reply','follow','follow_request','tag','system')),
  constraint ck_social_notification_prefs_channel check (channel in ('push','email','in_app'))
);
""".replace("__UNITS__", UNITS)

FUNCTIONS = """
create or replace function app.has_blocked(blocker uuid, target uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select blocker is not null and target is not null and exists (
     select 1 from app.blocks b where b.blocker_id = blocker and b.blocked_id = target) $$;

create or replace function app.is_blocked_between(a uuid, b uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select a is not null and b is not null and exists (
     select 1 from app.blocks x
     where (x.blocker_id = a and x.blocked_id = b) or (x.blocker_id = b and x.blocked_id = a)) $$;

create or replace function app.follows_user(target uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (
     select 1 from app.follows f where f.follower_id = app.current_user_id() and f.followee_id = target) $$;

create or replace function app.is_private_account(uid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select coalesce((select p.is_private from app.public_profiles p where p.user_id = uid), true) $$;

create or replace function app.is_content_held(t text, tid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (
     select 1 from app.content_holds h
     where h.target_type = t and h.target_id = tid and h.released_at is null) $$;

create or replace function app.is_tagged_in(aid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (
     select 1 from app.activity_tags t where t.activity_id = aid and t.tagged_user_id = app.current_user_id()
       and t.status in ('pending','accepted')) $$;

-- Handle uniqueness regardless of who can see whom (a block must not make a handle look free).
create or replace function app.handle_in_use(h text) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (select 1 from app.public_profiles p
                  where p.handle::text = lower(h) and p.user_id <> coalesce(app.current_user_id(), p.user_id))
       or exists (select 1 from app.handle_holds x
                  where x.handle::text = lower(h) and x.held_until > now()
                    and x.user_id <> coalesce(app.current_user_id(), x.user_id)) $$;

-- Whether the caller may post a cook: 'member' (active member of its household), 'other' or
-- 'none' (no such cook). Never reveals the household itself (T28).
create or replace function app.cook_event_access(cid uuid) returns text
  language sql stable security definer set search_path = app, pg_temp as
$$ select case when c.id is null then 'none'
              when app.is_household_member(c.household_id) then 'member' else 'other' end
   from (select 1) one left join app.cook_events c on c.id = cid $$;

create or replace function app.is_active_member(uid uuid, hid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (
     select 1 from app.household_members m
     where m.household_id = hid and m.user_id = uid and m.status = 'active') $$;

create or replace function app.follow_counts(uid uuid, out followers bigint, out following bigint)
  language sql stable security definer set search_path = app, pg_temp as
$$ select (select count(*) from app.follows f where f.followee_id = uid),
          (select count(*) from app.follows f where f.follower_id = uid) $$;

-- Integrity filter for ranked surfaces: open high/urgent case or an active posting restriction.
create or replace function app.is_integrity_flagged(author uuid, aid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (select 1 from app.moderation_cases c where c.target_type = 'post' and c.target_id = aid
                    and c.status = 'open' and c.priority in ('high','urgent'))
       or exists (select 1 from app.user_restrictions r where r.user_id = author and r.lifted_at is null
                    and r.starts_at <= now() and (r.ends_at is null or r.ends_at > now())) $$;

create or replace function app.has_posting_restriction(uid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (select 1 from app.user_restrictions r where r.user_id = uid and r.kind = 'posting'
                    and r.lifted_at is null and r.starts_at <= now()
                    and (r.ends_at is null or r.ends_at > now())) $$;

-- One open case per target; a new signal raises priority and shortens the SLA, never lowers them.
create or replace function app.open_moderation_case(
  p_target_type text, p_target_id uuid, p_owner uuid, p_source text, p_priority text, p_reason text,
  p_evidence jsonb) returns uuid
  language plpgsql security definer set search_path = app, pg_temp as
$$
declare
  cid uuid;
  sla interval := case p_priority when 'urgent' then interval '1 hour'
                                  when 'high' then interval '24 hours' else interval '72 hours' end;
begin
  insert into app.moderation_cases as c (target_type, target_id, target_owner_id, source, priority, reason,
                                         evidence, report_count, sla_due_at)
  values (p_target_type, p_target_id, p_owner, p_source, p_priority, p_reason, coalesce(p_evidence, '{}'::jsonb),
          case when p_source = 'report' then 1 else 0 end, now() + sla)
  on conflict (target_type, target_id) where status = 'open' do update set
    report_count = c.report_count + excluded.report_count,
    priority = case when array_position(array['normal','high','urgent'], excluded.priority)
                         > array_position(array['normal','high','urgent'], c.priority)
                    then excluded.priority else c.priority end,
    sla_due_at = least(c.sla_due_at, excluded.sla_due_at),
    evidence = c.evidence || excluded.evidence
  returning c.id into cid;
  return cid;
end $$;

-- Community recipes follow their trust tier (gap 10); catalog visibility is unchanged.
create or replace function app.can_view_recipe(rid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (
     select 1 from app.recipes r
     where r.id = rid and (
       r.author_id = app.current_user_id()
       or app.is_staff('editor')
       or app.is_staff('trust_safety')
       or (r.household_id is not null and app.is_household_member(r.household_id)
           and not app.is_content_held('recipe', r.id))
       or (r.status = 'published' and r.owner_type = 'catalog' and r.trust_tier >= 2)
       or (r.status = 'published' and r.owner_type = 'user' and r.trust_tier >= 1
           and not app.is_content_held('recipe', r.id)
           and not app.is_blocked_between(r.author_id, app.current_user_id())
           and (r.trust_tier >= 2 or app.follows_user(r.author_id))))) $$;

create or replace function app.guard_user_recipe_tier() returns trigger
  language plpgsql security definer set search_path = app, pg_temp as
$$
begin
  if new.owner_type = 'user' and new.trust_tier >= 2
     and (tg_op = 'INSERT' or new.trust_tier > old.trust_tier)
     and app.current_user_id() is not null
     and not (app.is_staff('trust_safety') or app.is_staff('editor')) then
    -- Tier 2 is granted by the worker after its checks; Tier 3 only by staff review (gap 10).
    raise exception 'only the automated checks or staff review can raise this tier' using errcode = '42501';
  end if;
  return new;
end $$;

create trigger user_recipe_tier_guard before insert or update of trust_tier on app.recipes
  for each row execute function app.guard_user_recipe_tier();

create or replace function app.guard_profile_verification() returns trigger
  language plpgsql security definer set search_path = app, pg_temp as
$$
begin
  if new.verified_kind is distinct from (case when tg_op = 'INSERT' then null else old.verified_kind end)
     and app.current_user_id() is not null and not app.is_staff('trust_safety') then
    raise exception 'verification is staff-granted only' using errcode = '42501';
  end if;
  return new;
end $$;

create trigger profile_verification_guard before insert or update on app.public_profiles
  for each row execute function app.guard_profile_verification();

-- Members may edit their own text and delete; only staff move moderation state or ownership.
create or replace function app.guard_activity_update() returns trigger
  language plpgsql security definer set search_path = app, pg_temp as
$$
begin
  if app.current_user_id() is null or app.is_staff('trust_safety') then return new; end if;
  if new.author_id is distinct from old.author_id or new.household_id is distinct from old.household_id
     or new.cook_event_id is distinct from old.cook_event_id
     or new.recipe_version_id is distinct from old.recipe_version_id
     or (new.status is distinct from old.status and new.status <> 'deleted') then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  return new;
end $$;

create trigger activity_update_guard before update on app.public_activities
  for each row execute function app.guard_activity_update();

create or replace function app.guard_comment_update() returns trigger
  language plpgsql security definer set search_path = app, pg_temp as
$$
begin
  if app.current_user_id() is null or app.is_staff('trust_safety') then return new; end if;
  if new.author_id is distinct from old.author_id or new.activity_id is distinct from old.activity_id
     or new.parent_id is distinct from old.parent_id
     or (new.status is distinct from old.status and new.status <> 'deleted')
     or (new.body is distinct from old.body and new.body is not null
         and old.author_id is distinct from app.current_user_id()) then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  return new;
end $$;

create trigger comment_update_guard before update on app.activity_comments
  for each row execute function app.guard_comment_update();

-- Authors may only request checks; results are written by the worker or staff.
create or replace function app.guard_ugc_state() returns trigger
  language plpgsql security definer set search_path = app, pg_temp as
$$
begin
  if app.current_user_id() is null or app.is_staff('trust_safety') then return new; end if;
  if new.check_status not in ('none','pending')
     and (tg_op = 'INSERT' or new.check_status is distinct from old.check_status) then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  if tg_op = 'UPDATE' and new.near_duplicate_score is distinct from old.near_duplicate_score then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  return new;
end $$;

create trigger ugc_state_guard before insert or update on app.ugc_recipe_state
  for each row execute function app.guard_ugc_state();

-- Verified handles for the impersonation check, regardless of blocks (gap 9).
create or replace function app.verified_handles() returns setof text
  language sql stable security definer set search_path = app, pg_temp as
$$ select p.handle::text from app.public_profiles p
   where p.verified_kind is not null and p.user_id <> coalesce(app.current_user_id(), p.user_id) $$;

create or replace function app.owns_case(cid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (select 1 from app.moderation_cases c
                  where c.id = cid and c.target_owner_id = app.current_user_id()) $$;

-- What an owner may know about decisions on their content: never evidence, notes or open reports.
create or replace function app.my_moderation_decisions()
  returns table (case_id uuid, target_type text, target_id uuid, status text, source text,
                 opened_at timestamptz, closed_at timestamptz, last_action text, appeal_status text)
  language sql stable security definer set search_path = app, pg_temp as
$$ select c.id, c.target_type, c.target_id, c.status, c.source, c.opened_at, c.closed_at,
          (select a.action from app.moderation_actions a where a.case_id = c.id
             order by a.created_at desc limit 1),
          (select ap.status from app.appeals ap where ap.case_id = c.id
             and ap.appellant_id = app.current_user_id())
   from app.moderation_cases c
   where c.target_owner_id = app.current_user_id()
     and (c.source = 'rights_notice' or exists (select 1 from app.moderation_actions a
          where a.case_id = c.id and a.action in ('hide','remove','warn','suspend_posting')))
   order by c.opened_at desc $$;
"""

FUNCTION_SIGNATURES = [
    "has_blocked(uuid, uuid)",
    "is_blocked_between(uuid, uuid)",
    "follows_user(uuid)",
    "is_private_account(uuid)",
    "is_content_held(text, uuid)",
    "is_tagged_in(uuid)",
    "handle_in_use(text)",
    "cook_event_access(uuid)",
    "is_active_member(uuid, uuid)",
    "follow_counts(uuid)",
    "is_integrity_flagged(uuid, uuid)",
    "has_posting_restriction(uuid)",
    "open_moderation_case(text, uuid, uuid, text, text, text, jsonb)",
    "verified_handles()",
    "owns_case(uuid)",
    "my_moderation_decisions()",
]

ME = "app.current_user_id()"
TS = "app.is_staff('trust_safety')"
# A post's child rows are visible when the post itself is (the subquery applies its RLS).
POST_VISIBLE = "exists (select 1 from app.public_activities a where a.id = activity_id)"
POST_MINE = f"exists (select 1 from app.public_activities a where a.id = activity_id and a.author_id = {ME})"

POLICIES: list[tuple[str, list[str]]] = [
    (
        "public_profiles",
        [
            "create policy public_profiles_read on app.public_profiles for select using ("
            f" user_id = {ME} or {TS} or (not app.has_blocked(user_id, {ME})"
            "  and not app.is_content_held('profile', user_id)))",
            f"create policy public_profiles_insert on app.public_profiles for insert with check (user_id = {ME})",
            "create policy public_profiles_update on app.public_profiles for update"
            f" using (user_id = {ME} or {TS}) with check (user_id = {ME} or {TS})",
            f"create policy public_profiles_delete on app.public_profiles for delete using (user_id = {ME})",
        ],
    ),
    (
        "reserved_handles",
        [
            "create policy reserved_read on app.reserved_handles for select using (true)",
            f"create policy reserved_write on app.reserved_handles for all using ({TS}) with check ({TS})",
        ],
    ),
    (
        "handle_holds",
        [
            f"create policy holds_read on app.handle_holds for select using (user_id = {ME})",
            f"create policy holds_own_insert on app.handle_holds for insert with check (user_id = {ME})",
            f"create policy holds_own_delete on app.handle_holds for delete using (user_id = {ME})",
        ],
    ),
    (
        "follows",
        [
            "create policy follows_read on app.follows for select"
            f" using (follower_id = {ME} or followee_id = {ME} or {TS})",
            "create policy follows_insert on app.follows for insert with check ("
            f" (follower_id = {ME} and not app.is_blocked_between(follower_id, followee_id)"
            "  and not app.is_private_account(followee_id))"
            f" or (followee_id = {ME} and exists (select 1 from app.follow_requests r"
            "   where r.requester_id = follower_id and r.target_id = followee_id and r.status = 'pending')))",
            f"create policy follows_delete on app.follows for delete using (follower_id = {ME} or followee_id = {ME})",
        ],
    ),
    (
        "follow_requests",
        [
            "create policy follow_requests_read on app.follow_requests for select"
            f" using (requester_id = {ME} or target_id = {ME})",
            "create policy follow_requests_insert on app.follow_requests for insert"
            f" with check (requester_id = {ME} and not app.is_blocked_between(requester_id, target_id))",
            "create policy follow_requests_update on app.follow_requests for update"
            f" using (target_id = {ME} or requester_id = {ME})"
            f" with check (target_id = {ME} or (requester_id = {ME} and status = 'pending'))",
            "create policy follow_requests_delete on app.follow_requests for delete"
            f" using (requester_id = {ME} or target_id = {ME})",
        ],
    ),
    (
        "blocks",
        [
            "create policy blocks_own on app.blocks for all"
            f" using (blocker_id = {ME}) with check (blocker_id = {ME})",
            f"create policy blocks_staff on app.blocks for select using ({TS})",
        ],
    ),
    (
        "mutes",
        [
            f"create policy mutes_own on app.mutes for all using (muter_id = {ME}) with check (muter_id = {ME})"
        ],
    ),
    (
        "public_activities",
        [
            "create policy activities_read on app.public_activities for select using ("
            f" author_id = {ME} or {TS} or (status = 'active'"
            "  and not app.is_content_held('post', id)"
            f"  and not app.is_blocked_between(author_id, {ME})"
            "  and (app.follows_user(author_id) or app.is_tagged_in(id)"
            "       or (visibility = 'public' and not app.is_private_account(author_id)))))",
            "create policy activities_insert on app.public_activities for insert with check ("
            f" author_id = {ME} and (cook_event_id is null"
            "  or app.cook_event_access(cook_event_id) = 'member'))",
            "create policy activities_update on app.public_activities for update"
            f" using (author_id = {ME} or {TS}) with check (author_id = {ME} or {TS})",
        ],
    ),
    (
        "public_activity_media",
        [
            f"create policy activity_media_read on app.public_activity_media for select using ({POST_VISIBLE})",
            "create policy activity_media_write on app.public_activity_media for all"
            f" using ({POST_MINE}) with check ({POST_MINE} and exists (select 1 from app.media_assets m"
            f"   where m.id = media_asset_id and m.owner_user_id = {ME}))",
        ],
    ),
    (
        "activity_tags",
        [
            "create policy tags_read on app.activity_tags for select using ("
            f" tagged_user_id = {ME} or {TS} or {POST_MINE} or (status = 'accepted' and {POST_VISIBLE}))",
            f"create policy tags_insert on app.activity_tags for insert with check ({POST_MINE})",
            "create policy tags_update on app.activity_tags for update"
            f" using (tagged_user_id = {ME}) with check (tagged_user_id = {ME})",
            "create policy tags_delete on app.activity_tags for delete"
            f" using (tagged_user_id = {ME} or {POST_MINE})",
        ],
    ),
    (
        "activity_reactions",
        [
            f"create policy reactions_read on app.activity_reactions for select using ({POST_VISIBLE})",
            "create policy reactions_insert on app.activity_reactions for insert"
            f" with check (user_id = {ME} and {POST_VISIBLE})",
            "create policy reactions_update on app.activity_reactions for update"
            f" using (user_id = {ME}) with check (user_id = {ME})",
            f"create policy reactions_delete on app.activity_reactions for delete using (user_id = {ME})",
        ],
    ),
    (
        "activity_comments",
        [
            "create policy comments_read on app.activity_comments for select using ("
            f" {TS} or author_id = {ME} or ({POST_VISIBLE} and status <> 'hidden_by_moderation'"
            " and not app.is_content_held('comment', id)))",
            "create policy comments_insert on app.activity_comments for insert"
            f" with check (author_id = {ME} and {POST_VISIBLE})",
            "create policy comments_update on app.activity_comments for update"
            f" using (author_id = {ME} or {POST_MINE} or {TS})"
            f" with check (author_id = {ME} or {POST_MINE} or {TS})",
        ],
    ),
    (
        "activity_counters",
        [f"create policy counters_read on app.activity_counters for select using ({POST_VISIBLE})"],
    ),
    (
        "user_restrictions",
        [
            f"create policy restrictions_read on app.user_restrictions for select using (user_id = {ME} or {TS})",
            f"create policy restrictions_staff on app.user_restrictions for all using ({TS}) with check ({TS})",
        ],
    ),
    (
        "content_holds",
        [
            "create policy content_holds_read on app.content_holds for select"
            f" using (target_owner_id = {ME} or {TS})",
            f"create policy content_holds_staff on app.content_holds for all using ({TS}) with check ({TS})",
        ],
    ),
    (
        "moderation_cases",
        [
            f"create policy cases_read on app.moderation_cases for select using ({TS})",
            f"create policy cases_staff on app.moderation_cases for all using ({TS}) with check ({TS})",
        ],
    ),
    (
        "reports",
        [
            f"create policy reports_read on app.reports for select using (reporter_id = {ME} or {TS})",
            f"create policy reports_insert on app.reports for insert with check (reporter_id = {ME})",
            f"create policy reports_staff on app.reports for update using ({TS}) with check ({TS})",
        ],
    ),
    (
        "moderation_actions",
        [
            f"create policy actions_read on app.moderation_actions for select using ({TS})",
            f"create policy actions_staff on app.moderation_actions for insert with check ({TS})",
        ],
    ),
    (
        "appeals",
        [
            f"create policy appeals_read on app.appeals for select using (appellant_id = {ME} or {TS})",
            "create policy appeals_insert on app.appeals for insert with check ("
            f" appellant_id = {ME} and app.owns_case(case_id))",
            f"create policy appeals_staff on app.appeals for update using ({TS}) with check ({TS})",
        ],
    ),
    (
        "rights_notices",
        [
            # The public form inserts without an identity; only trust & safety can read notices.
            "create policy notices_insert on app.rights_notices for insert with check ("
            " status in ('received','incomplete') and target_owner_id is null and case_id is null)",
            f"create policy notices_staff on app.rights_notices for all using ({TS}) with check ({TS})",
        ],
    ),
    (
        "ugc_recipe_lines",
        [
            "create policy ugc_lines_read on app.ugc_recipe_lines for select using ("
            " exists (select 1 from app.recipe_versions v where v.id = recipe_version_id))",
            "create policy ugc_lines_write on app.ugc_recipe_lines for all using ("
            " exists (select 1 from app.recipe_versions v join app.recipes r on r.id = v.recipe_id"
            f"   where v.id = recipe_version_id and r.owner_type = 'user' and r.author_id = {ME}))"
            " with check ("
            " exists (select 1 from app.recipe_versions v join app.recipes r on r.id = v.recipe_id"
            f"   where v.id = recipe_version_id and r.owner_type = 'user' and r.author_id = {ME}))",
        ],
    ),
    (
        "ugc_recipe_state",
        [
            "create policy ugc_state_read on app.ugc_recipe_state for select using ("
            f" {TS} or exists (select 1 from app.recipes r where r.id = recipe_id))",
            "create policy ugc_state_write on app.ugc_recipe_state for all using ("
            f" exists (select 1 from app.recipes r where r.id = recipe_id and r.author_id = {ME}) or {TS})"
            " with check ("
            f" exists (select 1 from app.recipes r where r.id = recipe_id and r.author_id = {ME}) or {TS})",
        ],
    ),
    (
        "notifications",
        [
            f"create policy notifications_read on app.notifications for select using (recipient_id = {ME})",
            "create policy notifications_mark_read on app.notifications for update"
            f" using (recipient_id = {ME}) with check (recipient_id = {ME})",
        ],
    ),
    (
        "social_notification_prefs",
        [
            "create policy social_prefs_own on app.social_notification_prefs for all"
            f" using (user_id = {ME}) with check (user_id = {ME})",
        ],
    ),
]

# Generic reserved words; confusable spellings are caught by the skeleton check in code.
RESERVED = [
    ("cookcircle", "brand"),
    ("cook_circle", "brand"),
    ("cookcircleapp", "brand"),
    ("cookcircle_official", "brand"),
    ("official", "brand"),
    ("admin", "staff"),
    ("administrator", "staff"),
    ("root", "staff"),
    ("staff", "staff"),
    ("team", "staff"),
    ("moderator", "staff"),
    ("mod", "staff"),
    ("mods", "staff"),
    ("trust_safety", "staff"),
    ("trustandsafety", "staff"),
    ("support", "staff"),
    ("help", "staff"),
    ("helpdesk", "staff"),
    ("security", "staff"),
    ("privacy", "staff"),
    ("legal", "staff"),
    ("copyright", "staff"),
    ("abuse", "staff"),
    ("safety", "staff"),
    ("system", "system"),
    ("api", "system"),
    ("www", "system"),
    ("app", "system"),
    ("about", "system"),
    ("settings", "system"),
    ("login", "system"),
    ("signup", "system"),
    ("me", "system"),
    ("null", "system"),
    ("undefined", "system"),
    ("anonymous", "system"),
    ("deleted", "system"),
    ("deleted_user", "system"),
    ("nedic", "partner"),
    ("health_canada", "partner"),
    ("healthcanada", "partner"),
    ("dietitian", "credential"),
    ("dietitians", "credential"),
    ("nutritionist", "credential"),
]


def _statements(sql: str) -> list[str]:
    """Split on top-level semicolons, keeping $$-quoted bodies intact (asyncpg: one statement per call)."""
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
    _run(TABLES)
    _run(FUNCTIONS)
    for sig in FUNCTION_SIGNATURES:
        op.execute(f"revoke all on function app.{sig} from public")
        op.execute(f"grant execute on function app.{sig} to cookcircle_app, cookcircle_worker_grp")
    for table, policies in POLICIES:
        op.execute(f"alter table app.{table} enable row level security")
        for policy in policies:
            op.execute(policy)
    rows = ", ".join(f"('{h}', '{r}')" for h, r in RESERVED)
    op.execute(f"insert into app.reserved_handles (handle, reason) values {rows} on conflict do nothing")


ORIGINAL_CAN_VIEW_RECIPE = """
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
       or app.is_staff('trust_safety'))) $$
"""


def downgrade() -> None:
    op.execute("drop trigger if exists user_recipe_tier_guard on app.recipes")
    op.execute("drop function if exists app.guard_user_recipe_tier()")
    op.execute(ORIGINAL_CAN_VIEW_RECIPE)
    for table in reversed([t for t, _ in POLICIES]):
        op.execute(f"drop table if exists app.{table} cascade")
    op.execute("drop function if exists app.guard_profile_verification()")
    for fn in ("guard_activity_update()", "guard_comment_update()", "guard_ugc_state()"):
        op.execute(f"drop function if exists app.{fn} cascade")
    for sig in FUNCTION_SIGNATURES:
        op.execute(f"drop function if exists app.{sig}")
