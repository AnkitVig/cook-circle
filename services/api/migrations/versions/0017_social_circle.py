"""Social Circle release 1: post kinds and audience, circles, invite links, gatherings (spec 020).

- `public_activities` gains `kind`, a `circle` audience and `expires_at`. The read policy hides
  circle posts from non-members and expired cooking cards from everyone but the author (T53, T54).
- Circles: private groups. Membership is `invited` → `active`. Role and state changes are guarded
  by a trigger (only the owner changes roles; only the invitee accepts).
- Invite links: single-use, expiring token hashes, redeemed only through a definer function that
  refuses blocked pairs (T57).
- Gatherings: guest state changes only through definer functions that lock the gathering row
  first, so the guest limit, link-guest approval and waitlist order hold in the database (T58).
  Exact addresses and dietary notes live in their own tables with host/accepted-only RLS (T58, T59).
- Gathering chats are conversations of kind `gathering`; their members are synced from the
  accepted guests. Blocked senders are already hidden by the 0015 message policy.

Revision ID: 0017
Revises: 0016
"""

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

ME = "app.current_user_id()"
TS = "app.is_staff('trust_safety')"

TABLES = """
create table app.circles (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  description text,
  owner_id uuid not null references app.profiles(id) on delete cascade,
  member_cap integer not null default 150,
  created_at timestamptz not null default now(),
  deleted_at timestamptz,
  constraint ck_circles_name check (char_length(btrim(name)) between 1 and 60),
  constraint ck_circles_description check (description is null or char_length(description) <= 280),
  constraint ck_circles_cap check (member_cap between 2 and 150)
);
create index circles_by_owner on app.circles (owner_id);

create table app.circle_members (
  circle_id uuid not null references app.circles(id) on delete cascade,
  user_id uuid not null references app.profiles(id) on delete cascade,
  role text not null default 'member',
  state text not null default 'invited',
  invited_by uuid references app.profiles(id) on delete set null,
  created_at timestamptz not null default now(),
  joined_at timestamptz,
  constraint pk_circle_members primary key (circle_id, user_id),
  constraint ck_circle_members_role check (role in ('owner','admin','member')),
  constraint ck_circle_members_state check (state in ('invited','active')),
  constraint ck_circle_members_joined check ((state = 'active') = (joined_at is not null)),
  constraint ck_circle_members_owner_active check (role <> 'owner' or state = 'active')
);
create unique index one_owner_per_circle on app.circle_members (circle_id) where role = 'owner';
create index circle_members_by_user on app.circle_members (user_id);

alter table app.public_activities add column kind text not null default 'cook';
update app.public_activities set kind = 'food_update' where is_food_update;
alter table app.public_activities add column circle_id uuid references app.circles(id) on delete cascade;
alter table app.public_activities add column expires_at timestamptz;
alter table app.public_activities drop constraint ck_public_activities_visibility;
alter table app.public_activities add constraint ck_public_activities_visibility
  check (visibility in ('followers','public','circle'));
alter table app.public_activities add constraint ck_public_activities_kind
  check (kind in ('cook','food_update','photo','cooking_tonight','cooking_week'));
alter table app.public_activities add constraint ck_public_activities_kind_food_update
  check ((kind = 'food_update') = is_food_update);
alter table app.public_activities add constraint ck_public_activities_circle
  check ((visibility = 'circle') = (circle_id is not null));
alter table app.public_activities add constraint ck_public_activities_expiry
  check (expires_at is null or kind in ('cooking_tonight','cooking_week'));
alter table app.public_activities add constraint ck_public_activities_share_projection
  check (kind not in ('photo','cooking_tonight','cooking_week') or (household_id is null
    and cook_event_id is null and recipe_version_id is null and macro_snapshot is null and not show_macros));
create index activities_by_circle_time on app.public_activities (circle_id, created_at desc, id desc)
  where circle_id is not null;

create table app.activity_dishes (
  activity_id uuid not null references app.public_activities(id) on delete cascade,
  position smallint not null,
  label text not null,
  recipe_id uuid references app.recipes(id) on delete set null,
  constraint pk_activity_dishes primary key (activity_id, position),
  constraint ck_activity_dishes_position check (position between 0 and 11),
  constraint ck_activity_dishes_label check (char_length(btrim(label)) between 1 and 80)
);

create table app.social_invites (
  id uuid primary key default gen_random_uuid(),
  target_kind text not null,
  target_id uuid not null,
  created_by uuid not null references app.profiles(id) on delete cascade,
  token_hash text not null unique,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null default now() + interval '7 days',
  redeemed_by uuid references app.profiles(id) on delete set null,
  redeemed_at timestamptz,
  revoked_at timestamptz,
  constraint ck_social_invites_kind check (target_kind in ('circle','gathering'))
);
create index social_invites_by_target on app.social_invites (target_kind, target_id);

create table app.gatherings (
  id uuid primary key default gen_random_uuid(),
  host_id uuid not null references app.profiles(id) on delete cascade,
  kind text not null,
  title text not null,
  details text,
  starts_at timestamptz not null,
  ends_at timestamptz,
  neighbourhood text not null,
  guest_limit integer,
  circle_id uuid references app.circles(id) on delete set null,
  status text not null default 'scheduled',
  conversation_id uuid references app.conversations(id) on delete set null,
  address_purged_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint ck_gatherings_kind check (kind in ('potluck','lunch','dinner')),
  constraint ck_gatherings_title check (char_length(btrim(title)) between 1 and 80),
  constraint ck_gatherings_details check (details is null or char_length(details) <= 1000),
  constraint ck_gatherings_neighbourhood check (char_length(btrim(neighbourhood)) between 1 and 60),
  constraint ck_gatherings_guest_limit check (guest_limit is null or guest_limit between 1 and 50),
  constraint ck_gatherings_status check (status in ('scheduled','cancelled')),
  constraint ck_gatherings_ends check (ends_at is null or ends_at > starts_at)
);
create index gatherings_by_host on app.gatherings (host_id, starts_at);
create index gatherings_by_circle on app.gatherings (circle_id) where circle_id is not null;
create index gatherings_by_start on app.gatherings (starts_at);

create table app.gathering_guests (
  gathering_id uuid not null references app.gatherings(id) on delete cascade,
  user_id uuid not null references app.profiles(id) on delete cascade,
  source text not null,
  rsvp text not null default 'invited',
  status text not null default 'none',
  invited_by uuid references app.profiles(id) on delete set null,
  status_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  constraint pk_gathering_guests primary key (gathering_id, user_id),
  constraint ck_gathering_guests_source check (source in ('direct','circle','link')),
  constraint ck_gathering_guests_rsvp check (rsvp in ('invited','going','maybe','declined')),
  constraint ck_gathering_guests_status check (status in ('none','pending','accepted','waitlisted')),
  constraint ck_gathering_guests_going check (status = 'none' or rsvp = 'going')
);
create index gathering_guests_by_user on app.gathering_guests (user_id);

create table app.gathering_addresses (
  gathering_id uuid primary key references app.gatherings(id) on delete cascade,
  address text not null,
  constraint ck_gathering_addresses_address check (char_length(btrim(address)) between 1 and 200)
);

create table app.gathering_dietary_notes (
  gathering_id uuid not null,
  user_id uuid not null,
  note text not null,
  updated_at timestamptz not null default now(),
  constraint pk_gathering_dietary_notes primary key (gathering_id, user_id),
  constraint fk_gathering_dietary_notes_guest foreign key (gathering_id, user_id)
    references app.gathering_guests (gathering_id, user_id) on delete cascade,
  constraint ck_gathering_dietary_notes_note check (char_length(btrim(note)) between 1 and 280)
);

create table app.gathering_dish_slots (
  id uuid primary key default gen_random_uuid(),
  gathering_id uuid not null references app.gatherings(id) on delete cascade,
  position smallint not null,
  course text not null,
  label text not null,
  claimed_by uuid references app.profiles(id) on delete set null,
  claimed_at timestamptz,
  recipe_id uuid references app.recipes(id) on delete set null,
  constraint ck_gathering_dish_slots_course check (course in ('main','side','dessert','drinks','other')),
  constraint ck_gathering_dish_slots_label check (char_length(btrim(label)) between 1 and 60),
  constraint ck_gathering_dish_slots_position check (position between 0 and 29),
  constraint ck_gathering_dish_slots_claim check ((claimed_by is null) = (claimed_at is null))
);
create unique index one_slot_per_guest on app.gathering_dish_slots (gathering_id, claimed_by)
  where claimed_by is not null;
create index gathering_slots_by_gathering on app.gathering_dish_slots (gathering_id, position);

alter table app.conversations drop constraint ck_conversations_kind;
alter table app.conversations add constraint ck_conversations_kind
  check (kind in ('direct','group','gathering'));

alter table app.notifications drop constraint ck_notifications_kind;
alter table app.notifications add constraint ck_notifications_kind check
  (kind in ('reaction','comment','reply','follow','follow_request','tag','system','message','circle','gathering'));
alter table app.social_notification_prefs drop constraint ck_social_notification_prefs_kind;
alter table app.social_notification_prefs add constraint ck_social_notification_prefs_kind check
  (kind in ('reaction','comment','reply','follow','follow_request','tag','system','message','message_preview',
            'circle','gathering'));
"""

FUNCTIONS = """
create or replace function app.is_circle_member(cid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (select 1 from app.circle_members m join app.circles c on c.id = m.circle_id
     where m.circle_id = cid and m.user_id = app.current_user_id() and m.state = 'active'
       and c.deleted_at is null) $$;

create or replace function app.is_circle_invitee(cid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (select 1 from app.circle_members m join app.circles c on c.id = m.circle_id
     where m.circle_id = cid and m.user_id = app.current_user_id() and m.state = 'invited'
       and c.deleted_at is null) $$;

-- The caller's role in an active circle they belong to, or null.
create or replace function app.circle_role(cid uuid) returns text
  language sql stable security definer set search_path = app, pg_temp as
$$ select m.role from app.circle_members m join app.circles c on c.id = m.circle_id
   where m.circle_id = cid and m.user_id = app.current_user_id() and m.state = 'active'
     and c.deleted_at is null $$;

create or replace function app.circle_owner(cid uuid) returns uuid
  language sql stable security definer set search_path = app, pg_temp as
$$ select owner_id from app.circles where id = cid $$;

-- Members may edit their own membership only to accept an invitation; only the owner changes
-- roles, and ownership never moves in this release.
create or replace function app.guard_circle_member_update() returns trigger
  language plpgsql security definer set search_path = app, pg_temp as
$$
begin
  if app.current_user_id() is null or app.is_staff('trust_safety') then return new; end if;
  if new.circle_id <> old.circle_id or new.user_id <> old.user_id
     or new.invited_by is distinct from old.invited_by then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  if new.role is distinct from old.role and (
       app.circle_role(old.circle_id) is distinct from 'owner'
       or old.role = 'owner' or new.role = 'owner') then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  if new.state is distinct from old.state and not (
       old.state = 'invited' and new.state = 'active' and new.user_id = app.current_user_id()) then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  return new;
end $$;

create trigger circle_member_update_guard before update on app.circle_members
  for each row execute function app.guard_circle_member_update();

create or replace function app.guard_circle_update() returns trigger
  language plpgsql security definer set search_path = app, pg_temp as
$$
begin
  if app.current_user_id() is null or app.is_staff('trust_safety') then return new; end if;
  if new.owner_id <> old.owner_id or new.member_cap <> old.member_cap
     or (new.deleted_at is distinct from old.deleted_at and old.owner_id <> app.current_user_id())
     or (old.deleted_at is not null) then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  return new;
end $$;

create trigger circle_update_guard before update on app.circles
  for each row execute function app.guard_circle_update();

create or replace function app.gathering_host(gid uuid) returns uuid
  language sql stable security definer set search_path = app, pg_temp as
$$ select host_id from app.gatherings where id = gid $$;

create or replace function app.is_gathering_host(gid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (select 1 from app.gatherings where id = gid and host_id = app.current_user_id()) $$;

-- The caller's guest status for a gathering ('none', 'pending', ...) or null without a guest row.
create or replace function app.gathering_guest_status(gid uuid) returns text
  language sql stable security definer set search_path = app, pg_temp as
$$ select status from app.gathering_guests where gathering_id = gid and user_id = app.current_user_id() $$;

create or replace function app.can_view_gathering(gid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (select 1 from app.gatherings g where g.id = gid and (
     g.host_id = app.current_user_id()
     or (not app.is_blocked_between(g.host_id, app.current_user_id()) and (
          exists (select 1 from app.gathering_guests x where x.gathering_id = g.id
                    and x.user_id = app.current_user_id())
          or (g.circle_id is not null and app.is_circle_member(g.circle_id)))))) $$;

create or replace function app.can_see_gathering_address(gid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select app.is_gathering_host(gid) or exists (
     select 1 from app.gathering_guests x join app.gatherings g on g.id = x.gathering_id
     where x.gathering_id = gid and x.user_id = app.current_user_id() and x.status = 'accepted'
       and g.status = 'scheduled' and not app.is_blocked_between(g.host_id, app.current_user_id())) $$;

-- Sending: an active member of a conversation that hasn't ended; in a DM, nobody is blocked.
create or replace function app.can_send(cid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select app.is_conversation_member(cid) and exists (
     select 1 from app.conversations c where c.id = cid and c.ended_at is null
       and (c.kind in ('group','gathering') or not exists (
         select 1 from app.conversation_members m where m.conversation_id = c.id
           and m.user_id <> app.current_user_id()
           and (m.left_at is not null or app.is_blocked_between(m.user_id, app.current_user_id()))))) $$;

-- Single-use invite links (T57). Neutral failure: every refusal is the same 'invite_invalid'.
create or replace function app.redeem_social_invite(token_digest text)
  returns table (target_kind text, target_id uuid)
  language plpgsql security definer set search_path = app, pg_temp as
$$
declare
  inv app.social_invites;
  me uuid := app.current_user_id();
  c app.circles;
  g app.gatherings;
  members integer;
begin
  if me is null then raise exception 'invite_invalid' using errcode = 'P0001'; end if;
  select * into inv from app.social_invites where token_hash = token_digest for update;
  if inv.id is null or inv.revoked_at is not null or inv.redeemed_at is not null
     or inv.expires_at <= now() or app.is_blocked_between(inv.created_by, me) then
    raise exception 'invite_invalid' using errcode = 'P0001';
  end if;
  if inv.target_kind = 'circle' then
    select * into c from app.circles where id = inv.target_id for update;
    if c.id is null or c.deleted_at is not null then
      raise exception 'invite_invalid' using errcode = 'P0001';
    end if;
    if not exists (select 1 from app.circle_members where circle_id = c.id and user_id = me and state = 'active') then
      select count(*) into members from app.circle_members where circle_id = c.id and state = 'active';
      if members >= c.member_cap then raise exception 'circle_full' using errcode = 'P0001'; end if;
      insert into app.circle_members (circle_id, user_id, role, state, invited_by, joined_at)
        values (c.id, me, 'member', 'active', inv.created_by, now())
        on conflict (circle_id, user_id) do update set state = 'active', joined_at = now();
    end if;
  else
    select * into g from app.gatherings where id = inv.target_id for update;
    if g.id is null or g.status <> 'scheduled' or g.host_id = me then
      raise exception 'invite_invalid' using errcode = 'P0001';
    end if;
    insert into app.gathering_guests (gathering_id, user_id, source, invited_by)
      values (g.id, me, 'link', inv.created_by) on conflict do nothing;
  end if;
  update app.social_invites set redeemed_by = me, redeemed_at = now() where id = inv.id;
  return query select inv.target_kind, inv.target_id;
end $$;

-- Promote the earliest waitlisted guests into free places. Caller holds the gathering lock.
create or replace function app.promote_gathering_waitlist(gid uuid) returns setof uuid
  language plpgsql security definer set search_path = app, pg_temp as
$$
declare
  lim integer;
  free integer;
  promoted uuid;
begin
  select coalesce(guest_limit, 50) into lim from app.gatherings where id = gid;
  select lim - count(*) into free from app.gathering_guests where gathering_id = gid and status = 'accepted';
  if free <= 0 then return; end if;
  for promoted in
    update app.gathering_guests x set status = 'accepted', status_at = now()
    where (x.gathering_id, x.user_id) in (
      select w.gathering_id, w.user_id from app.gathering_guests w
      where w.gathering_id = gid and w.status = 'waitlisted'
      order by w.status_at, w.user_id limit free)
    returning x.user_id
  loop
    insert into app.outbox_events (topic, payload, user_id)
      values ('social.gathering_promoted',
              jsonb_build_object('gathering_id', gid, 'target_id', promoted), promoted);
    return next promoted;
  end loop;
end $$;

-- Host invites one person directly: they must follow the host (Friends) and not be blocked.
create or replace function app.gathering_invite(gid uuid, guest uuid) returns boolean
  language plpgsql security definer set search_path = app, pg_temp as
$$
declare
  g app.gatherings;
begin
  select * into g from app.gatherings where id = gid for update;
  if g.id is null or g.host_id <> app.current_user_id() then
    raise exception 'not_found' using errcode = 'P0001';
  end if;
  if g.status <> 'scheduled' then raise exception 'gathering_cancelled' using errcode = 'P0001'; end if;
  if guest = g.host_id or not exists (select 1 from app.follows f where f.follower_id = guest and f.followee_id = g.host_id)
     or app.is_blocked_between(guest, g.host_id) then
    raise exception 'not_a_friend' using errcode = 'P0001';
  end if;
  insert into app.gathering_guests (gathering_id, user_id, source, invited_by)
    values (gid, guest, 'direct', g.host_id) on conflict do nothing;
  return found;
end $$;

-- Reply to a gathering (clarification 1, R6). Returns the caller's new status.
create or replace function app.gathering_rsvp(gid uuid, reply text) returns text
  language plpgsql security definer set search_path = app, pg_temp as
$$
declare
  me uuid := app.current_user_id();
  g app.gatherings;
  x app.gathering_guests;
  accepted integer;
  next_status text;
begin
  if reply not in ('going','maybe','declined') then raise exception 'invalid_reply' using errcode = 'P0001'; end if;
  select * into g from app.gatherings where id = gid for update;
  if g.id is null or not app.can_view_gathering(gid) or g.host_id = me then
    raise exception 'not_found' using errcode = 'P0001';
  end if;
  if g.status <> 'scheduled' then raise exception 'gathering_cancelled' using errcode = 'P0001'; end if;
  select * into x from app.gathering_guests where gathering_id = gid and user_id = me for update;
  if x.user_id is null then
    -- Only circle members reach here without a guest row (can_view_gathering).
    insert into app.gathering_guests (gathering_id, user_id, source, invited_by)
      values (gid, me, 'circle', g.host_id) returning * into x;
  end if;
  if reply <> 'going' then
    next_status := 'none';
  elsif x.status in ('accepted','pending','waitlisted') then
    next_status := x.status;
  elsif x.source = 'link' then
    next_status := 'pending';
  else
    select count(*) into accepted from app.gathering_guests where gathering_id = gid and status = 'accepted';
    next_status := case when accepted < coalesce(g.guest_limit, 50) then 'accepted' else 'waitlisted' end;
  end if;
  update app.gathering_guests set rsvp = reply, status = next_status,
         status_at = case when status = next_status then status_at else now() end
    where gathering_id = gid and user_id = me;
  if x.status = 'accepted' and next_status <> 'accepted' then
    perform app.promote_gathering_waitlist(gid);
    update app.gathering_dish_slots set claimed_by = null, claimed_at = null, recipe_id = null
      where gathering_id = gid and claimed_by = me;
  end if;
  perform app.gathering_chat_sync(gid);
  return next_status;
end $$;

-- Host approves a pending (link) guest: accepted when there is room, otherwise waitlisted.
create or replace function app.gathering_approve(gid uuid, guest uuid) returns text
  language plpgsql security definer set search_path = app, pg_temp as
$$
declare
  g app.gatherings;
  accepted integer;
  next_status text;
begin
  select * into g from app.gatherings where id = gid for update;
  if g.id is null or g.host_id <> app.current_user_id() then
    raise exception 'not_found' using errcode = 'P0001';
  end if;
  if app.is_blocked_between(g.host_id, guest) then raise exception 'not_found' using errcode = 'P0001'; end if;
  perform 1 from app.gathering_guests where gathering_id = gid and user_id = guest and status = 'pending' for update;
  if not found then raise exception 'not_pending' using errcode = 'P0001'; end if;
  select count(*) into accepted from app.gathering_guests where gathering_id = gid and status = 'accepted';
  next_status := case when accepted < coalesce(g.guest_limit, 50) then 'accepted' else 'waitlisted' end;
  update app.gathering_guests set status = next_status, status_at = now()
    where gathering_id = gid and user_id = guest;
  perform app.gathering_chat_sync(gid);
  return next_status;
end $$;

-- The host removes a guest, or a guest leaves. Frees their place and their dish slot.
create or replace function app.gathering_remove_guest(gid uuid, guest uuid) returns setof uuid
  language plpgsql security definer set search_path = app, pg_temp as
$$
declare
  g app.gatherings;
begin
  select * into g from app.gatherings where id = gid for update;
  if g.id is null or (g.host_id <> app.current_user_id() and guest <> app.current_user_id()) then
    raise exception 'not_found' using errcode = 'P0001';
  end if;
  update app.gathering_dish_slots set claimed_by = null, claimed_at = null, recipe_id = null
    where gathering_id = gid and claimed_by = guest;
  delete from app.gathering_guests where gathering_id = gid and user_id = guest;
  if not found then raise exception 'not_found' using errcode = 'P0001'; end if;
  return query select p from app.promote_gathering_waitlist(gid) as p;
  perform app.gathering_chat_sync(gid);
end $$;

-- Claim one open dish slot (accepted guests and the host). Exactly one claimant wins.
create or replace function app.gathering_claim_slot(sid uuid, rid uuid) returns boolean
  language plpgsql security definer set search_path = app, pg_temp as
$$
declare
  s app.gathering_dish_slots;
  me uuid := app.current_user_id();
begin
  select * into s from app.gathering_dish_slots where id = sid;
  if s.id is null or not app.can_see_gathering_address(s.gathering_id) then
    raise exception 'not_found' using errcode = 'P0001';
  end if;
  if exists (select 1 from app.gathering_dish_slots where gathering_id = s.gathering_id and claimed_by = me and id <> sid) then
    raise exception 'already_claimed' using errcode = 'P0001';
  end if;
  update app.gathering_dish_slots set claimed_by = me, claimed_at = now(), recipe_id = rid
    where id = sid and (claimed_by is null or claimed_by = me);
  if not found then raise exception 'slot_taken' using errcode = 'P0001'; end if;
  return true;
end $$;

create or replace function app.gathering_unclaim_slot(sid uuid) returns boolean
  language plpgsql security definer set search_path = app, pg_temp as
$$
begin
  update app.gathering_dish_slots s set claimed_by = null, claimed_at = null, recipe_id = null
    where s.id = sid and (s.claimed_by = app.current_user_id() or app.is_gathering_host(s.gathering_id));
  if not found then raise exception 'not_found' using errcode = 'P0001'; end if;
  return true;
end $$;

-- Gathering chat: the host plus accepted guests. Created on first acceptance; members who are
-- no longer accepted are marked as having left. Internal: every guest change calls it.
create or replace function app.gathering_chat_sync(gid uuid) returns uuid
  language plpgsql security definer set search_path = app, pg_temp as
$$
declare
  g app.gatherings;
  cid uuid;
begin
  select * into g from app.gatherings where id = gid;
  if g.id is null then return null; end if;
  cid := g.conversation_id;
  if cid is null then
    if not exists (select 1 from app.gathering_guests where gathering_id = gid and status = 'accepted') then
      return null;
    end if;
    insert into app.conversations (kind, title, created_by)
      values ('gathering', left(g.title, 60), g.host_id) returning id into cid;
    update app.gatherings set conversation_id = cid where id = gid;
    insert into app.conversation_members (conversation_id, user_id, role) values (cid, g.host_id, 'owner');
  end if;
  insert into app.conversation_members (conversation_id, user_id, role)
    select cid, x.user_id, 'member' from app.gathering_guests x
    where x.gathering_id = gid and x.status = 'accepted' and g.status = 'scheduled'
  on conflict (conversation_id, user_id) do update set left_at = null;
  update app.conversation_members m set left_at = now()
    where m.conversation_id = cid and m.left_at is null and m.user_id <> g.host_id
      and (g.status <> 'scheduled' or not exists (select 1 from app.gathering_guests x
             where x.gathering_id = gid and x.user_id = m.user_id and x.status = 'accepted'));
  if g.status <> 'scheduled' then
    update app.conversations set ended_at = coalesce(ended_at, now()) where id = cid;
  end if;
  return cid;
end $$;

create or replace function app.sync_gathering_conversation(gid uuid) returns uuid
  language plpgsql security definer set search_path = app, pg_temp as
$$
begin
  if not (app.is_gathering_host(gid) or app.gathering_guest_status(gid) is not null) then
    raise exception 'not_found' using errcode = 'P0001';
  end if;
  return app.gathering_chat_sync(gid);
end $$;

-- Place counts for anyone who can see the gathering; pending only matters to the host.
create or replace function app.gathering_counts(gid uuid)
  returns table (accepted integer, waitlisted integer, pending integer)
  language sql stable security definer set search_path = app, pg_temp as
$$ select count(*) filter (where x.status = 'accepted')::integer,
          count(*) filter (where x.status = 'waitlisted')::integer,
          count(*) filter (where x.status = 'pending')::integer
   from app.gathering_guests x where x.gathering_id = gid and app.can_view_gathering(gid) $$;

-- Host only: fill free places from the waitlist (after raising the guest limit).
create or replace function app.gathering_refresh_waitlist(gid uuid) returns setof uuid
  language plpgsql security definer set search_path = app, pg_temp as
$$
begin
  perform 1 from app.gatherings where id = gid and host_id = app.current_user_id() and status = 'scheduled' for update;
  if not found then raise exception 'not_found' using errcode = 'P0001'; end if;
  return query select p from app.promote_gathering_waitlist(gid) as p;
  perform app.gathering_chat_sync(gid);
end $$;

-- Host cancels: the address and every dietary note go at once, the chat ends (CHK017).
create or replace function app.gathering_cancel(gid uuid) returns setof uuid
  language plpgsql security definer set search_path = app, pg_temp as
$$
declare
  g app.gatherings;
begin
  select * into g from app.gatherings where id = gid for update;
  if g.id is null or g.host_id <> app.current_user_id() then
    raise exception 'not_found' using errcode = 'P0001';
  end if;
  if g.status = 'cancelled' then raise exception 'gathering_cancelled' using errcode = 'P0001'; end if;
  update app.gatherings set status = 'cancelled', updated_at = now(), address_purged_at = now() where id = gid;
  delete from app.gathering_addresses where gathering_id = gid;
  delete from app.gathering_dietary_notes where gathering_id = gid;
  if g.conversation_id is not null then
    update app.conversations set ended_at = coalesce(ended_at, now()) where id = g.conversation_id;
  end if;
  return query select x.user_id from app.gathering_guests x
    where x.gathering_id = gid and x.status in ('accepted','waitlisted','pending');
end $$;

-- Gathering ids the caller can see that start after `since` (hosting, invited or via a circle).
create or replace function app.my_gathering_ids(since timestamptz) returns setof uuid
  language sql stable security definer set search_path = app, pg_temp as
$$ select g.id from app.gatherings g
   where g.starts_at >= since and app.can_view_gathering(g.id)
     and (g.host_id = app.current_user_id()
          or exists (select 1 from app.gathering_guests x where x.gathering_id = g.id and x.user_id = app.current_user_id())
          or (g.circle_id is not null and app.is_circle_member(g.circle_id)))
   order by g.starts_at, g.id limit 100 $$;

-- Freeze post identity fields after creation (privacy review of spec 019, note 1).
create or replace function app.guard_activity_update() returns trigger
  language plpgsql security definer set search_path = app, pg_temp as
$$
begin
  if app.current_user_id() is null or app.is_staff('trust_safety') then return new; end if;
  if new.author_id is distinct from old.author_id or new.household_id is distinct from old.household_id
     or new.cook_event_id is distinct from old.cook_event_id
     or new.recipe_version_id is distinct from old.recipe_version_id
     or new.kind is distinct from old.kind or new.circle_id is distinct from old.circle_id
     or new.is_food_update is distinct from old.is_food_update
     or new.expires_at is distinct from old.expires_at
     or (new.visibility is distinct from old.visibility and (old.visibility = 'circle' or new.visibility = 'circle'))
     or (new.status is distinct from old.status and new.status <> 'deleted') then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  return new;
end $$;
"""

FUNCTION_SIGNATURES = [
    "is_circle_member(uuid)",
    "is_circle_invitee(uuid)",
    "circle_role(uuid)",
    "circle_owner(uuid)",
    "gathering_host(uuid)",
    "is_gathering_host(uuid)",
    "gathering_guest_status(uuid)",
    "can_view_gathering(uuid)",
    "can_see_gathering_address(uuid)",
    "redeem_social_invite(text)",
    "gathering_invite(uuid, uuid)",
    "gathering_rsvp(uuid, text)",
    "gathering_approve(uuid, uuid)",
    "gathering_remove_guest(uuid, uuid)",
    "gathering_claim_slot(uuid, uuid)",
    "gathering_unclaim_slot(uuid)",
    "sync_gathering_conversation(uuid)",
    "my_gathering_ids(timestamptz)",
    "gathering_counts(uuid)",
    "gathering_cancel(uuid)",
    "gathering_refresh_waitlist(uuid)",
]
# Internal: called only from the definer functions above.
INTERNAL_FUNCTIONS = ["promote_gathering_waitlist(uuid)", "gathering_chat_sync(uuid)"]

POST_VISIBLE = "exists (select 1 from app.public_activities a where a.id = activity_id)"
POST_MINE = f"exists (select 1 from app.public_activities a where a.id = activity_id and a.author_id = {ME})"

POLICIES: list[tuple[str, list[str]]] = [
    (
        "public_activities",
        [
            "drop policy if exists activities_read on app.public_activities",
            "create policy activities_read on app.public_activities for select using ("
            f" author_id = {ME} or {TS} or (status = 'active'"
            "  and not app.is_content_held('post', id)"
            f"  and not app.is_blocked_between(author_id, {ME})"
            "  and (expires_at is null or expires_at > now())"
            "  and case when visibility = 'circle' then app.is_circle_member(circle_id)"
            "      else (app.follows_user(author_id) or app.is_tagged_in(id)"
            "            or (visibility = 'public' and not app.is_private_account(author_id))) end))",
            "drop policy if exists activities_insert on app.public_activities",
            "create policy activities_insert on app.public_activities for insert with check ("
            f" author_id = {ME}"
            "  and ((cook_event_id is not null and app.cook_event_access(cook_event_id) = 'member')"
            "       or (cook_event_id is null and household_id is null and kind <> 'cook'))"
            "  and (visibility <> 'circle' or app.is_circle_member(circle_id)))",
        ],
    ),
    (
        "activity_dishes",
        [
            f"create policy dishes_read on app.activity_dishes for select using ({POST_VISIBLE})",
            f"create policy dishes_write on app.activity_dishes for all using ({POST_MINE}) with check ({POST_MINE})",
        ],
    ),
    (
        "circles",
        [
            "create policy circles_read on app.circles for select using ("
            f" {TS} or owner_id = {ME} or (deleted_at is null"
            "  and (app.is_circle_member(id) or app.is_circle_invitee(id))))",
            f"create policy circles_insert on app.circles for insert with check (owner_id = {ME} and deleted_at is null)",
            "create policy circles_update on app.circles for update"
            " using (app.circle_role(id) in ('owner','admin')) with check (true)",
        ],
    ),
    (
        "circle_members",
        [
            "create policy circle_members_read on app.circle_members for select using ("
            f" user_id = {ME} or {TS} or app.is_circle_member(circle_id))",
            "create policy circle_members_insert on app.circle_members for insert with check ("
            f" (user_id = {ME} and role = 'owner' and state = 'active' and app.circle_owner(circle_id) = {ME})"
            "  or (app.circle_role(circle_id) in ('owner','admin') and role = 'member' and state = 'invited'"
            f"      and invited_by = {ME}))",
            "create policy circle_members_update on app.circle_members for update"
            f" using (user_id = {ME} or app.circle_role(circle_id) = 'owner')"
            f" with check (user_id = {ME} or app.circle_role(circle_id) = 'owner')",
            "create policy circle_members_delete on app.circle_members for delete using ("
            f" (user_id = {ME} and role <> 'owner')"
            "  or (role = 'member' and app.circle_role(circle_id) in ('owner','admin'))"
            "  or (role = 'admin' and app.circle_role(circle_id) = 'owner'))",
        ],
    ),
    (
        "social_invites",
        [
            f"create policy social_invites_read on app.social_invites for select using (created_by = {ME} or {TS})",
            "create policy social_invites_insert on app.social_invites for insert with check ("
            f" created_by = {ME} and redeemed_at is null and revoked_at is null"
            "  and ((target_kind = 'circle' and app.circle_role(target_id) in ('owner','admin'))"
            "       or (target_kind = 'gathering' and app.is_gathering_host(target_id))))",
            "create policy social_invites_update on app.social_invites for update"
            f" using (created_by = {ME}) with check (created_by = {ME} and redeemed_at is null)",
        ],
    ),
    (
        "gatherings",
        [
            f"create policy gatherings_read on app.gatherings for select using ({TS} or app.can_view_gathering(id))",
            "create policy gatherings_insert on app.gatherings for insert with check ("
            f" host_id = {ME} and status = 'scheduled' and conversation_id is null"
            "  and (circle_id is null or app.is_circle_member(circle_id)))",
            "create policy gatherings_update on app.gatherings for update"
            f" using (host_id = {ME}) with check (host_id = {ME}"
            "  and (circle_id is null or app.is_circle_member(circle_id)))",
        ],
    ),
    (
        "gathering_guests",
        [
            # Writes go through the definer functions only (no insert/update/delete policies).
            "create policy gathering_guests_read on app.gathering_guests for select using ("
            f" user_id = {ME} or {TS} or app.is_gathering_host(gathering_id)"
            "  or (status = 'accepted' and app.gathering_guest_status(gathering_id) = 'accepted'))",
        ],
    ),
    (
        "gathering_addresses",
        [
            "create policy gathering_addresses_read on app.gathering_addresses for select using ("
            "  app.can_see_gathering_address(gathering_id))",
            "create policy gathering_addresses_write on app.gathering_addresses for all"
            " using (app.is_gathering_host(gathering_id)) with check (app.is_gathering_host(gathering_id))",
        ],
    ),
    (
        "gathering_dietary_notes",
        [
            "create policy dietary_notes_read on app.gathering_dietary_notes for select using ("
            f" user_id = {ME} or app.is_gathering_host(gathering_id))",
            "create policy dietary_notes_write on app.gathering_dietary_notes for all"
            f" using (user_id = {ME}) with check (user_id = {ME} and app.gathering_guest_status(gathering_id) is not null)",
        ],
    ),
    (
        "gathering_dish_slots",
        [
            "create policy dish_slots_read on app.gathering_dish_slots for select using ("
            "  app.can_view_gathering(gathering_id))",
            # Hosts add, edit and remove slots; claims go through the definer functions.
            "create policy dish_slots_host on app.gathering_dish_slots for all"
            " using (app.is_gathering_host(gathering_id)) with check (app.is_gathering_host(gathering_id))",
        ],
    ),
]

NEW_TABLES = [
    "activity_dishes",
    "circles",
    "circle_members",
    "social_invites",
    "gatherings",
    "gathering_guests",
    "gathering_addresses",
    "gathering_dietary_notes",
    "gathering_dish_slots",
]


def _statements(sql: str) -> list[str]:
    """Split on top-level semicolons, keeping $$-quoted bodies intact."""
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


def upgrade() -> None:
    for stmt in _statements(TABLES) + _statements(FUNCTIONS):
        op.execute(stmt)
    for sig in FUNCTION_SIGNATURES:
        op.execute(f"revoke all on function app.{sig} from public")
        op.execute(f"grant execute on function app.{sig} to cookcircle_app, cookcircle_worker_grp")
    for sig in INTERNAL_FUNCTIONS:
        op.execute(f"revoke all on function app.{sig} from public")
    for table in NEW_TABLES:
        op.execute(f"alter table app.{table} enable row level security")
    for _table, policies in POLICIES:
        for policy in policies:
            op.execute(policy)


def downgrade() -> None:
    op.execute("drop policy if exists activities_read on app.public_activities")
    op.execute(
        "create policy activities_read on app.public_activities for select using ("
        f" author_id = {ME} or {TS} or (status = 'active'"
        "  and not app.is_content_held('post', id)"
        f"  and not app.is_blocked_between(author_id, {ME})"
        "  and (app.follows_user(author_id) or app.is_tagged_in(id)"
        "       or (visibility = 'public' and not app.is_private_account(author_id)))))"
    )
    op.execute("drop policy if exists activities_insert on app.public_activities")
    op.execute(
        "create policy activities_insert on app.public_activities for insert with check ("
        f" author_id = {ME} and (cook_event_id is null"
        "  or app.cook_event_access(cook_event_id) = 'member'))"
    )
    op.execute(
        """create or replace function app.guard_activity_update() returns trigger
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
end $$"""
    )
    op.execute(
        """create or replace function app.can_send(cid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select app.is_conversation_member(cid) and exists (
     select 1 from app.conversations c where c.id = cid and c.ended_at is null
       and (c.kind = 'group' or not exists (
         select 1 from app.conversation_members m where m.conversation_id = c.id
           and m.user_id <> app.current_user_id()
           and (m.left_at is not null or app.is_blocked_between(m.user_id, app.current_user_id()))))) $$"""
    )
    for sig in [*FUNCTION_SIGNATURES, *INTERNAL_FUNCTIONS]:
        if sig not in ("can_send(uuid)",):
            op.execute(f"drop function if exists app.{sig} cascade")
    op.execute("drop trigger if exists circle_member_update_guard on app.circle_members")
    op.execute("drop trigger if exists circle_update_guard on app.circles")
    op.execute("drop function if exists app.guard_circle_member_update()")
    op.execute("drop function if exists app.guard_circle_update()")
    op.execute("delete from app.conversations where kind = 'gathering'")
    op.execute("alter table app.conversations drop constraint ck_conversations_kind")
    op.execute(
        "alter table app.conversations add constraint ck_conversations_kind check (kind in ('direct','group'))"
    )
    op.execute("delete from app.notifications where kind in ('circle','gathering')")
    op.execute("delete from app.social_notification_prefs where kind in ('circle','gathering')")
    op.execute("alter table app.notifications drop constraint ck_notifications_kind")
    op.execute(
        "alter table app.notifications add constraint ck_notifications_kind check"
        " (kind in ('reaction','comment','reply','follow','follow_request','tag','system','message'))"
    )
    op.execute("alter table app.social_notification_prefs drop constraint ck_social_notification_prefs_kind")
    op.execute(
        "alter table app.social_notification_prefs add constraint ck_social_notification_prefs_kind check"
        " (kind in ('reaction','comment','reply','follow','follow_request','tag','system','message','message_preview'))"
    )
    for table in reversed(NEW_TABLES):
        if table != "circles":
            op.execute(f"drop table if exists app.{table}")
    # Posts shared to a circle or as new kinds cannot survive without their columns.
    op.execute("delete from app.public_activities where kind in ('photo','cooking_tonight','cooking_week')")
    op.execute("delete from app.public_activities where visibility = 'circle'")
    for name in ("share_projection", "expiry", "circle", "kind_food_update", "kind", "visibility"):
        op.execute(f"alter table app.public_activities drop constraint if exists ck_public_activities_{name}")
    op.execute(
        "alter table app.public_activities add constraint ck_public_activities_visibility"
        " check (visibility in ('followers','public'))"
    )
    op.execute("drop index if exists app.activities_by_circle_time")
    for col in ("expires_at", "circle_id", "kind"):
        op.execute(f"alter table app.public_activities drop column {col}")
    op.execute("drop table if exists app.circles")
