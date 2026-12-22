"""Receipt import: upload, extraction (worker), mapping, review and accept (C2-B, §13).

Flow: extraction → normalised candidates → human confirmation. Imports never directly become
stock: only lines the uploader accepts are added, through the pantry service, as new lots
(constitution I). The image, raw text and lines are private to the uploader (constitution II);
the only thing the household sees is the stock that was accepted.
"""

import hashlib
import re
import uuid
from decimal import Decimal
from typing import Any

import structlog
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api import storage
from cookcircle_api.catalog.models import Ingredient
from cookcircle_api.common.errors import ApiError, not_found
from cookcircle_api.common.ops import emit, enqueue, utcnow
from cookcircle_api.common.ratelimit import exceeded_in_own_transaction
from cookcircle_api.common.switches import is_enabled
from cookcircle_api.db import worker_session
from cookcircle_api.pantry.schemas import AddItem
from cookcircle_api.pantry.service import add_items, household_today
from cookcircle_api.receipts import extractor as ex
from cookcircle_api.receipts import schemas as s
from cookcircle_api.receipts.models import ReceiptImport, ReceiptLine
from cookcircle_api.settings import get_settings

log = structlog.get_logger()

MATCH_THRESHOLD = Decimal("0.300")
JOB_KIND = "receipts.extract"

SIGNATURES: list[tuple[str, bytes, int]] = [
    ("image/jpeg", b"\xff\xd8\xff", 0),
    ("image/png", b"\x89PNG\r\n\x1a\n", 0),
]
HEIC_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"heim", b"heis"}


def sniff(data: bytes) -> str | None:
    """The image type from its magic bytes; the declared Content-Type must agree."""
    for mime, magic, offset in SIGNATURES:
        if data[offset : offset + len(magic)] == magic:
            return mime
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:8] == b"ftyp" and data[8:12] in HEIC_BRANDS:
        return "image/heic"
    return None


# ---------------------------------------------------------------- upload


async def upload(
    session: AsyncSession,
    *,
    household_id: uuid.UUID,
    user_id: uuid.UUID,
    data: bytes,
    declared_type: str,
) -> s.ReceiptOut:
    settings = get_settings()
    if not data:
        raise ApiError(422, "empty_upload", "The image is empty")
    if len(data) > settings.receipt_max_bytes:
        raise ApiError(413, "too_large", "Receipt images must be 10 MB or smaller")
    kind = sniff(data)
    declared = declared_type.split(";")[0].strip().lower()
    if declared == "image/heif":
        declared = "image/heic"
    if kind is None or kind != declared:
        raise ApiError(415, "unsupported_image", "Upload a JPEG, PNG, HEIC or WebP photo of the receipt")
    digest = hashlib.sha256(data).hexdigest()
    own_duplicate = (
        await session.execute(
            select(ReceiptImport.id).where(
                ReceiptImport.household_id == household_id, ReceiptImport.image_sha256 == digest
            )
        )
    ).scalar_one_or_none()
    if own_duplicate is not None:
        raise _duplicate()
    if await exceeded_in_own_transaction("receipt.upload", str(user_id), user_id=user_id):
        raise ApiError(
            429, "rate_limited", "Too many receipts today, please try again tomorrow", retryable=True
        )

    import_id = uuid.uuid4()
    key = f"receipts/{household_id}/{import_id}"
    # Store first, with no row locks held, then record the import (constitution V).
    await storage.put(settings.storage_private_bucket, key, data, kind)
    try:
        async with session.begin_nested():
            session.add(
                ReceiptImport(
                    id=import_id,
                    household_id=household_id,
                    user_id=user_id,
                    status="processing",
                    image_sha256=digest,
                    image_key=key,
                    content_type=kind,
                    byte_size=len(data),
                    version=1,
                )
            )
            await session.flush()
    except IntegrityError:
        # Another member already imported this exact image into the household.
        await storage.delete(settings.storage_private_bucket, key)
        raise _duplicate() from None
    await enqueue(session, JOB_KIND, {"receipt_import_id": str(import_id)}, dedupe_key=f"receipt:{import_id}")
    return await view(session, import_id, user_id)


def _duplicate() -> ApiError:
    return ApiError(409, "duplicate_receipt", "This receipt was already imported in your household")


# ---------------------------------------------------------------- mapping (deterministic)


def normalize_name(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", name.lower())).strip()


async def propose_ingredient(session: AsyncSession, name: str) -> tuple[uuid.UUID | None, Decimal | None]:
    """Best reviewed ingredient by alias / canonical-name trigram similarity. Only a proposal."""
    normalized = normalize_name(name)
    if not normalized:
        return None, None
    row = (
        await session.execute(
            text(
                "select i.id, greatest("
                "  coalesce((select max(extensions.similarity(a.normalized_alias, :n))"
                "            from app.ingredient_aliases a where a.ingredient_id = i.id), 0),"
                "  extensions.similarity(lower(i.canonical_name), :n)) as score"
                " from app.ingredients i where i.review_status = 'reviewed'"
                " order by score desc, i.canonical_name limit 1"
            ),
            {"n": normalized},
        )
    ).first()
    if row is None:
        return None, None
    score = Decimal(str(row.score)).quantize(Decimal("0.001"))
    if score < MATCH_THRESHOLD:
        return None, score
    return row.id, score


# ---------------------------------------------------------------- worker job


async def _finish(
    import_id: uuid.UUID,
    *,
    lines: list[ex.ExtractedLine] | None,
    provider: str,
    model: str | None,
    fallback_reason: str | None,
    latency_ms: int | None,
    extraction: ex.Extraction | None = None,
) -> None:
    async with worker_session() as session:
        row = (
            await session.execute(
                select(ReceiptImport).where(ReceiptImport.id == import_id).with_for_update()
            )
        ).scalar_one_or_none()
        if row is None or row.status != "processing":
            return  # deleted meanwhile, or a duplicate run: idempotent no-op
        position = 0
        for line in lines or []:
            ingredient_id, confidence = await propose_ingredient(session, line.name)
            session.add(
                ReceiptLine(
                    id=uuid.uuid4(),
                    receipt_import_id=row.id,
                    user_id=row.user_id,
                    position=position,
                    raw_text=line.raw_text[:500],
                    proposed_ingredient_id=ingredient_id,
                    confidence=confidence if ingredient_id is not None else None,
                    quantity=line.quantity,
                    unit=line.unit,
                    status="proposed",
                )
            )
            position += 1
        if fallback_reason is None and position == 0:
            fallback_reason = "no_lines_found"
        row.status = "needs_manual_entry" if fallback_reason else "ready_for_review"
        row.fallback_reason = fallback_reason
        row.extractor = f"{provider}:{model}" if model else provider
        row.version += 1
        row.updated_at = utcnow()
        # Operational facts only: no receipt text, items, user or household identifiers.
        await emit(
            session,
            "ai.call_completed",
            {
                "task": "receipt_extraction",
                "provider": provider,
                "model": model,
                "latency_ms": latency_ms,
                "fallback": fallback_reason is not None,
                "fallback_reason": fallback_reason,
                "line_count": position,
                "input_tokens": extraction.input_tokens if extraction else None,
                "output_tokens": extraction.output_tokens if extraction else None,
                "cost_usd": str(extraction.cost_usd)
                if extraction and extraction.cost_usd is not None
                else None,
            },
        )


async def extract_job(_: AsyncSession, payload: dict[str, Any]) -> None:
    """Worker job. No locks are held during the storage read or the AI call (constitution V)."""
    import_id = uuid.UUID(payload["receipt_import_id"])
    async with worker_session() as session:
        row = (
            await session.execute(select(ReceiptImport).where(ReceiptImport.id == import_id))
        ).scalar_one_or_none()
        if row is None or row.status != "processing":
            return
        user_id, key, content_type = row.user_id, row.image_key, row.content_type
        enabled = await is_enabled(session, "receipts.import.enabled")
    extractor = ex.get_extractor()
    provider, model = extractor.provider, extractor.model
    if not enabled:
        await _finish(
            import_id, lines=None, provider=provider, model=model, fallback_reason="disabled", latency_ms=None
        )
        return
    if isinstance(extractor, ex.NullExtractor):
        await _finish(
            import_id,
            lines=None,
            provider=provider,
            model=model,
            fallback_reason="not_configured",
            latency_ms=None,
        )
        return
    if await exceeded_in_own_transaction("ai.calls", str(user_id), worker=True):
        await _finish(
            import_id, lines=None, provider=provider, model=model, fallback_reason="ai_quota", latency_ms=None
        )
        return
    if key is None:
        await _finish(
            import_id,
            lines=None,
            provider=provider,
            model=model,
            fallback_reason="image_missing",
            latency_ms=None,
        )
        return
    image = await storage.get(get_settings().storage_private_bucket, key)
    started = utcnow()
    try:
        extraction, latency = await ex.timed_extract(extractor, image, content_type)
    except ex.ExtractionUnavailable as exc:
        latency = int((utcnow() - started).total_seconds() * 1000)
        log.info("receipt.extract_fallback", provider=provider, reason=exc.reason, latency_ms=latency)
        await _finish(
            import_id,
            lines=None,
            provider=provider,
            model=model,
            fallback_reason=exc.reason,
            latency_ms=latency,
        )
        return
    await _finish(
        import_id,
        lines=extraction.lines,
        provider=extraction.provider,
        model=extraction.model,
        fallback_reason=None,
        latency_ms=latency,
        extraction=extraction,
    )


async def retention_job(session: AsyncSession, payload: dict[str, Any]) -> None:
    """Delete receipt images after the retention period (30 days). Rows and accepted stock stay."""
    days = get_settings().receipt_image_retention_days
    rows = (
        await session.execute(
            text(
                "select id, image_key from app.receipt_imports where image_key is not null"
                " and created_at < now() - make_interval(days => :d) order by created_at limit 500"
            ),
            {"d": days},
        )
    ).all()
    bucket = get_settings().storage_private_bucket
    for row in rows:
        await storage.delete(bucket, row.image_key)  # idempotent; a missing object is fine
        async with worker_session() as own:  # short transaction per row: no lock spans a delete
            await own.execute(
                text(
                    "update app.receipt_imports set image_key = null, image_deleted_at = now(),"
                    " updated_at = now() where id = :i"
                ),
                {"i": row.id},
            )


async def delete_images_job(_: AsyncSession, payload: dict[str, Any]) -> None:
    """After account deletion commits: remove that user's receipt images (idempotent)."""
    bucket = get_settings().storage_private_bucket
    for key in payload.get("keys", []):
        if isinstance(key, str) and key.startswith("receipts/"):
            await storage.delete(bucket, key)


# ---------------------------------------------------------------- review


async def _lock_import(
    session: AsyncSession, user_id: uuid.UUID, import_id: uuid.UUID, household_id: uuid.UUID
) -> ReceiptImport:
    row = (
        await session.execute(
            select(ReceiptImport)
            .where(ReceiptImport.id == import_id, ReceiptImport.user_id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if row is None:
        raise not_found("Receipt")
    if row.household_id != household_id:
        raise ApiError(
            409,
            "receipt_other_household",
            "This receipt belongs to a household you're no longer in",
            "You can still view or delete it.",
        )
    return row


def _open_for_review(row: ReceiptImport) -> None:
    if row.status == "processing":
        raise ApiError(409, "still_processing", "This receipt is still being read", retryable=True)
    if row.status == "completed":
        raise ApiError(409, "already_accepted", "This receipt was already added to the pantry")


async def _require_ingredient(session: AsyncSession, ingredient_id: uuid.UUID) -> None:
    if await session.get(Ingredient, ingredient_id) is None:
        raise ApiError(422, "unknown_ingredient", "That ingredient is not in the catalog")


async def update_receipt(
    session: AsyncSession,
    *,
    household_id: uuid.UUID,
    user_id: uuid.UUID,
    import_id: uuid.UUID,
    body: s.ReceiptPatch,
) -> s.ReceiptOut:
    row = await _lock_import(session, user_id, import_id, household_id)
    _open_for_review(row)
    if "retailer" in body.model_fields_set:
        row.retailer = body.retailer
    if "purchased_on" in body.model_fields_set:
        row.purchased_on = body.purchased_on
    row.version += 1
    row.updated_at = utcnow()
    await session.flush()
    return await view(session, row.id, user_id)


async def update_line(
    session: AsyncSession,
    *,
    household_id: uuid.UUID,
    user_id: uuid.UUID,
    import_id: uuid.UUID,
    line_id: uuid.UUID,
    body: s.LinePatch,
) -> s.ReceiptOut:
    row = await _lock_import(session, user_id, import_id, household_id)
    _open_for_review(row)
    line = (
        await session.execute(
            select(ReceiptLine)
            .where(ReceiptLine.id == line_id, ReceiptLine.receipt_import_id == row.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if line is None:
        raise not_found("Receipt line")
    fields = body.model_fields_set
    edited = bool(fields & {"ingredient_id", "quantity", "unit"})
    if "ingredient_id" in fields:
        if body.ingredient_id is None:
            raise ApiError(422, "field_required", "Choose an ingredient, or reject the line")
        await _require_ingredient(session, body.ingredient_id)
        line.ingredient_id = body.ingredient_id
    if "quantity" in fields:
        line.quantity = body.quantity
    if "unit" in fields:
        line.unit = body.unit
    if body.status == "rejected":
        line.status = "rejected"
    elif edited:
        line.status = "edited"
        line.ingredient_id = line.ingredient_id or line.proposed_ingredient_id
    elif body.status == "accepted":
        line.status = "accepted"
        line.ingredient_id = line.ingredient_id or line.proposed_ingredient_id
    if line.status in ("accepted", "edited") and line.ingredient_id is None:
        raise ApiError(422, "needs_ingredient", "Choose an ingredient for this line before accepting it")
    line.updated_at = utcnow()
    row.updated_at = utcnow()
    await session.flush()
    return await view(session, row.id, user_id)


async def add_line(
    session: AsyncSession,
    *,
    household_id: uuid.UUID,
    user_id: uuid.UUID,
    import_id: uuid.UUID,
    body: s.LineCreate,
) -> s.ReceiptOut:
    row = await _lock_import(session, user_id, import_id, household_id)
    _open_for_review(row)
    ing = await session.get(Ingredient, body.ingredient_id)
    if ing is None:
        raise ApiError(422, "unknown_ingredient", "That ingredient is not in the catalog")
    position = (
        await session.execute(
            text(
                "select coalesce(max(position), -1) + 1 from app.receipt_lines where receipt_import_id = :r"
            ),
            {"r": row.id},
        )
    ).scalar_one()
    session.add(
        ReceiptLine(
            id=uuid.uuid4(),
            receipt_import_id=row.id,
            user_id=user_id,
            position=int(position),
            raw_text=(body.label or ing.canonical_name)[:500],
            ingredient_id=ing.id,
            quantity=body.quantity,
            unit=body.unit,
            status="edited",
        )
    )
    row.updated_at = utcnow()
    await session.flush()
    return await view(session, row.id, user_id)


async def accept(
    session: AsyncSession,
    *,
    household_id: uuid.UUID,
    user_id: uuid.UUID,
    import_id: uuid.UUID,
    body: s.AcceptRequest,
    operation_key: str,
) -> s.AcceptOut:
    """Add ONLY the accepted (or edited) lines to the household pantry, as new lots.

    Lock order: membership (route, FOR SHARE) → this private import row → pantry (advisory locks,
    lots by id, household revision) inside the pantry service.
    """
    row = await _lock_import(session, user_id, import_id, household_id)
    _open_for_review(row)
    lines = list(
        (
            await session.execute(
                select(ReceiptLine)
                .where(ReceiptLine.receipt_import_id == row.id)
                .order_by(ReceiptLine.position, ReceiptLine.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )
    pending = [str(line.id) for line in lines if line.status == "proposed"]
    if pending:
        raise ApiError(
            409,
            "lines_unreviewed",
            "Accept, edit or reject every line first",
            extra={"line_ids": pending},
        )
    chosen = [line for line in lines if line.status in ("accepted", "edited")]
    purchased_on = row.purchased_on or await household_today(session, household_id)
    added: list[uuid.UUID] = []
    if chosen:
        adds = []
        for line in chosen:
            assert line.ingredient_id is not None
            adds.append(
                AddItem(
                    ingredient_id=line.ingredient_id,
                    quantity=line.quantity,
                    unit=line.unit if line.quantity is not None else None,  # type: ignore[arg-type]
                    location=body.location,
                    purchased_on=purchased_on,
                    new_lot=True,
                )
            )
        result, _ = await add_items(
            session,
            household_id=household_id,
            actor_id=user_id,
            items=adds,
            operation_key=operation_key,
            movement_kind="import",
            reason="receipt",
        )
        for line, item in zip(chosen, result.items, strict=True):
            line.pantry_lot_id = item.lot.id
            added.append(item.lot.id)
        revision = result.pantry_revision
    else:
        revision = int(
            (
                await session.execute(
                    text("select pantry_revision from app.households where id = :h"), {"h": household_id}
                )
            ).scalar_one()
        )
    row.status = "completed"
    row.accepted_at = utcnow()
    row.version += 1
    row.updated_at = utcnow()
    await session.flush()
    await emit(
        session,
        "receipt.accepted",
        {"receipt_import_id": str(row.id), "accepted_lines": len(chosen), "total_lines": len(lines)},
        user_id=user_id,
        household_id=household_id,
    )
    return s.AcceptOut(
        receipt=await view(session, row.id, user_id), pantry_revision=revision, added_lots=added
    )


async def delete_receipt(session: AsyncSession, *, user_id: uuid.UUID, import_id: uuid.UUID) -> None:
    row = (
        await session.execute(
            select(ReceiptImport).where(ReceiptImport.id == import_id, ReceiptImport.user_id == user_id)
        )
    ).scalar_one_or_none()
    if row is None:
        raise not_found("Receipt")
    if row.image_key:
        await storage.delete(get_settings().storage_private_bucket, row.image_key)
    # Pantry stock already accepted stays: it is household stock now, not receipt data.
    await session.execute(text("delete from app.receipt_imports where id = :i"), {"i": row.id})


async def image(session: AsyncSession, *, user_id: uuid.UUID, import_id: uuid.UUID) -> tuple[bytes, str]:
    row = (
        await session.execute(
            select(ReceiptImport).where(ReceiptImport.id == import_id, ReceiptImport.user_id == user_id)
        )
    ).scalar_one_or_none()
    if row is None:
        raise not_found("Receipt")
    if row.image_key is None:
        raise ApiError(410, "image_deleted", "The receipt image was deleted after 30 days")
    return await storage.get(get_settings().storage_private_bucket, row.image_key), row.content_type


# ---------------------------------------------------------------- views (RLS: uploader only)


async def view(session: AsyncSession, import_id: uuid.UUID, user_id: uuid.UUID) -> s.ReceiptOut:
    row = (
        await session.execute(
            select(ReceiptImport).where(ReceiptImport.id == import_id, ReceiptImport.user_id == user_id)
        )
    ).scalar_one_or_none()
    if row is None:
        raise not_found("Receipt")
    lines = (
        await session.execute(
            text(
                "select l.id, l.position, l.raw_text, l.confidence, l.quantity, l.unit, l.status,"
                " l.pantry_lot_id, p.id as p_id, p.canonical_name as p_name,"
                " c.id as c_id, c.canonical_name as c_name"
                " from app.receipt_lines l"
                " left join app.ingredients p on p.id = l.proposed_ingredient_id"
                " left join app.ingredients c on c.id = l.ingredient_id"
                " where l.receipt_import_id = :r order by l.position, l.id"
            ),
            {"r": row.id},
        )
    ).all()
    return s.ReceiptOut(
        id=row.id,
        status=row.status,  # type: ignore[arg-type]
        retailer=row.retailer,
        purchased_on=row.purchased_on,
        fallback_reason=row.fallback_reason,
        image_available=row.image_key is not None,
        created_at=row.created_at,
        accepted_at=row.accepted_at,
        lines=[
            s.ReceiptLineOut(
                id=r.id,
                position=r.position,
                raw_text=r.raw_text,
                proposed_ingredient=s.IngredientBrief(id=r.p_id, name=r.p_name) if r.p_id else None,
                confidence=r.confidence,
                ingredient=s.IngredientBrief(id=r.c_id, name=r.c_name) if r.c_id else None,
                quantity=r.quantity,
                unit=r.unit,
                status=r.status,
                pantry_lot_id=r.pantry_lot_id,
            )
            for r in lines
        ],
    )


async def summaries(session: AsyncSession, user_id: uuid.UUID) -> list[s.ReceiptSummary]:
    rows = (
        await session.execute(
            text(
                "select r.id, r.status, r.created_at, count(l.id) as line_count from app.receipt_imports r"
                " left join app.receipt_lines l on l.receipt_import_id = r.id"
                " where r.user_id = :u group by r.id order by r.created_at desc limit 50"
            ),
            {"u": user_id},
        )
    ).all()
    return [
        s.ReceiptSummary(id=r.id, status=r.status, line_count=r.line_count, created_at=r.created_at)
        for r in rows
    ]
