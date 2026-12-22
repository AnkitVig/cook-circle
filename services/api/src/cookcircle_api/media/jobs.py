"""Worker jobs for the media pipeline (gap 12, D-064, D-130..D-134).

`media.process` runs as the worker role and is idempotent: it only acts on a `pending` asset, and
every storage write is an upsert, so a retry after a crash repeats the same work.
"""

import asyncio
import hashlib
import json
import uuid
from datetime import timedelta
from typing import Any

import structlog
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api import storage
from cookcircle_api.catalog.models import MediaAsset
from cookcircle_api.common.ops import audit, utcnow
from cookcircle_api.media import imaging, scanning
from cookcircle_api.media.service import (
    PUBLISHABLE_PURPOSES,
    evidence_prefix,
    private_key,
    public_key,
)
from cookcircle_api.settings import get_settings

log = structlog.get_logger()

ABANDONED_GRACE = timedelta(hours=1)


async def enqueue(
    session: AsyncSession, kind: str, payload: dict[str, Any], *, dedupe_key: str | None = None
) -> None:
    """Worker-side enqueue: the worker role writes the queue directly (`app.enqueue_job` is API-only)."""
    await session.execute(
        text(
            "insert into app.jobs (kind, payload, dedupe_key) values (:k, cast(:p as jsonb), :d)"
            " on conflict (dedupe_key) do nothing"
        ),
        {"k": kind, "p": json.dumps(payload, default=str), "d": dedupe_key},
    )


async def _fail(session: AsyncSession, asset: MediaAsset, reason: str) -> None:
    settings = get_settings()
    asset.scan_state = "failed"
    asset.retention_until = None
    await session.flush()
    await storage.delete(settings.storage_quarantine_bucket, asset.storage_key)
    log.info("media.rejected", asset_id=str(asset.id), reason=reason)


async def _block_csam(
    session: AsyncSession, asset: MediaAsset, data: bytes, scan: scanning.ScanResult
) -> None:
    """Preserve evidence, block, suspend, audit and record the reporting obligation.

    The matched bytes go only to the restricted bucket; no variant is ever written, and the
    quarantine copy is removed once the evidence copy exists.
    """
    settings = get_settings()
    prefix = evidence_prefix(asset.id)
    digest = hashlib.sha256(data).hexdigest()
    manifest = {
        "asset_id": str(asset.id),
        "owner_user_id": str(asset.owner_user_id) if asset.owner_user_id else None,
        "purpose": asset.purpose,
        "content_type": asset.content_type,
        "byte_size": len(data),
        "sha256": digest,
        "uploaded_at": asset.created_at.isoformat(),
        "detected_at": utcnow().isoformat(),
        "provider": scan.provider,
        "provider_reference": scan.reference,
    }
    await storage.put(settings.storage_restricted_bucket, f"{prefix}/original", data, asset.content_type)
    await storage.put(
        settings.storage_restricted_bucket,
        f"{prefix}/manifest.json",
        json.dumps(manifest, sort_keys=True).encode(),
        "application/json",
    )
    asset.scan_state = "blocked"
    asset.visibility = "private"
    asset.variants = {}
    asset.retention_until = None  # evidence retention follows the runbook, not media retention
    await session.flush()
    await storage.delete(settings.storage_quarantine_bucket, asset.storage_key)

    delta = {"provider": scan.provider, "reference": scan.reference, "sha256": digest, "evidence": prefix}
    await audit(
        session,
        actor_id=None,
        role="system",
        action="media.csam_match",
        resource_type="media_asset",
        resource_id=str(asset.id),
        delta=delta,
    )
    if asset.owner_user_id is not None:
        await _suspend_owner(session, asset.owner_user_id, asset.id)
    await enqueue(
        session,
        "trust_safety.csam_report_required",
        {
            "asset_id": str(asset.id),
            "evidence": prefix,
            "provider": scan.provider,
            "reference": scan.reference,
        },
        dedupe_key=f"csam_report:{asset.id}",
    )
    log.error("media.csam_match", asset_id=str(asset.id), provider=scan.provider)


async def _suspend_owner(session: AsyncSession, owner: uuid.UUID, asset_id: uuid.UUID) -> None:
    """Suspend the account and take down anything it already published."""
    settings = get_settings()
    await session.execute(
        text("update app.profiles set status = 'suspended' where id = :u and status <> 'deleted'"),
        {"u": owner},
    )
    withdrawn = (
        await session.execute(
            text(
                "update app.media_assets set scan_state = 'clean', visibility = 'private'"
                " where owner_user_id = :u and scan_state = 'published' returning id, variants"
            ),
            {"u": owner},
        )
    ).all()
    objects = [
        [settings.storage_public_bucket, public_key(row.id, int(label))]
        for row in withdrawn
        for label in (row.variants or {}).get("sizes", {})
    ]
    if objects:
        await enqueue(session, "media.purge_objects", {"objects": objects})
    await audit(
        session,
        actor_id=None,
        role="system",
        action="account.suspend",
        resource_type="profile",
        resource_id=str(owner),
        delta={"reason": "csam_match", "media_asset_id": str(asset_id), "withdrawn_public": len(withdrawn)},
    )


async def process_media(session: AsyncSession, payload: dict[str, Any]) -> None:
    settings = get_settings()
    asset = (
        await session.execute(select(MediaAsset).where(MediaAsset.id == uuid.UUID(payload["asset_id"])))
    ).scalar_one_or_none()
    if asset is None or asset.scan_state != "pending":
        return  # deleted by its owner, or already processed (retry after success)

    data = await storage.get(settings.storage_quarantine_bucket, asset.storage_key)
    if len(data) > settings.media_max_bytes or imaging.sniff(data) != asset.content_type:
        await _fail(session, asset, "type_or_size_mismatch")
        return
    try:
        processed = await asyncio.to_thread(imaging.process, data)
    except imaging.ImageRejected as exc:
        await _fail(session, asset, str(exc))
        return

    # CSAM hash matching runs on the original bytes, before anything is written anywhere visible.
    scan = await scanning.get_scanner().scan(data, asset.content_type)
    if scan.matched:
        await _block_csam(session, asset, data, scan)
        return

    sizes: dict[str, dict[str, int]] = {}
    for v in processed.variants:
        await storage.put(
            settings.storage_private_bucket,
            private_key(asset.owner_user_id, asset.id, v.label),
            v.data,
            "image/webp",
        )
        sizes[str(v.label)] = {"width": v.width, "height": v.height, "bytes": len(v.data)}
    asset.width, asset.height = processed.width, processed.height
    asset.byte_size = len(data)
    asset.variants = {"sizes": sizes}
    asset.retention_until = None
    asset.scan_state = "clean"

    verdict = await scanning.get_classifier().classify(processed.variants[-1].data)
    # Recorded so private sharing (chat, D-210) can require a real CSAM check and a classifier pass.
    asset.variants = {
        **asset.variants,
        "scan": {"csam_checked": scan.configured, "classifier": verdict.verdict},
    }
    if verdict.verdict == "block":
        asset.scan_state = "blocked"
        asset.variants = {}
        await session.flush()
        for v in processed.variants:
            await storage.delete(
                settings.storage_private_bucket, private_key(asset.owner_user_id, asset.id, v.label)
            )
        await audit(
            session,
            actor_id=None,
            role="system",
            action="media.classifier_block",
            resource_type="media_asset",
            resource_id=str(asset.id),
            delta={"provider": verdict.provider, "labels": list(verdict.labels)},
        )
    elif not scan.configured:
        # D-091: without a CSAM provider nothing becomes public, whatever the purpose.
        log.info("media.not_published", asset_id=str(asset.id), reason="csam_provider_not_configured")
    elif verdict.verdict == "review":
        log.info("media.not_published", asset_id=str(asset.id), reason="classifier_review")
    elif asset.purpose in PUBLISHABLE_PURPOSES:
        for v in processed.variants:
            await storage.put(
                settings.storage_public_bucket, public_key(asset.id, v.label), v.data, "image/webp"
            )
        asset.scan_state = "published"
        asset.visibility = "public"
    await session.flush()
    await storage.delete(settings.storage_quarantine_bucket, asset.storage_key)
    log.info("media.processed", asset_id=str(asset.id), state=asset.scan_state, variants=len(sizes))


async def csam_report_required(session: AsyncSession, payload: dict[str, Any]) -> None:
    """Record the mandatory-report obligation (stub, D-132).

    Sends nothing. Trust & safety files the report (Cybertip.ca in Canada; NCMEC CyberTipline if
    serving the US) following docs/runbooks/csam-response.md, which counsel must complete.
    """
    await audit(
        session,
        actor_id=None,
        role="system",
        action="trust_safety.csam_report_required",
        resource_type="media_asset",
        resource_id=payload.get("asset_id"),
        delta={
            "evidence": payload.get("evidence"),
            "provider": payload.get("provider"),
            "reference": payload.get("reference"),
            "status": "awaiting_manual_report",
            "runbook": "docs/runbooks/csam-response.md",
        },
    )
    log.error("trust_safety.csam_report_required", asset_id=payload.get("asset_id"))


async def purge_objects(session: AsyncSession, payload: dict[str, Any]) -> None:
    """Delete storage objects after their rows are gone (deletes are idempotent)."""
    restricted = get_settings().storage_restricted_bucket
    for bucket, key in payload.get("objects", []):
        if bucket == restricted:
            continue  # evidence is never removed by routine jobs
        await storage.delete(bucket, key)


async def purge_abandoned(session: AsyncSession, payload: dict[str, Any]) -> None:
    """Drop upload slots that never received bytes (or were never processed) after their window."""
    settings = get_settings()
    rows = (
        await session.execute(
            text(
                "delete from app.media_assets where scan_state = 'pending'"
                " and retention_until is not null and retention_until < :cutoff returning storage_key"
            ),
            {"cutoff": utcnow() - ABANDONED_GRACE},
        )
    ).all()
    for row in rows:
        await storage.delete(settings.storage_quarantine_bucket, row.storage_key)


JOB_HANDLERS = {
    "media.process": process_media,
    "media.purge_objects": purge_objects,
    "media.purge_abandoned": purge_abandoned,
    "trust_safety.csam_report_required": csam_report_required,
}
SCHEDULE = [("media.purge_abandoned", 3600)]
