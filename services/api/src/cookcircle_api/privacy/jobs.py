"""Privacy jobs: account deletion and data export (FR-01, §14, App Store 5.1.1(v)).

Run by the worker role. Deletion removes the user's private data, hands shared households to
the next member, archives a household of one, anonymises the profile and deletes the sign-in
identity when the identity provider's admin key is configured.
"""

import json
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import httpx
import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api import storage
from cookcircle_api.common.ops import utcnow
from cookcircle_api.notifications import email
from cookcircle_api.settings import get_settings
from cookcircle_api.social.deletion import remove_social_footprint

log = structlog.get_logger()

# Rows owned privately by the user, deleted outright.
PRIVATE_TABLES = [
    "intake_revisions where intake_entry_id in (select id from app.intake_entries where user_id = :u)",
    "intake_entries where user_id = :u",
    "nutrition_targets where user_id = :u",
    "diet_preferences where user_id = :u",
    "user_exclusions where user_id = :u",
    "saved_recipes where user_id = :u",
    "recipe_hides where user_id = :u",
    "recommendation_feedback where user_id = :u",
    "recommendation_sessions where user_id = :u",
    "device_tokens where user_id = :u",
    "notification_preferences where user_id = :u",
    "device_attestations where user_id = :u",
    "attestation_challenges where user_id = :u",
    "idempotency_keys where user_id = :u",
    # Receipt imports (C2-B): raw text and lines cascade; images are deleted below.
    "receipt_imports where user_id = :u",
    "staff_roles where user_id = :u",
]


async def delete_account(session: AsyncSession, payload: dict[str, Any]) -> None:
    request_id, user_id = payload["request_id"], payload["user_id"]
    req = (
        await session.execute(
            text("select status, due_at from app.privacy_requests where id = :r for update"),
            {"r": request_id},
        )
    ).first()
    if req is None or req.status != "pending":
        return  # cancelled or already done: idempotent no-op
    if req.due_at > utcnow():
        raise RuntimeError("deletion not yet due")  # retried later by the job runner
    # Collected before any household cascade removes the rows that point at the images.
    receipt_images = (
        (
            await session.execute(
                text(
                    "select image_key from app.receipt_imports where user_id = :u and image_key is not null"
                ),
                {"u": user_id},
            )
        )
        .scalars()
        .all()
    )

    # Community content first (gap 15, T39): off every surface, tombstones, counters re-run.
    await remove_social_footprint(session, user_id)

    memberships = (
        await session.execute(
            text(
                "select household_id, role from app.household_members where user_id = :u and status = 'active'"
            ),
            {"u": user_id},
        )
    ).all()
    for m in memberships:
        others = (
            (
                await session.execute(
                    text(
                        "select user_id from app.household_members where household_id = :h and status = 'active'"
                        " and user_id <> :u order by joined_at"
                    ),
                    {"h": m.household_id, "u": user_id},
                )
            )
            .scalars()
            .all()
        )
        if others and m.role == "owner":
            await session.execute(
                text(
                    "update app.household_members set role = 'owner' where household_id = :h and user_id = :o"
                ),
                {"h": m.household_id, "o": others[0]},
            )
        await session.execute(
            text(
                "update app.household_members set status = 'left', role = 'member', left_at = now()"
                " where household_id = :h and user_id = :u"
            ),
            {"h": m.household_id, "u": user_id},
        )
        if not others:
            # A household of one: its shared kitchen data goes with the account.
            await session.execute(text("delete from app.households where id = :h"), {"h": m.household_id})

    await _delete_media(session, user_id)
    for clause in PRIVATE_TABLES:
        await session.execute(text(f"delete from app.{clause}"), {"u": user_id})
    await session.execute(
        text(
            "update app.profiles set display_name = null, status = 'deleted', deleted_at = now(),"
            " adult_attested_at = null where id = :u"
        ),
        {"u": user_id},
    )
    await session.execute(
        text("update app.privacy_requests set status = 'completed', completed_at = now() where id = :r"),
        {"r": request_id},
    )
    await session.execute(
        text(
            "insert into app.audit_events (actor_id, role, action, resource_type, resource_id)"
            " values (null, 'system', 'account.deleted', 'profile', :u)"
        ),
        {"u": user_id},
    )
    settings = get_settings()
    if receipt_images:
        # Deleted by an idempotent follow-up job after this transaction commits, so no storage
        # call happens while the deletion holds its locks (constitution V).
        await session.execute(
            text(
                "insert into app.jobs (kind, payload, dedupe_key) values"
                " ('receipts.delete_images', cast(:p as jsonb), :d) on conflict (dedupe_key) do nothing"
            ),
            {"p": json.dumps({"keys": list(receipt_images)}), "d": f"receipt-images:{user_id}"},
        )
    if settings.supabase_secret_key is not None:
        secret = settings.supabase_secret_key.get_secret_value()
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.delete(
                f"{settings.supabase_url}/auth/v1/admin/users/{user_id}",
                headers={"Authorization": f"Bearer {secret}", "apikey": secret},
            )
            if response.status_code not in (200, 204, 404):
                response.raise_for_status()
    else:
        log.warning("account.identity_not_deleted_no_admin_key")


async def _delete_media(session: AsyncSession, user_id: str) -> None:
    """Remove the user's photos and their stored variants. Blocked assets (CSAM evidence) stay:
    they are retained in the restricted store under the documented legal exception (D-096, D-132)."""
    from cookcircle_api.common.ops import enqueue
    from cookcircle_api.media.service import private_key, public_key

    settings = get_settings()
    rows = (
        await session.execute(
            text(
                "delete from app.media_assets where owner_user_id = :u and scan_state <> 'blocked'"
                " returning id, storage_key, variants"
            ),
            {"u": user_id},
        )
    ).all()
    objects: list[list[str]] = []
    for row in rows:
        labels = [int(n) for n in (row.variants or {}).get("sizes", {})]
        objects.append([settings.storage_quarantine_bucket, row.storage_key])
        objects += [
            [settings.storage_private_bucket, private_key(uuid.UUID(user_id), row.id, n)] for n in labels
        ]
        objects += [[settings.storage_public_bucket, public_key(row.id, n)] for n in labels]
    if objects:
        await enqueue(session, "media.purge_objects", {"objects": objects})


def _json_default(value: object) -> str:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (Decimal, uuid.UUID)):
        return str(value)
    raise TypeError(type(value).__name__)


async def _rows(session: AsyncSession, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(r._mapping) for r in (await session.execute(text(sql), params)).all()]


async def export_data(session: AsyncSession, payload: dict[str, Any]) -> None:
    request_id, user_id, household_id = payload["request_id"], payload["user_id"], payload.get("household_id")
    u = {"u": user_id}
    document: dict[str, Any] = {
        "generated_at": datetime.now(UTC),
        "profile": await _rows(session, "select * from app.profiles where id = :u", u),
        "preferences": await _rows(session, "select * from app.diet_preferences where user_id = :u", u),
        "exclusions": await _rows(
            session, "select kind, value, created_at from app.user_exclusions where user_id = :u", u
        ),
        "targets": await _rows(
            session, "select * from app.nutrition_targets where user_id = :u order by effective_from", u
        ),
        "consents": await _rows(
            session,
            "select purpose, granted, policy_version, recorded_at from app.consent_events where user_id = :u",
            u,
        ),
        "intake": await _rows(
            session, "select * from app.intake_entries where user_id = :u order by consumed_at", u
        ),
        "saved_recipes": await _rows(
            session, "select recipe_id, saved_at from app.saved_recipes where user_id = :u", u
        ),
        "feedback": await _rows(
            session,
            "select recipe_id, action, reason, created_at from app.recommendation_feedback where user_id = :u",
            u,
        ),
        "receipts": await _rows(
            session,
            "select r.id, r.status, r.retailer, r.purchased_on, r.created_at, r.accepted_at,"
            " coalesce(json_agg(json_build_object('raw_text', l.raw_text, 'quantity', l.quantity,"
            " 'unit', l.unit, 'status', l.status) order by l.position) filter (where l.id is not null),"
            " '[]') as lines from app.receipt_imports r"
            " left join app.receipt_lines l on l.receipt_import_id = r.id"
            " where r.user_id = :u group by r.id order by r.created_at",
            u,
        ),
    }
    if household_id:
        owner = (
            await session.execute(
                text(
                    "select 1 from app.household_members where household_id = :h and user_id = :u and role = 'owner'"
                ),
                {"h": household_id, "u": user_id},
            )
        ).first()
        if owner:
            h = {"h": household_id}
            document["household"] = {
                "pantry": await _rows(session, "select * from app.pantry_lots where household_id = :h", h),
                "cook_events": await _rows(
                    session,
                    "select id, recipe_version_id, cooked_at, servings_made, status from app.cook_events"
                    " where household_id = :h",
                    h,
                ),
            }
    key = f"exports/{user_id}/{request_id}.json"
    await storage.put(
        get_settings().storage_private_bucket,
        key,
        json.dumps(document, default=_json_default, indent=2).encode(),
        "application/json",
    )
    await session.execute(
        text(
            "update app.privacy_requests set status = 'completed', completed_at = now(), result_location = :k"
            " where id = :r"
        ),
        {"k": key, "r": request_id},
    )


async def send_invite_email(session: AsyncSession, payload: dict[str, Any]) -> None:
    await email.send(
        payload["to"],
        "You're invited to a CookCircle kitchen",
        "Someone invited you to share their kitchen on CookCircle.\n\n"
        f"Open this link on your phone: {payload['url']}\n"
        f"Or enter this code in the app: {payload['code']}\n\n"
        "The invite expires in 7 days. If you weren't expecting it, you can ignore this email.",
    )


JOB_HANDLERS = {
    "privacy.delete_account": delete_account,
    "privacy.export": export_data,
    "email.invite": send_invite_email,
}
