"""Friend chat (E18; D-070, D-071, gap 22). Behind `chat.enabled` (default off).

Additive only. RLS on every table: a conversation, its members and its messages are readable
only by its active members. Staff never read conversations directly; a report copies the
reported message and up to 10 surrounding ones into the moderation case (D-071).

Supabase Realtime: `chat_rt.can_receive(topic)` decides who may receive broadcasts on the
private topic `chat:<conversation_id>`. The `realtime.messages` policy that calls it is created
only when the `realtime` schema exists (Supabase), so plain Postgres still migrates.

Revision ID: 0014
Revises: 0011
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0014"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = """
create table app.conversations (
  id uuid primary key default gen_random_uuid(),
  kind text not null,
  title text,
  direct_key text,
  created_by uuid references app.profiles(id) on delete set null,
  created_at timestamptz not null default now(),
  last_message_at timestamptz,
  ended_at timestamptz,
  constraint ck_conversations_kind check (kind in ('direct','group')),
  constraint ck_conversations_title check (title is null or char_length(title) between 1 and 60),
  constraint ck_conversations_direct check ((kind = 'direct') = (direct_key is not null))
);
create unique index one_direct_conversation_per_pair on app.conversations (direct_key) where direct_key is not null;

create table app.conversation_members (
  conversation_id uuid not null references app.conversations(id) on delete cascade,
  user_id uuid not null references app.profiles(id) on delete cascade,
  role text not null default 'member',
  joined_at timestamptz not null default now(),
  left_at timestamptz,
  last_read_message_id uuid,
  muted boolean not null default false,
  constraint pk_conversation_members primary key (conversation_id, user_id),
  constraint ck_conversation_members_role check (role in ('owner','member'))
);
create index conversation_members_by_user on app.conversation_members (user_id) where left_at is null;

create table app.messages (
  id uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references app.conversations(id) on delete cascade,
  sender_id uuid references app.profiles(id) on delete set null,
  body text,
  media_asset_id uuid references app.media_assets(id) on delete set null,
  created_at timestamptz not null default now(),
  edited_at timestamptz,
  deleted_at timestamptz,
  constraint ck_messages_body check (body is null or char_length(body) between 1 and 2000),
  constraint ck_messages_content check (deleted_at is not null or body is not null or media_asset_id is not null)
);
create index messages_by_conversation_time on app.messages (conversation_id, created_at desc, id desc);
create index messages_by_sender on app.messages (sender_id);
create index messages_by_time on app.messages (created_at);

create table app.message_reports (
  id uuid primary key default gen_random_uuid(),
  message_id uuid references app.messages(id) on delete set null,
  conversation_id uuid not null,
  reporter_id uuid references app.profiles(id) on delete set null,
  reason text not null,
  details text,
  case_id uuid references app.moderation_cases(id),
  created_at timestamptz not null default now(),
  constraint ck_message_reports_details check (details is null or char_length(details) <= 1000)
);
create unique index one_report_per_message on app.message_reports (reporter_id, message_id);

alter table app.notifications drop constraint ck_notifications_kind;
alter table app.notifications add constraint ck_notifications_kind check
  (kind in ('reaction','comment','reply','follow','follow_request','tag','system','message'));
alter table app.social_notification_prefs drop constraint ck_social_notification_prefs_kind;
alter table app.social_notification_prefs add constraint ck_social_notification_prefs_kind check
  (kind in ('reaction','comment','reply','follow','follow_request','tag','system','message','message_preview'));
"""

FUNCTIONS = """
create or replace function app.is_member_of(cid uuid, uid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select uid is not null and exists (
     select 1 from app.conversation_members m
     where m.conversation_id = cid and m.user_id = uid and m.left_at is null) $$;

create or replace function app.is_conversation_member(cid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select app.is_member_of(cid, app.current_user_id()) $$;

create or replace function app.conversation_creator(cid uuid) returns uuid
  language sql stable security definer set search_path = app, pg_temp as
$$ select c.created_by from app.conversations c where c.id = cid $$;

-- DM eligibility (D-071): mutual follows or the same active household, never across a block.
create or replace function app.can_chat_with(other uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select other is not null and other <> app.current_user_id()
     and exists (select 1 from app.profiles p where p.id = other and p.status = 'active')
     and not app.is_blocked_between(other, app.current_user_id())
     and (app.shares_household(other)
          or (exists (select 1 from app.follows f where f.follower_id = app.current_user_id() and f.followee_id = other)
              and exists (select 1 from app.follows f where f.follower_id = other and f.followee_id = app.current_user_id()))) $$;

create or replace function app.is_mutual_follow(other uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select exists (select 1 from app.follows f where f.follower_id = app.current_user_id() and f.followee_id = other)
      and exists (select 1 from app.follows f where f.follower_id = other and f.followee_id = app.current_user_id())
      and not app.is_blocked_between(other, app.current_user_id()) $$;

-- Sending: an active member of a conversation that hasn't ended; in a DM, nobody is blocked.
create or replace function app.can_send(cid uuid) returns boolean
  language sql stable security definer set search_path = app, pg_temp as
$$ select app.is_conversation_member(cid) and exists (
     select 1 from app.conversations c where c.id = cid and c.ended_at is null
       and (c.kind = 'group' or not exists (
         select 1 from app.conversation_members m where m.conversation_id = c.id
           and m.user_id <> app.current_user_id()
           and (m.left_at is not null or app.is_blocked_between(m.user_id, app.current_user_id()))))) $$;

-- Names of a conversation's members, for its members only. Deleted accounts read "Deleted user".
create or replace function app.chat_members(cid uuid)
  returns table (user_id uuid, display_name text, handle text, role text, active boolean)
  language sql stable security definer set search_path = app, pg_temp as
$$ select m.user_id,
          case when p.status = 'deleted' then 'Deleted user'
               else coalesce(pp.display_name, p.display_name, 'Member') end,
          case when p.status = 'deleted' then null else pp.handle::text end,
          m.role, m.left_at is null
   from app.conversation_members m
   join app.profiles p on p.id = m.user_id
   left join app.public_profiles pp on pp.user_id = m.user_id
   where m.conversation_id = cid and app.is_conversation_member(cid)
   order by m.joined_at, m.user_id $$;

-- Attachments are private media; members fetch them through the chat API (never public URLs).
create or replace function app.chat_attachment(mid uuid)
  returns table (asset_id uuid, owner_user_id uuid, variants jsonb)
  language sql stable security definer set search_path = app, pg_temp as
$$ select a.id, a.owner_user_id, a.variants
   from app.messages msg join app.media_assets a on a.id = msg.media_asset_id
   where msg.id = mid and msg.deleted_at is null and app.is_conversation_member(msg.conversation_id)
     and a.visibility = 'private' and a.scan_state in ('clean','published') $$;

-- Counts only, for the gap 25 scale trigger: admins and the worker, never message content.
create or replace function app.chat_scale_counts(out active_members_24h bigint, out messages_last_hour bigint)
  language plpgsql stable security definer set search_path = app, pg_temp as
$$
begin
  if app.current_user_id() is not null and not app.is_staff('admin') then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  select count(distinct m.user_id) into active_members_24h
    from app.conversation_members m join app.conversations c on c.id = m.conversation_id
   where m.left_at is null and c.last_message_at > now() - interval '24 hours';
  select count(*) into messages_last_hour from app.messages where created_at > now() - interval '1 hour';
end $$;

-- Trust & safety removal: staff never read conversations; they act on the reported message id.
create or replace function app.moderate_message(mid uuid) returns boolean
  language plpgsql security definer set search_path = app, pg_temp as
$$
begin
  if not app.is_staff('trust_safety') then raise exception 'not allowed' using errcode = '42501'; end if;
  update app.messages set body = null, media_asset_id = null, deleted_at = coalesce(deleted_at, now())
   where id = mid;
  return found;
end $$;

create or replace function app.touch_conversation() returns trigger
  language plpgsql security definer set search_path = app, pg_temp as
$$
begin
  update app.conversations set last_message_at = new.created_at where id = new.conversation_id;
  return new;
end $$;

create trigger message_touches_conversation after insert on app.messages
  for each row execute function app.touch_conversation();

-- Senders edit their own text for 15 minutes and may delete (tombstone); nothing else moves.
create or replace function app.guard_message_update() returns trigger
  language plpgsql security definer set search_path = app, pg_temp as
$$
begin
  if app.current_user_id() is null then return new; end if;
  if new.conversation_id is distinct from old.conversation_id or new.sender_id is distinct from old.sender_id
     or new.created_at is distinct from old.created_at
     or (new.media_asset_id is distinct from old.media_asset_id and new.media_asset_id is not null)
     or (old.deleted_at is not null and new.deleted_at is null) then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  if new.deleted_at is null and new.body is distinct from old.body
     and (old.deleted_at is not null or old.created_at < now() - interval '15 minutes') then
    raise exception 'edit window closed' using errcode = '42501';
  end if;
  return new;
end $$;

create trigger message_update_guard before update on app.messages
  for each row execute function app.guard_message_update();

-- Realtime authorization (D-190): receive broadcasts on `chat:<conversation id>` only as an
-- active member. The caller is the JWT subject Realtime sets for the subscribing client.
create schema if not exists chat_rt;
revoke all on schema chat_rt from public;

create or replace function chat_rt.can_receive(topic text) returns boolean
  language plpgsql stable security definer set search_path = app, pg_temp as
$$
declare
  uid uuid;
  cid uuid;
begin
  if topic is null or topic !~ '^chat:[0-9a-f-]{36}$' then return false; end if;
  begin
    uid := coalesce(nullif(current_setting('request.jwt.claim.sub', true), ''),
                    nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub')::uuid;
    cid := substring(topic from 6)::uuid;
  exception when others then
    return false;
  end;
  return app.is_member_of(cid, uid);
end $$;

revoke all on function chat_rt.can_receive(text) from public;
"""

REALTIME = """
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'grant usage on schema chat_rt to authenticated';
    execute 'grant execute on function chat_rt.can_receive(text) to authenticated';
  end if;
  if to_regclass('realtime.messages') is not null then
    execute 'drop policy if exists cookcircle_chat_receive on realtime.messages';
    execute $p$create policy cookcircle_chat_receive on realtime.messages for select to authenticated
      using (realtime.messages.extension = 'broadcast' and chat_rt.can_receive(realtime.topic()))$p$;
  end if;
end $$
"""

FUNCTION_SIGNATURES = [
    "is_member_of(uuid, uuid)",
    "is_conversation_member(uuid)",
    "conversation_creator(uuid)",
    "can_chat_with(uuid)",
    "is_mutual_follow(uuid)",
    "can_send(uuid)",
    "chat_members(uuid)",
    "chat_attachment(uuid)",
    "moderate_message(uuid)",
    "chat_scale_counts()",
]

ME = "app.current_user_id()"
TS = "app.is_staff('trust_safety')"

POLICIES: list[tuple[str, list[str]]] = [
    (
        "conversations",
        [
            "create policy conversations_read on app.conversations for select using (app.is_conversation_member(id))",
            f"create policy conversations_insert on app.conversations for insert with check (created_by = {ME})",
            "create policy conversations_update on app.conversations for update"
            " using (app.is_conversation_member(id)) with check (app.is_conversation_member(id))",
        ],
    ),
    (
        "conversation_members",
        [
            "create policy members_read_chat on app.conversation_members for select"
            f" using (user_id = {ME} or app.is_conversation_member(conversation_id))",
            "create policy members_insert_chat on app.conversation_members for insert with check ("
            f" app.conversation_creator(conversation_id) = {ME}"
            f" and (user_id = {ME} or app.can_chat_with(user_id)))",
            "create policy members_update_chat on app.conversation_members for update"
            f" using (user_id = {ME}) with check (user_id = {ME})",
        ],
    ),
    (
        "messages",
        [
            "create policy messages_read on app.messages for select using (app.is_conversation_member(conversation_id))",
            "create policy messages_insert on app.messages for insert"
            f" with check (sender_id = {ME} and app.can_send(conversation_id))",
            "create policy messages_update on app.messages for update"
            f" using (sender_id = {ME}) with check (sender_id = {ME})",
        ],
    ),
    (
        "message_reports",
        [
            f"create policy message_reports_read on app.message_reports for select using (reporter_id = {ME} or {TS})",
            "create policy message_reports_insert on app.message_reports for insert with check ("
            f" reporter_id = {ME} and exists (select 1 from app.messages m where m.id = message_id))",
        ],
    ),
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
    for table, policies in POLICIES:
        op.execute(f"alter table app.{table} enable row level security")
        for policy in policies:
            op.execute(policy)
    op.execute(REALTIME)


def downgrade() -> None:
    op.execute(
        "do $$ begin if to_regclass('realtime.messages') is not null then"
        " execute 'drop policy if exists cookcircle_chat_receive on realtime.messages'; end if; end $$"
    )
    op.execute("drop schema if exists chat_rt cascade")
    for table in ("message_reports", "messages", "conversation_members", "conversations"):
        op.execute(f"drop table if exists app.{table} cascade")
    for fn in ("touch_conversation()", "guard_message_update()"):
        op.execute(f"drop function if exists app.{fn} cascade")
    for sig in FUNCTION_SIGNATURES:
        op.execute(f"drop function if exists app.{sig}")
    op.execute("alter table app.notifications drop constraint ck_notifications_kind")
    op.execute(
        "alter table app.notifications add constraint ck_notifications_kind check"
        " (kind in ('reaction','comment','reply','follow','follow_request','tag','system'))"
    )
    op.execute("alter table app.social_notification_prefs drop constraint ck_social_notification_prefs_kind")
    op.execute(
        "alter table app.social_notification_prefs add constraint ck_social_notification_prefs_kind check"
        " (kind in ('reaction','comment','reply','follow','follow_request','tag','system'))"
    )
