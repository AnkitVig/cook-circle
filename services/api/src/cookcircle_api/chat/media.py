"""Chat attachment lifecycle (D-210, D-212, D-214).

- Purge: when a message is deleted, removed by staff, or expires, its chat photo row and stored
  variants go too. Assets in state `blocked` (CSAM evidence) are never purged by routine paths.
- Evidence: a CSAM report on a chat photo copies the stored variant into the restricted bucket
  with a manifest, blocks the asset, and records the mandatory-report obligation, the same path
  the media pipeline uses for a scanner match (D-132). Nothing is reported automatically.
"""

import hashlib
import json
import uuid
from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api import storage
from cookcircle_api.common.ops import audit, enqueue, utcnow
from cookcircle_api.media.service import evidence_prefix, private_key
from cookcircle_api.settings import get_settings


async def purge_chat_media(session: AsyncSession, asset_ids: Sequence[uuid.UUID | str]) -> int:
    """Delete chat photos no live message still uses; storage objects go in a follow-up job."""
    ids = [uuid.UUID(str(a)) for a in asset_ids if a]
    if not ids:
        return 0
    settings = get_settings()
    rows = (
        await session.execute(
            text(
                "delete from app.media_assets a where a.id = any(:ids) and a.purpose = 'chat'"
                " and a.scan_state <> 'blocked'"
                " and not exists (select 1 from app.messages m where m.media_asset_id = a.id and m.deleted_at is null)"
                " returning a.id, a.owner_user_id, a.storage_key, a.variants"
            ),
            {"ids": ids},
        )
    ).all()
    objects: list[list[str]] = []
    for row in rows:
        labels = [int(n) for n in (row.variants or {}).get("sizes", {})]
        objects.append([settings.storage_quarantine_bucket, row.storage_key])
        objects += [
            [settings.storage_private_bucket, private_key(row.owner_user_id, row.id, n)] for n in labels
        ]
    if objects:
        await enqueue(session, "media.purge_objects", {"objects": objects})
    return len(rows)


async def preserve_csam_evidence(
    session: AsyncSession, asset_id: uuid.UUID, case_id: uuid.UUID | None
) -> None:
    """Worker only. Idempotent: an asset already blocked is left as it is."""
    settings = get_settings()
    asset = (
        await session.execute(
            text(
                "select id, owner_user_id, purpose, content_type, variants, scan_state, created_at"
                " from app.media_assets where id = :a for update"
            ),
            {"a": asset_id},
        )
    ).first()
    if asset is None or asset.scan_state == "blocked":
        return
    sizes = sorted(int(n) for n in (asset.variants or {}).get("sizes", {}))
    prefix = evidence_prefix(asset.id)
    stored: list[dict[str, object]] = []
    for size in sizes[-1:]:  # the largest variant is the best evidence copy we hold
        data = await storage.get(
            settings.storage_private_bucket, private_key(asset.owner_user_id, asset.id, size)
        )
        await storage.put(
            settings.storage_restricted_bucket, f"{prefix}/reported_{size}.webp", data, "image/webp"
        )
        stored.append({"size": size, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
    manifest = {
        "asset_id": str(asset.id),
        "owner_user_id": str(asset.owner_user_id) if asset.owner_user_id else None,
        "purpose": asset.purpose,
        "source": "chat_report",
        "case_id": str(case_id) if case_id else None,
        "uploaded_at": asset.created_at.isoformat(),
        "preserved_at": utcnow().isoformat(),
        "variants": stored,
    }
    await storage.put(
        settings.storage_restricted_bucket,
        f"{prefix}/manifest.json",
        json.dumps(manifest, sort_keys=True).encode(),
        "application/json",
    )
    await session.execute(
        text(
            "update app.media_assets set scan_state = 'blocked', visibility = 'private', variants = '{}'::jsonb,"
            " retention_until = null where id = :a"
        ),
        {"a": asset.id},
    )
    for size in sizes:
        await storage.delete(
            settings.storage_private_bucket, private_key(asset.owner_user_id, asset.id, size)
        )
    await audit(
        session,
        actor_id=None,
        role="system",
        action="chat.csam_evidence_preserved",
        resource_type="media_asset",
        resource_id=str(asset.id),
        delta={"evidence": prefix, "case_id": str(case_id) if case_id else None},
    )
    await enqueue(
        session,
        "trust_safety.csam_report_required",
        {"asset_id": str(asset.id), "evidence": prefix, "provider": "user_report", "reference": str(case_id)},
        dedupe_key=f"csam_report:{asset.id}",
    )
