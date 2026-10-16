"""Object storage adapter (D-091).

Uses Supabase Storage's HTTP API when a server secret key is configured (local Supabase or the
hosted project); otherwise falls back to a private local directory so development works offline.
An S3 adapter can implement the same three functions for AWS later.
"""

import asyncio
from pathlib import Path

import httpx

from cookcircle_api.settings import get_settings


def _local_root() -> Path:
    root = Path(get_settings().model_dir).parent / "storage"
    root.mkdir(parents=True, exist_ok=True)
    return root


async def put(bucket: str, key: str, data: bytes, content_type: str) -> None:
    settings = get_settings()
    if settings.supabase_secret_key is None:
        path = _local_root() / bucket / key
        path.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(path.write_bytes, data)
        return
    secret = settings.supabase_secret_key.get_secret_value()
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            f"{settings.supabase_url}/storage/v1/object/{bucket}/{key}",
            content=data,
            headers={
                "Authorization": f"Bearer {secret}",
                "apikey": secret,
                "Content-Type": content_type,
                "x-upsert": "true",
            },
        )
        response.raise_for_status()


async def get(bucket: str, key: str) -> bytes:
    settings = get_settings()
    if settings.supabase_secret_key is None:
        return await asyncio.to_thread((_local_root() / bucket / key).read_bytes)
    secret = settings.supabase_secret_key.get_secret_value()
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            f"{settings.supabase_url}/storage/v1/object/{bucket}/{key}",
            headers={"Authorization": f"Bearer {secret}", "apikey": secret},
        )
        response.raise_for_status()
        return response.content


async def delete(bucket: str, key: str) -> None:
    settings = get_settings()
    if settings.supabase_secret_key is None:
        path = _local_root() / bucket / key
        if path.exists():
            await asyncio.to_thread(path.unlink)
        return
    secret = settings.supabase_secret_key.get_secret_value()
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.request(
            "DELETE",
            f"{settings.supabase_url}/storage/v1/object/{bucket}",
            json={"prefixes": [key]},
            headers={"Authorization": f"Bearer {secret}", "apikey": secret},
        )
        if response.status_code not in (200, 404):
            response.raise_for_status()


def public_url(bucket: str, key: str) -> str | None:
    """URL of an object in a public bucket, or None when only the API can serve it.

    Supabase serves public buckets at `/storage/v1/object/public/{bucket}/{key}` (a CDN sits in
    front in production). The local directory fallback has no public endpoint, so callers route
    through the API instead.
    """
    settings = get_settings()
    if settings.supabase_secret_key is None:
        return None
    return f"{settings.supabase_url}/storage/v1/object/public/{bucket}/{key}"
