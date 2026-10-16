"""Storage layout and URL rules for media assets (D-131).

Buckets:
- quarantine: original upload at the asset's `storage_key` (`quarantine/{user}/{uuid}`); never served.
- private: WebP variants at `{owner}/{asset}/{size}.webp`; served only through the API after RLS.
- public: variants of published assets at `{asset}/{size}.webp` (no user id in public paths).
- restricted: CSAM evidence at `evidence/{asset}/...`; never served by any endpoint.
"""

import uuid
from typing import Any

from cookcircle_api.catalog.models import MediaAsset
from cookcircle_api.settings import get_settings
from cookcircle_api.storage import public_url

PURPOSES = ("avatar", "post", "recipe", "receipt", "chat")
PUBLISHABLE_PURPOSES = frozenset({"avatar", "post", "recipe"})
PRIVATE_PURPOSES = frozenset({"receipt", "chat"})  # owner-only, even for staff (D-134)
SERVABLE_STATES = frozenset({"clean", "published"})


def quarantine_key(user_id: uuid.UUID, object_id: uuid.UUID) -> str:
    return f"quarantine/{user_id}/{object_id}"


def private_key(owner: uuid.UUID | None, asset_id: uuid.UUID, label: int) -> str:
    return f"{owner or 'catalog'}/{asset_id}/{label}.webp"


def public_key(asset_id: uuid.UUID, label: int) -> str:
    return f"{asset_id}/{label}.webp"


def evidence_prefix(asset_id: uuid.UUID) -> str:
    return f"evidence/{asset_id}"


def is_public(asset: MediaAsset) -> bool:
    return asset.scan_state == "published" and asset.visibility == "public"


def variant_urls(asset: MediaAsset, *, private_access: bool) -> list[dict[str, Any]]:
    """Variant descriptors with URLs the caller may use. Pending/blocked/failed: none (T34)."""
    if asset.scan_state not in SERVABLE_STATES:
        return []
    settings = get_settings()
    base = settings.public_base_url.rstrip("/")
    out: list[dict[str, Any]] = []
    for label, meta in sorted(asset.variants.get("sizes", {}).items(), key=lambda kv: int(kv[0])):
        size = int(label)
        if is_public(asset):
            url = public_url(settings.storage_public_bucket, public_key(asset.id, size)) or (
                f"{base}/v1/media/public/{asset.id}/{size}"
            )
        elif private_access:
            url = f"{base}/v1/media/{asset.id}/variants/{size}"
        else:
            continue
        out.append({"size": size, "width": meta["width"], "height": meta["height"], "url": url})
    return out
