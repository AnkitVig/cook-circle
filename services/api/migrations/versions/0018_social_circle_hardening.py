"""Social Circle hardening after the privacy review (spec 020 T032, D-269).

B1: an invite can only be revoked by its creator; its target, token, expiry and creator are frozen.
B2: redeeming a link re-checks that its creator still runs the circle (or hosts the gathering)
    and refuses anyone the circle owner has blocked.
B3: hosts cannot directly change a gathering's chat, status, purge time, host or creation time;
    those change only inside the definer functions or the worker.
Also N3 (food updates never go to a circle), N6 (pending count only for the host).

The guards tell a direct statement from a definer function by `current_user`: inside a
security-definer function it is the function owner, not the API login (`session_user`).

Revision ID: 0018
Revises: 0017
"""

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

ME = "app.current_user_id()"

UPGRADE = [
    # ---- B1: invites ---------------------------------------------------------------------
    "drop policy if exists social_invites_update on app.social_invites",
    "create policy social_invites_update on app.social_invites for update"
    f" using (created_by = {ME}) with check (created_by = {ME} and redeemed_at is null"
    " and revoked_at is not null)",
    """
create or replace function app.guard_social_invite_update() returns trigger
  language plpgsql security invoker set search_path = app, pg_temp as
$$
begin
  if current_user <> session_user or app.current_user_id() is null then return new; end if;
  if new.target_kind is distinct from old.target_kind or new.target_id is distinct from old.target_id
     or new.token_hash is distinct from old.token_hash or new.expires_at is distinct from old.expires_at
     or new.created_by is distinct from old.created_by or new.created_at is distinct from old.created_at
     or new.redeemed_by is distinct from old.redeemed_by
     or new.redeemed_at is distinct from old.redeemed_at
     or (old.revoked_at is not null and new.revoked_at is distinct from old.revoked_at) then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  return new;
end $$
""",
    "create trigger social_invite_update_guard before update on app.social_invites"
    " for each row execute function app.guard_social_invite_update()",
    # ---- B3: gatherings ------------------------------------------------------------------
    """
create or replace function app.guard_gathering_update() returns trigger
  language plpgsql security invoker set search_path = app, pg_temp as
$$
begin
  if current_user <> session_user or app.current_user_id() is null
     or app.is_staff('trust_safety') then
    return new;
  end if;
  if new.conversation_id is distinct from old.conversation_id
     or new.status is distinct from old.status
     or new.address_purged_at is distinct from old.address_purged_at
     or new.host_id is distinct from old.host_id
     or new.created_at is distinct from old.created_at then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  return new;
end $$
""",
    "create trigger gathering_update_guard before update on app.gatherings"
    " for each row execute function app.guard_gathering_update()",
    # ---- B2: redeem re-checks authority and the owner's blocks ---------------------------
    """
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
    if c.id is null or c.deleted_at is not null or app.is_blocked_between(c.owner_id, me)
       or not exists (select 1 from app.circle_members m where m.circle_id = c.id
                        and m.user_id = inv.created_by and m.state = 'active'
                        and m.role in ('owner','admin')) then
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
    if g.id is null or g.status <> 'scheduled' or g.host_id = me or g.host_id <> inv.created_by then
      raise exception 'invite_invalid' using errcode = 'P0001';
    end if;
    insert into app.gathering_guests (gathering_id, user_id, source, invited_by)
      values (g.id, me, 'link', inv.created_by) on conflict do nothing;
  end if;
  update app.social_invites set redeemed_by = me, redeemed_at = now() where id = inv.id;
  return query select inv.target_kind, inv.target_id;
end $$
""",
    # ---- N6: pending requests are the host's business only -------------------------------
    """
create or replace function app.gathering_counts(gid uuid)
  returns table (accepted integer, waitlisted integer, pending integer)
  language sql stable security definer set search_path = app, pg_temp as
$$ select count(*) filter (where x.status = 'accepted')::integer,
          count(*) filter (where x.status = 'waitlisted')::integer,
          case when app.is_gathering_host(gid)
               then count(*) filter (where x.status = 'pending')::integer end
   from app.gathering_guests x where x.gathering_id = gid and app.can_view_gathering(gid) $$
""",
    # ---- N3: food updates stay followers-only in the database too ------------------------
    "alter table app.public_activities add constraint ck_public_activities_food_update_audience"
    " check (kind <> 'food_update' or visibility = 'followers')",
]

DOWNGRADE = [
    "alter table app.public_activities drop constraint if exists ck_public_activities_food_update_audience",
    "drop trigger if exists gathering_update_guard on app.gatherings",
    "drop function if exists app.guard_gathering_update()",
    "drop trigger if exists social_invite_update_guard on app.social_invites",
    "drop function if exists app.guard_social_invite_update()",
    "drop policy if exists social_invites_update on app.social_invites",
    "create policy social_invites_update on app.social_invites for update"
    f" using (created_by = {ME}) with check (created_by = {ME} and redeemed_at is null)",
    # redeem_social_invite and gathering_counts: 0017's downgrade drops them; re-running 0017's
    # upgrade restores the older bodies, so the hardened bodies are left in place here.
]


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(stmt)


def downgrade() -> None:
    for stmt in DOWNGRADE:
        op.execute(stmt)
