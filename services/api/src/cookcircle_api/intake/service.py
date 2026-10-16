"""Private intake maths (FR-09, Part 1d, T49). Pure functions; Decimal only; missing stays None."""

import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

CORE = ("energy_kcal", "protein_g", "carb_g", "fat_g")
MANUAL_FIELDS = {"kcal": "energy_kcal", "protein_g": "protein_g", "carb_g": "carb_g", "fat_g": "fat_g"}


def zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def local_date_for(consumed_at: datetime, time_zone: str) -> date:
    """The diary day in the user's zone at the time of eating (§16); travel never moves old entries."""
    return consumed_at.astimezone(zone(time_zone)).date()


def _value(entry: Any) -> Decimal | None:
    if not isinstance(entry, dict) or entry.get("value") is None:
        return None
    try:
        return Decimal(str(entry["value"]))
    except InvalidOperation:
        return None


def _status(nutrients: dict[str, dict[str, str] | None]) -> str:
    known = [code for code in CORE if nutrients.get(code) is not None]
    if len(known) == len(CORE):
        return "complete"
    return "partial" if known else "unknown"


def portion_snapshot(
    cook_snapshot: dict[str, Any] | None,
    portions: Decimal,
    *,
    cook_event_id: uuid.UUID,
    recipe_version_id: uuid.UUID,
) -> dict[str, Any]:
    """Per-serving batch snapshot times portions. Exact Decimal products; rounding is for display only."""
    source = (cook_snapshot or {}).get("nutrients") or {}
    codes = list(CORE) + sorted(code for code in source if code not in CORE)
    nutrients: dict[str, dict[str, str] | None] = {}
    for code in codes:
        value = _value(source.get(code))
        nutrients[code] = None if value is None else {"value": str(value * portions)}
    return {
        "basis": "logged_portion",
        "portions": str(portions),
        "status": _status(nutrients),
        "nutrients": nutrients,
        "missing": [code for code, v in nutrients.items() if v is None],
        "derived_from": {
            "kind": "cook_event",
            "cook_event_id": str(cook_event_id),
            "recipe_version_id": str(recipe_version_id),
            "snapshot_basis": (cook_snapshot or {}).get("basis"),
        },
        "assumptions": list((cook_snapshot or {}).get("assumptions") or []),
        "sources": list((cook_snapshot or {}).get("sources") or []),
    }


def manual_snapshot(values: dict[str, Decimal | None]) -> dict[str, Any]:
    """User-entered values; anything not entered is null, never 0."""
    nutrients: dict[str, dict[str, str] | None] = {
        MANUAL_FIELDS[field]: (None if values.get(field) is None else {"value": str(values[field])})
        for field in MANUAL_FIELDS
    }
    return {
        "basis": "manual_entry",
        "status": _status(nutrients),
        "nutrients": nutrients,
        "missing": [code for code, v in nutrients.items() if v is None],
        "sources": [{"provider": "user", "version": None}],
    }


def manual_values(snapshot: dict[str, Any]) -> dict[str, Decimal | None]:
    nutrients = snapshot.get("nutrients") or {}
    return {field: _value(nutrients.get(code)) for field, code in MANUAL_FIELDS.items()}


def day_totals(snapshots: list[dict[str, Any]]) -> dict[str, tuple[Decimal | None, int, int]]:
    """Per core nutrient: (sum of known values, entries with it, entries missing it) — T49."""
    out: dict[str, tuple[Decimal | None, int, int]] = {}
    for code in CORE:
        total, known, missing = Decimal(0), 0, 0
        for snapshot in snapshots:
            value = _value((snapshot.get("nutrients") or {}).get(code))
            if value is None:
                missing += 1
            else:
                total += value
                known += 1
        out[code] = (total if known or not missing else None, known, missing)
    return out
