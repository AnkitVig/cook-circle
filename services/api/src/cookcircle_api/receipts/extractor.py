"""`ReceiptExtractor.extract(asset)` (§13 typed provider boundaries, D-053).

The extractor only *proposes* line items from an image. It never decides anything: mapping to
canonical ingredients is deterministic code, and nothing becomes stock until the uploader accepts
each line (constitution I and IV). Every failure is a deterministic fallback to manual entry.

Privacy (constitution II): the prompt contains no user, household or account data. The image is
re-encoded before sending, which drops EXIF/GPS metadata, and the model is asked for grocery
line items only (no store address, card digits, loyalty IDs or names).
"""

import asyncio
import base64
import io
import json
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol

import structlog

from cookcircle_api.settings import get_settings

log = structlog.get_logger()

MAX_LINES = 80
MAX_IMAGE_SIDE = 2000
# USD per million tokens (input, output) for cost accounting only; unknown models report None.
PRICES: dict[str, tuple[Decimal, Decimal]] = {
    "claude-sonnet-5-5": (Decimal(2), Decimal(10)),
    "claude-sonnet-5": (Decimal(2), Decimal(10)),
    "claude-opus-5-5": (Decimal(4), Decimal(20)),
    "claude-haiku-4-5": (Decimal(1), Decimal(5)),
}

UNIT_MAP: dict[str, tuple[str, Decimal]] = {
    "g": ("g", Decimal(1)),
    "kg": ("g", Decimal(1000)),
    "ml": ("ml", Decimal(1)),
    "l": ("ml", Decimal(1000)),
    "pcs": ("pcs", Decimal(1)),
    "each": ("pcs", Decimal(1)),
}

SYSTEM_PROMPT = (
    "You read photos of grocery receipts and list the food and grocery products that were bought. "
    "For each purchased product line, return the line text as printed, a plain generic product name "
    "in English (for example 'chickpeas', 'baby spinach', 'whole milk'), the package quantity and "
    "unit when the receipt shows it (g, kg, ml, l, or pcs for a count), and your confidence from 0 "
    "to 1 that you read the line correctly. Leave quantity and unit null when they are not printed; "
    "never guess them. Skip everything that is not a purchased product: store name and address, "
    "dates, totals, taxes, discounts, deposits, payment and card details, loyalty or member numbers, "
    "cashier names and any other personal information."
)

OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "name": {"type": "string"},
                    "quantity": {"type": ["number", "null"]},
                    "unit": {"type": ["string", "null"]},
                    "confidence": {"type": "number"},
                },
                "required": ["text", "name", "quantity", "unit", "confidence"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class ExtractedLine:
    raw_text: str
    name: str
    quantity: Decimal | None
    unit: str | None
    confidence: Decimal | None


@dataclass(frozen=True)
class Extraction:
    provider: str
    model: str | None
    lines: list[ExtractedLine]
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: Decimal | None = None
    meta: dict[str, Any] = field(default_factory=dict)


class ExtractionUnavailable(Exception):
    """The deterministic fallback: the import becomes `needs_manual_entry`."""

    def __init__(self, reason: str, *, provider: str = "none", model: str | None = None) -> None:
        super().__init__(reason)
        self.reason, self.provider, self.model = reason, provider, model


class ReceiptExtractor(Protocol):
    provider: str
    model: str | None

    async def extract(self, image: bytes, content_type: str) -> Extraction: ...


class NullExtractor:
    """No AI configured (or switched off): always falls back to manual entry."""

    provider = "none"
    model: str | None = None

    async def extract(self, image: bytes, content_type: str) -> Extraction:
        raise ExtractionUnavailable("not_configured")


def _clean_text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def parse_items(data: Any) -> list[ExtractedLine]:
    """Validate model output in code; anything malformed is dropped, never repaired by guessing."""
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ExtractionUnavailable("invalid_output")
    lines: list[ExtractedLine] = []
    for raw in data["items"][:MAX_LINES]:
        if not isinstance(raw, dict):
            continue
        text_value = _clean_text(raw.get("text"), 500)
        name = _clean_text(raw.get("name"), 120)
        if not name:
            continue
        quantity: Decimal | None = None
        unit: str | None = None
        unit_raw = str(raw.get("unit") or "").strip().lower()
        if raw.get("quantity") is not None and unit_raw in UNIT_MAP:
            try:
                value = Decimal(str(raw["quantity"]))
            except (InvalidOperation, ValueError):
                value = Decimal(-1)
            if value.is_finite() and Decimal(0) < value <= Decimal(100000):
                unit, factor = UNIT_MAP[unit_raw]
                quantity = (value * factor).quantize(Decimal("0.001"))
        confidence: Decimal | None = None
        try:
            c = Decimal(str(raw.get("confidence")))
            if c.is_finite():
                confidence = min(Decimal(1), max(Decimal(0), c)).quantize(Decimal("0.001"))
        except (InvalidOperation, ValueError):
            confidence = None
        lines.append(ExtractedLine(text_value or name, name, quantity, unit, confidence))
    return lines


def prepare_image(image: bytes) -> bytes:
    """Decode (JPEG/PNG/WebP/HEIC), shrink and re-encode as JPEG. Drops EXIF and GPS metadata."""
    from PIL import Image
    from pillow_heif import register_heif_opener

    register_heif_opener()
    Image.MAX_IMAGE_PIXELS = 50_000_000  # decompression-bomb guard
    with Image.open(io.BytesIO(image)) as img:
        img.load()
        rgb = img.convert("RGB")
    rgb.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    out = io.BytesIO()
    rgb.save(out, format="JPEG", quality=85)
    return out.getvalue()


def cost(model: str, input_tokens: int | None, output_tokens: int | None) -> Decimal | None:
    price = PRICES.get(model)
    if price is None or input_tokens is None or output_tokens is None:
        return None
    return ((price[0] * input_tokens + price[1] * output_tokens) / Decimal(1_000_000)).quantize(
        Decimal("0.000001")
    )


class AnthropicReceiptExtractor:
    """Claude vision with a strict JSON schema output (structured outputs)."""

    provider = "anthropic"

    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        self.api_key, self.timeout = api_key, timeout
        self.model: str | None = model
        self._model = model

    async def extract(self, image: bytes, content_type: str) -> Extraction:
        import anthropic

        try:
            jpeg = await asyncio.to_thread(prepare_image, image)
        except Exception as exc:  # unreadable or unsupported image
            raise ExtractionUnavailable("unreadable_image", provider=self.provider, model=self.model) from exc
        client = anthropic.AsyncAnthropic(api_key=self.api_key, timeout=self.timeout, max_retries=1)
        try:
            response = await client.messages.create(
                model=self._model,
                max_tokens=8000,
                system=SYSTEM_PROMPT,
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": "image/jpeg",
                                    "data": base64.b64encode(jpeg).decode(),
                                },
                            },
                            {"type": "text", "text": "List the purchased product lines on this receipt."},
                        ],
                    }
                ],
            )
        except anthropic.APITimeoutError as exc:
            raise ExtractionUnavailable("timeout", provider=self.provider, model=self.model) from exc
        except anthropic.RateLimitError as exc:
            raise ExtractionUnavailable(
                "provider_rate_limited", provider=self.provider, model=self.model
            ) from exc
        except anthropic.APIStatusError as exc:
            raise ExtractionUnavailable(
                f"provider_status_{exc.status_code}", provider=self.provider, model=self.model
            ) from exc
        except anthropic.APIConnectionError as exc:
            raise ExtractionUnavailable(
                "provider_unreachable", provider=self.provider, model=self.model
            ) from exc
        finally:
            await client.close()
        usage = getattr(response, "usage", None)
        in_tok = getattr(usage, "input_tokens", None)
        out_tok = getattr(usage, "output_tokens", None)
        if response.stop_reason != "end_turn":
            # refusal, max_tokens, …: never use partial output.
            raise ExtractionUnavailable(
                f"stop_{response.stop_reason}", provider=self.provider, model=self.model
            )
        text_block = next((b.text for b in response.content if b.type == "text"), None)
        try:
            data = json.loads(text_block or "")
        except ValueError as exc:
            raise ExtractionUnavailable("invalid_output", provider=self.provider, model=self.model) from exc
        return Extraction(
            provider=self.provider,
            model=self.model,
            lines=parse_items(data),
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd=cost(self._model, in_tok, out_tok),
        )


# Test seam: tests install a fake extractor here; production picks from settings.
override: ReceiptExtractor | None = None


def get_extractor() -> ReceiptExtractor:
    if override is not None:
        return override
    settings = get_settings()
    if settings.anthropic_api_key is None:
        return NullExtractor()
    return AnthropicReceiptExtractor(
        settings.anthropic_api_key.get_secret_value(),
        settings.ai_receipt_model,
        settings.ai_receipt_timeout_seconds,
    )


async def timed_extract(
    extractor: ReceiptExtractor, image: bytes, content_type: str
) -> tuple[Extraction, int]:
    started = time.monotonic()
    result = await extractor.extract(image, content_type)
    return result, int((time.monotonic() - started) * 1000)
