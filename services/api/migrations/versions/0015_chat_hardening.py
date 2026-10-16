"""Chat privacy-review hardening (D-210..D-219). Additive: new column, replaced functions and policies.

- `messages.hidden_at`: an urgent report hides a message from members without wiping it.
  Content is cleared only after a human decision (D-214).
- Member reads drop hidden messages and messages from anyone blocked either way (D-213).
- Writes are narrowed by invoker guard triggers that apply to the API role only. SECURITY
  DEFINER paths and the worker change protected columns:
  - conversations: members may change `title` (groups) and `last_message_at` only;
  - conversation_members: members may change `muted`, `last_read_message_id`, and set `left_at` once;
  - messages: body edits need `can_send` and the 15-minute window; delete may only tombstone.
- Attachments must be `purpose = 'chat'`, privately `clean`, with a real CSAM check and a
  classifier pass recorded by the media pipeline (D-210).
- Inserting members: groups need mutual follows and at most 10 people; DMs exactly two.

Revision ID: 0015
Revises: 0014
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SQL = """
alter table app.messages add column hidden_at timestamptz;

-- True when the statement runs as the API login (not a SECURITY DEFINER path, not the worker).
-- Checked through pg_auth_members so a superuser owner is not mistaken for the API role.
create or replace function app.is_api_role() returns boolean
  language sql stable as
$$ select exists (select 1 from pg_auth_members m
                  join pg_roles g on g.oid = m.roleid join pg_roles u on u.oid = m.member
                  where g.rolname = 'cookcircle_app' and u.rolname = current_user) $$;

create or replace function app.is_mutual_follow(other uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (select 1 from app.profiles p where p.id = other and p.status = 'active')
      and exists (select 1 from app.profiles p where p.id = app.current_user_id() and p.status = 'active')
      and exists (select 1 from app.follows f where f.follower_id = app.current_user_id() and f.followee_id = other)
      and exists (select 1 from app.follows f where f.follower_id = other and f.followee_id = app.current_user_id())
      and not app.is_blocked_between(other, app.current_user_id()) $$;

create or replace function app.any_blocked_pair(ids uuid[]) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (select 1 from app.blocks b where b.blocker_id = any(ids) and b.blocked_id = any(ids)) $$;

-- Who may be added to a conversation (D-219): DMs hold two people; groups need mutual follows,
-- at most 10 active members, and the adder must still be an active member.
create or replace function app.chat_insert_allowed(cid uuid, uid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select coalesce((
     select case when c.kind = 'direct' then app.can_chat_with(uid)
                   and (select count(*) from app.conversation_members m where m.conversation_id = c.id) < 2
                 else app.is_mutual_follow(uid)
                   and (select count(*) from app.conversation_members m
                        where m.conversation_id = c.id and m.left_at is null) < 10 end
     from app.conversations c where c.id = cid), false) $$;

create or replace function app.chat_attachment(mid uuid)
  returns table (asset_id uuid, owner_user_id uuid, variants jsonb)
  language sql stable security definer set search_path = app, pg_temp as
$$ select a.id, a.owner_user_id, a.variants
   from app.messages msg join app.media_assets a on a.id = msg.media_asset_id
   where msg.id = mid and msg.deleted_at is null and msg.hidden_at is null
     and app.is_conversation_member(msg.conversation_id)
     and not app.is_blocked_between(msg.sender_id, app.current_user_id())
     and a.purpose = 'chat' and a.visibility = 'private' and a.scan_state = 'clean'
     and a.variants -> 'scan' ->> 'csam_checked' = 'true' and a.variants -> 'scan' ->> 'classifier' = 'pass' $$;

-- Staff act on a reported message id without reading the conversation (D-214, D-218).
create or replace function app.moderate_chat_message(mid uuid, action text)
  returns table (conversation_id uuid, media_asset_id uuid)
  language plpgsql security definer set search_path = app, pg_temp as
$$
begin
  if not app.is_staff('trust_safety') then raise exception 'not allowed' using errcode = '42501'; end if;
  if action = 'hide' then
    return query update app.messages m set hidden_at = coalesce(m.hidden_at, now()) where m.id = mid
      returning m.conversation_id, m.media_asset_id;
  elsif action = 'restore' then
    return query update app.messages m set hidden_at = null where m.id = mid and m.deleted_at is null
      returning m.conversation_id, m.media_asset_id;
  elsif action = 'remove' then
    return query with old as (select m.media_asset_id as asset from app.messages m where m.id = mid)
      update app.messages m set body = null, media_asset_id = null, deleted_at = coalesce(m.deleted_at, now())
      from old where m.id = mid returning m.conversation_id, old.asset;
  else
    raise exception 'unknown action' using errcode = '22023';
  end if;
end $$;

create or replace function app.moderate_message(mid uuid) returns boolean
  language plpgsql security definer set search_path = app, pg_temp as
$$ begin perform app.moderate_chat_message(mid, 'remove'); return found; end $$;

-- DM state changes go through these, never a direct UPDATE by members (D-217).
create or replace function app.end_direct_conversation(other uuid) returns void
  language sql security definer set search_path = app, pg_temp as
$$ update app.conversations set ended_at = now()
   where kind = 'direct' and ended_at is null
     and direct_key = array_to_string(array(select x from unnest(array[app.current_user_id()::text, other::text]) x
                                            order by x), ':') $$;

create or replace function app.reopen_direct_conversation(cid uuid) returns boolean
  language plpgsql security definer set search_path = app, pg_temp as
$$
declare other uuid;
begin
  select m.user_id into other from app.conversation_members m
   where m.conversation_id = cid and m.user_id <> app.current_user_id();
  if not app.is_conversation_member(cid) or other is null or not app.can_chat_with(other) then
    return false;
  end if;
  update app.conversations set ended_at = null where id = cid and kind = 'direct';
  return true;
end $$;

-- Gap 25 counts: an MFA admin, or the worker login (D-218).
create or replace function app.chat_scale_counts(out active_members_24h bigint, out messages_last_hour bigint)
  language plpgsql stable security definer set search_path = app, pg_temp as
$$
begin
  if not (app.is_staff('admin')
          or (app.current_user_id() is null and exists (
                select 1 from pg_auth_members m join pg_roles g on g.oid = m.roleid
                join pg_roles u on u.oid = m.member
                where g.rolname = 'cookcircle_worker_grp' and u.rolname = session_user))) then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  select count(distinct m.user_id) into active_members_24h
    from app.conversation_members m join app.conversations c on c.id = m.conversation_id
   where m.left_at is null and c.last_message_at > now() - interval '24 hours';
  select count(*) into messages_last_hour from app.messages where created_at > now() - interval '1 hour';
end $$;

create or replace function app.guard_conversation_update() returns trigger
  language plpgsql as
$$
begin
  if not app.is_api_role() then return new; end if;
  if new.kind is distinct from old.kind or new.direct_key is distinct from old.direct_key
     or new.created_by is distinct from old.created_by or new.created_at is distinct from old.created_at
     or new.ended_at is distinct from old.ended_at
     or (new.title is distinct from old.title and old.kind <> 'group') then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  return new;
end $$;

create trigger conversation_update_guard before update on app.conversations
  for each row execute function app.guard_conversation_update();

create or replace function app.guard_member_update() returns trigger
  language plpgsql as
$$
begin
  if not app.is_api_role() then return new; end if;
  if new.conversation_id is distinct from old.conversation_id or new.user_id is distinct from old.user_id
     or new.role is distinct from old.role or new.joined_at is distinct from old.joined_at
     or (new.left_at is distinct from old.left_at and (old.left_at is not null or new.left_at is null)) then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  return new;
end $$;

create trigger member_update_guard before update on app.conversation_members
  for each row execute function app.guard_member_update();

-- Replaces the 0014 guard: only the API role is restricted; definer paths and the worker are not.
create or replace function app.guard_message_update() returns trigger
  language plpgsql as
$$
begin
  if not app.is_api_role() then return new; end if;
  if new.conversation_id is distinct from old.conversation_id or new.sender_id is distinct from old.sender_id
     or new.created_at is distinct from old.created_at or new.hidden_at is distinct from old.hidden_at
     or (new.media_asset_id is distinct from old.media_asset_id and new.media_asset_id is not null)
     or (old.deleted_at is not null and new.deleted_at is distinct from old.deleted_at) then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  if new.deleted_at is null and new.body is distinct from old.body
     and (old.deleted_at is not null or old.hidden_at is not null
          or old.created_at < now() - interval '15 minutes') then
    raise exception 'edit window closed' using errcode = '42501';
  end if;
  return new;
end $$;
"""

FUNCTIONS = [
    "is_api_role()",
    "any_blocked_pair(uuid[])",
    "chat_insert_allowed(uuid, uuid)",
    "moderate_chat_message(uuid, text)",
    "end_direct_conversation(uuid)",
    "reopen_direct_conversation(uuid)",
]

ME = "app.current_user_id()"

POLICIES = [
    "drop policy if exists messages_read on app.messages",
    "create policy messages_read on app.messages for select using ("
    " app.is_conversation_member(conversation_id) and hidden_at is null"
    f" and not app.is_blocked_between(sender_id, {ME}))",
    "drop policy if exists messages_update on app.messages",
    "create policy messages_update on app.messages for update using (sender_id = app.current_user_id())"
    f" with check (sender_id = {ME} and (deleted_at is not null or app.can_send(conversation_id)))",
    "drop policy if exists members_insert_chat on app.conversation_members",
    "create policy members_insert_chat on app.conversation_members for insert with check ("
    f" app.conversation_creator(conversation_id) = {ME}"
    f" and (user_id = {ME} or (app.is_conversation_member(conversation_id)"
    "   and app.chat_insert_allowed(conversation_id, user_id))))",
]


def _statements(sql: str) -> list[str]:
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
    for stmt in _statements(SQL):
        op.execute(stmt)
    for sig in FUNCTIONS:
        op.execute(f"revoke all on function app.{sig} from public")
        op.execute(f"grant execute on function app.{sig} to cookcircle_app, cookcircle_worker_grp")
    for stmt in POLICIES:
        op.execute(stmt)


def downgrade() -> None:
    op.execute("drop trigger if exists conversation_update_guard on app.conversations")
    op.execute("drop trigger if exists member_update_guard on app.conversation_members")
    op.execute("drop function if exists app.guard_conversation_update()")
    op.execute("drop function if exists app.guard_member_update()")
    for sig in FUNCTIONS:
        op.execute(f"drop function if exists app.{sig} cascade")
    op.execute("drop policy if exists messages_read on app.messages")
    op.execute(
        "create policy messages_read on app.messages for select using (app.is_conversation_member(conversation_id))"
    )
    op.execute("alter table app.messages drop column if exists hidden_at")
