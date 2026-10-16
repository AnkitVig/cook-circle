"""The one shared display-rounding module (Part 1d "Display rules").

Rounding proposal pending dietitian confirmation (E03-C1): energy to the nearest 5 kcal, macros
to the nearest 1 g (0.1 g below 1 g), sodium to the nearest 5 mg. Calculation always uses
unrounded values; only `display` strings are rounded.
"""

from decimal import ROUND_HALF_UP, Decimal

NUTRIENT_CODES: tuple[str, ...] = (
    "energy_kcal",
    "protein_g",
    "carb_g",
    "fat_g",
    "fibre_g",
    "sugars_g",
    "sat_fat_g",
    "sodium_mg",
)
CORE_CODES: tuple[str, ...] = ("energy_kcal", "protein_g", "carb_g", "fat_g")
UNITS: dict[str, str] = {
    "energy_kcal": "kcal",
    "protein_g": "g",
    "carb_g": "g",
    "fat_g": "g",
    "fibre_g": "g",
    "sugars_g": "g",
    "sat_fat_g": "g",
    "sodium_mg": "mg",
}

VALUE_QUANTUM = Decimal("0.01")
_FIVE = Decimal(5)
_ONE = Decimal(1)
_TENTH = Decimal("0.1")


def _to_step(value: Decimal, step: Decimal) -> Decimal:
    return (value / step).quantize(_ONE, rounding=ROUND_HALF_UP) * step


def _plain(value: Decimal) -> str:
    """Decimal to a plain string without exponent or trailing zeros ("510", "0.4", "0")."""
    text = format(value.normalize(), "f")
    return "0" if text in ("-0", "0.0") else text


def display(code: str, value: Decimal) -> str:
    """Round a nutrient value for display. Never used for arithmetic."""
    if code == "energy_kcal" or code == "sodium_mg":
        return _plain(_to_step(value, _FIVE))
    if value < _ONE:
        return _plain(value.quantize(_TENTH, rounding=ROUND_HALF_UP))
    return _plain(value.quantize(_ONE, rounding=ROUND_HALF_UP))


def value_string(value: Decimal) -> str:
    """The transport form of an unrounded value (decimal string, two places)."""
    return format(value.quantize(VALUE_QUANTUM, rounding=ROUND_HALF_UP), "f")
