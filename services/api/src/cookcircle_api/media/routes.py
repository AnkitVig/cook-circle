"""Media endpoints (E14-T01, gap 12, T34, T35).

Nothing here ever serves the quarantine or restricted buckets. Private variants stream only after
the RLS-scoped row read succeeds; the public route serves only rows RLS shows to anonymous callers
(`published` and `public`), so a pending or blocked asset is never publicly fetchable (T34).
"""

import uuid
from datetime import timedelta

import httpx
from fastapi import APIRouter, Request, Response
from sqlalchemy import select

from cookcircle_api import storage
from cookcircle_api.auth.deps import CtxDep, PublicSession
from cookcircle_api.catalog.models import MediaAsset
from cookcircle_api.common.errors import ApiError, not_found
from cookcircle_api.common.ops import enqueue, utcnow
from cookcircle_api.common.ratelimit import enforce
from cookcircle_api.media import imaging
from cookcircle_api.media import schemas as s
from cookcircle_api.media.service import (
    PRIVATE_PURPOSES,
    SERVABLE_STATES,
    is_public,
    private_key,
    public_key,
    quarantine_key,
    variant_urls,
)
from cookcircle_api.settings import get_settings

router = APIRouter(prefix="/v1/media", tags=["media"])


def _too_large(limit: int) -> ApiError:
    return ApiError(413, "media_too_large", "This file is too large", f"The limit is {limit} bytes")


def _media_out(asset: MediaAsset) -> s.MediaOut:
    return s.MediaOut(
        id=asset.id,
        purpose=asset.purpose,
        content_type=asset.content_type,
        scan_state=asset.scan_state,
        visibility=asset.visibility,
        width=asset.width,
        height=asset.height,
        created_at=asset.created_at,
        # A visible non-public row means the caller is its owner or staff (media_read policy).
        variants=[s.VariantOut(**v) for v in variant_urls(asset, private_access=True)],
    )


async def _visible(ctx: CtxDep, media_id: uuid.UUID) -> MediaAsset:
    asset = (
        await ctx.session.execute(select(MediaAsset).where(MediaAsset.id == media_id))
    ).scalar_one_or_none()
    if asset is None:
        raise not_found("Media")
    # RLS lets aal2 editors/trust_safety see every row; receipts and chat images stay owner-only
    # here (personal data, §14) until moderation tooling (E14-T04) defines a narrower staff path.
    if asset.owner_user_id != ctx.user_id and not is_public(asset) and asset.purpose in PRIVATE_PURPOSES:
        raise not_found("Media")
    return asset


async def _read_object(bucket: str, key: str) -> bytes:
    try:
        return await storage.get(bucket, key)
    except FileNotFoundError as exc:
        raise not_found("Media") from exc
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (400, 404):
            raise not_found("Media") from exc
        raise


@router.post("/uploads", operation_id="createMediaUpload", status_code=201)
async def create_upload(ctx: CtxDep, body: s.UploadRequest) -> s.UploadCreated:
    settings = get_settings()
    await enforce(ctx.session, "media.upload", str(ctx.user_id))
    if body.content_type not in imaging.ALLOWED_TYPES:
        raise ApiError(
            415,
            "unsupported_media_type",
            "Use a JPEG, PNG, HEIC or WebP image",
            ", ".join(imaging.ALLOWED_TYPES),
        )
    if body.byte_size > settings.media_max_bytes:
        raise _too_large(settings.media_max_bytes)
    expires_at = utcnow() + timedelta(seconds=settings.media_upload_ttl_seconds)
    asset = MediaAsset(
        id=uuid.uuid4(),
        owner_user_id=ctx.user_id,
        purpose=body.purpose,
        storage_key=quarantine_key(ctx.user_id, uuid.uuid4()),
        content_type=body.content_type,
        byte_size=body.byte_size,
        variants={},
        visibility="private",
        scan_state="pending",
        retention_until=expires_at,
    )
    ctx.session.add(asset)
    await ctx.session.flush()
    base = settings.public_base_url.rstrip("/")
    return s.UploadCreated(
        id=asset.id,
        scan_state=asset.scan_state,
        max_bytes=settings.media_max_bytes,
        upload=s.UploadTarget(
            url=f"{base}/v1/media/uploads/{asset.id}",
            headers={"Content-Type": body.content_type},
            auth="bearer",
            expires_at=expires_at,
        ),
    )


@router.put("/uploads/{media_id}", operation_id="putMediaUpload", status_code=202)
async def put_upload(ctx: CtxDep, media_id: uuid.UUID, request: Request) -> s.UploadAccepted:
    """Local upload target: the owner sends the raw bytes; the type is sniffed, not trusted."""
    settings = get_settings()
    asset = await _visible(ctx, media_id)
    if asset.owner_user_id != ctx.user_id:
        raise not_found("Media")
    if asset.scan_state != "pending" or asset.variants:
        raise ApiError(409, "upload_closed", "This upload has already been received")
    if asset.retention_until is not None and asset.retention_until < utcnow():
        raise ApiError(410, "upload_expired", "This upload link has expired; start a new upload")

    limit = min(settings.media_max_bytes, asset.byte_size or settings.media_max_bytes)
    chunks: list[bytes] = []
    received = 0
    async for chunk in request.stream():
        received += len(chunk)
        if received > limit:
            raise _too_large(limit)
        chunks.append(chunk)
    data = b"".join(chunks)
    if len(data) != asset.byte_size:
        raise ApiError(422, "size_mismatch", "The file size doesn't match the upload request")
    if imaging.sniff(data) != asset.content_type:
        raise ApiError(415, "content_mismatch", "The file isn't the image type declared for this upload")

    await storage.put(settings.storage_quarantine_bucket, asset.storage_key, data, asset.content_type)
    await enqueue(
        ctx.session, "media.process", {"asset_id": str(asset.id)}, dedupe_key=f"media.process:{asset.id}"
    )
    return s.UploadAccepted(id=asset.id, scan_state=asset.scan_state)


@router.get("/public/{media_id}/{size}", operation_id="getPublicMediaVariant", tags=["media"])
async def get_public_variant(session: PublicSession, media_id: uuid.UUID, size: int) -> Response:
    """Public variant bytes for local setups without a CDN. Only published, public assets."""
    asset = (await session.execute(select(MediaAsset).where(MediaAsset.id == media_id))).scalar_one_or_none()
    if asset is None or not is_public(asset) or str(size) not in asset.variants.get("sizes", {}):
        raise not_found("Media")
    data = await _read_object(get_settings().storage_public_bucket, public_key(asset.id, size))
    return Response(content=data, media_type="image/webp", headers={"Cache-Control": "public, max-age=300"})


@router.get("/{media_id}", operation_id="getMedia")
async def get_media(ctx: CtxDep, media_id: uuid.UUID) -> s.MediaOut:
    return _media_out(await _visible(ctx, media_id))


@router.get("/{media_id}/variants/{size}", operation_id="getMediaVariant")
async def get_variant(ctx: CtxDep, media_id: uuid.UUID, size: int) -> Response:
    """Private variant bytes for the owner or staff, after the RLS row check."""
    asset = await _visible(ctx, media_id)
    if asset.scan_state not in SERVABLE_STATES or str(size) not in asset.variants.get("sizes", {}):
        raise not_found("Media")
    data = await _read_object(
        get_settings().storage_private_bucket, private_key(asset.owner_user_id, asset.id, size)
    )
    return Response(content=data, media_type="image/webp")


@router.delete("/{media_id}", operation_id="deleteMedia", status_code=204)
async def delete_media(ctx: CtxDep, media_id: uuid.UUID) -> Response:
    settings = get_settings()
    asset = await _visible(ctx, media_id)
    if asset.owner_user_id != ctx.user_id:
        raise ApiError(403, "forbidden", "Only the owner can delete this")
    if asset.scan_state == "blocked":
        raise ApiError(409, "media_under_review", "This item is held by trust and safety")
    labels = [int(label) for label in asset.variants.get("sizes", {})]
    objects = [[settings.storage_quarantine_bucket, asset.storage_key]]
    objects += [
        [settings.storage_private_bucket, private_key(asset.owner_user_id, asset.id, n)] for n in labels
    ]
    objects += [[settings.storage_public_bucket, public_key(asset.id, n)] for n in labels]
    await ctx.session.delete(asset)
    await ctx.session.flush()
    # Objects go after the row is gone, outside this request (no storage calls in the transaction).
    await enqueue(ctx.session, "media.purge_objects", {"objects": objects})
    return Response(status_code=204)
