"""Expo push with receipt-based token cleanup (gap 18). Never includes nutrition text (§16)."""

from typing import Any

import httpx
import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.settings import get_settings

log = structlog.get_logger()
EXPO_SEND = "https://exp.host/--/api/v2/push/send"


async def send_to_user(
    session: AsyncSession, user_id: str, title: str, body: str, data: dict[str, Any]
) -> int:
    tokens = (
        (
            await session.execute(
                text("select token from app.device_tokens where user_id = :u and disabled_at is null"),
                {"u": user_id},
            )
        )
        .scalars()
        .all()
    )
    if not tokens:
        return 0
    headers = {"Content-Type": "application/json"}
    token = get_settings().expo_access_token
    if token is not None:
        headers["Authorization"] = f"Bearer {token.get_secret_value()}"
    messages = [{"to": t, "title": title, "body": body, "data": data, "sound": "default"} for t in tokens]
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(EXPO_SEND, json=messages, headers=headers)
            response.raise_for_status()
            tickets = response.json().get("data", [])
    except httpx.HTTPError as exc:
        log.warning("push.failed", error=type(exc).__name__)
        return 0
    for t, ticket in zip(tokens, tickets, strict=False):
        if (
            ticket.get("status") == "error"
            and ticket.get("details", {}).get("error") == "DeviceNotRegistered"
        ):
            await session.execute(
                text("update app.device_tokens set disabled_at = now() where token = :t"), {"t": t}
            )
    return len(tokens)
