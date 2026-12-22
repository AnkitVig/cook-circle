"""Household subscriptions: entitlements and deduplicated billing events (E17-T01, gap 20, D-080).

Additive only. Security model (D-094, D-135):
- Household members read their household's entitlement; support staff can read any.
- The API role cannot write either table. The unauthenticated webhook records an event through
  `app.record_billing_event`, a SECURITY DEFINER function that only inserts (deduplicated by
  event id) and reports whether the event was new. The worker role applies events to entitlements.
- `billing_events.payload` holds an allow-listed subset of the RevenueCat event: no prices,
  subscriber attributes, emails or card data.

Revision ID: 0009
Revises: 0008
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
create table app.subscription_entitlements (
  id uuid primary key default gen_random_uuid(),
  household_id uuid not null references app.households(id) on delete cascade,
  purchaser_user_id uuid not null,
  store text not null,
  product_id text not null,
  status text not null check (status in ('active','grace','expired','refunded')),
  current_period_end timestamptz not null,
  last_event_at timestamptz not null,
  updated_at timestamptz not null default now(),
  constraint uq_subscription_entitlements_purchaser_store unique (purchaser_user_id, store)
)"""
    )
    op.execute(
        "create index ix_subscription_entitlements_household on app.subscription_entitlements (household_id)"
    )
    op.execute(
        """
create table app.billing_events (
  event_id text primary key,
  type text not null,
  payload jsonb not null default '{}'::jsonb,
  received_at timestamptz not null default now(),
  processed_at timestamptz,
  outcome text
)"""
    )
    for table in ("subscription_entitlements", "billing_events"):
        op.execute(f"alter table app.{table} enable row level security")
    op.execute(
        "create policy entitlements_member_read on app.subscription_entitlements for select"
        " using (app.is_household_member(household_id) or app.is_staff('support'))"
    )
    op.execute(
        "create policy billing_events_staff_read on app.billing_events for select"
        " using (app.is_staff('admin') or app.is_staff('support'))"
    )
    op.execute(
        """
create or replace function app.record_billing_event(p_event_id text, p_type text, p_payload jsonb)
  returns boolean language plpgsql security definer set search_path = app, pg_temp as
$$ declare inserted integer;
begin
  if length(p_event_id) not between 1 and 200 or length(p_type) not between 1 and 64
     or octet_length(p_payload::text) > 65536 then
    raise exception 'invalid billing event' using errcode = '22023';
  end if;
  insert into app.billing_events (event_id, type, payload) values (p_event_id, p_type, p_payload)
    on conflict (event_id) do nothing;
  get diagnostics inserted = row_count;
  return inserted = 1;
end $$"""
    )
    op.execute("revoke all on function app.record_billing_event(text, text, jsonb) from public")
    op.execute("grant execute on function app.record_billing_event(text, text, jsonb) to cookcircle_app")


def downgrade() -> None:
    op.execute("drop function if exists app.record_billing_event(text, text, jsonb)")
    op.execute("drop table if exists app.billing_events")
    op.execute("drop table if exists app.subscription_entitlements")
