"""Free-text ingredient lines -> (ingredient, amount, unit, confidence) (E13-T01, gap 10).

Deterministic: a quantity/unit grammar, then the catalog's own ingredient search (aliases
included). Confidence reflects how exactly the name matched a reviewed ingredient:

| Match | Confidence |
| --- | --- |
| Canonical name or alias, exactly | 0.95 |
| Same after singular/plural folding | 0.90 |
| The line's name ends with the ingredient's ("red onion" -> onion) | 0.80 |
| Prefix or partial word overlap | 0.60-0.70 |
| Fuzzy (trigram) only | 0.50 |

Lines below 0.8 need the author's confirmation; lines with no candidate are `unmapped` and make
the recipe's nutrition "incomplete" (T32). Amounts become Decimal; metric unit definitions only
(kg, l, oz, lb are exact factors, not ingredient densities).
"""

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.catalog.service import normalize_query, search_ingredients

CONFIRM_BELOW = Decimal("0.80")
_QUANTUM = Decimal("0.001")

UNIT_WORDS: dict[str, tuple[str, Decimal]] = {}
for _unit, _factor, _words in (
    ("g", Decimal(1), ["g", "gram", "grams", "gm", "gms", "gr"]),
    ("g", Decimal(1000), ["kg", "kgs", "kilogram", "kilograms"]),
    ("g", Decimal("28.349523125"), ["oz", "ounce", "ounces"]),
    ("g", Decimal("453.59237"), ["lb", "lbs", "pound", "pounds"]),
    ("ml", Decimal(1), ["ml", "mls", "millilitre", "millilitres", "milliliter", "milliliters"]),
    ("ml", Decimal(1000), ["l", "litre", "litres", "liter", "liters"]),
    ("tbsp", Decimal(1), ["tbsp", "tbsps", "tbs", "tablespoon", "tablespoons", "tbl"]),
    ("tsp", Decimal(1), ["tsp", "tsps", "teaspoon", "teaspoons"]),
    ("cup", Decimal(1), ["cup", "cups", "c"]),
    ("pcs", Decimal(1), ["pc", "pcs", "piece", "pieces", "whole", "clove", "cloves"]),
):
    for _w in _words:
        UNIT_WORDS[_w] = (_unit, _factor)

_UNICODE_FRACTIONS = {"½": "1/2", "⅓": "1/3", "⅔": "2/3", "¼": "1/4", "¾": "3/4", "⅛": "1/8"}
_GLUED = re.compile(r"^(\d+(?:[.,]\d+)?)([a-zA-Z]+)$")
_NUMBER = re.compile(r"^\d+(?:[.,]\d+)?$")
_FRACTION = re.compile(r"^(\d+)/(\d+)$")
_RANGE = re.compile(r"^(\d+(?:[.,]\d+)?)[-–](\d+(?:[.,]\d+)?)$")  # noqa: RUF001
_NOTE_WORDS = ("to taste", "optional", "as needed", "for garnish")


@dataclass
class ParsedLine:
    original_text: str
    name: str
    amount: Decimal | None
    unit: str | None
    preparation_note: str | None
    ingredient_id: object | None = None
    ingredient_name: str | None = None
    default_unit: str | None = None
    confidence: Decimal = Decimal(0)
    status: str = "unmapped"


def _number(token: str) -> Decimal | None:
    token = token.replace(",", ".")
    try:
        if _NUMBER.match(token):
            return Decimal(token)
        m = _FRACTION.match(token)
        if m and int(m.group(2)) != 0:
            return Decimal(m.group(1)) / Decimal(m.group(2))
        m = _RANGE.match(token)
        if m:
            return Decimal(m.group(1).replace(",", "."))  # the lower bound of "2-3"
    except InvalidOperation:
        return None
    return None


def split_line(text: str) -> ParsedLine:
    """Pure grammar: quantity, unit, name and preparation note. No I/O."""
    original = " ".join(text.split())
    work = original
    for symbol, frac in _UNICODE_FRACTIONS.items():
        work = work.replace(symbol, f" {frac}")
    work = re.sub(r"\(.*?\)", " ", work)
    tokens = work.split()
    amount: Decimal | None = None
    unit: str | None = None
    factor = Decimal(1)
    i = 0
    if tokens:
        glued = _GLUED.match(tokens[0])
        if glued and glued.group(2).lower() in UNIT_WORDS:
            tokens = [glued.group(1), glued.group(2), *tokens[1:]]
    if tokens and (n := _number(tokens[0])) is not None:
        amount, i = n, 1
        if i < len(tokens) and (part := _FRACTION.match(tokens[i])) and int(part.group(2)) != 0:
            amount += Decimal(part.group(1)) / Decimal(part.group(2))
            i += 1
    if i < len(tokens):
        word = tokens[i].lower().rstrip(".")
        if word in UNIT_WORDS and not (word == "c" and amount is None):
            unit, factor = UNIT_WORDS[word]
            i += 1
    rest = " ".join(tokens[i:])
    rest = re.sub(r"^of\s+", "", rest, flags=re.IGNORECASE)
    name, _, note = rest.partition(",")
    notes = [note.strip()] if note.strip() else []
    lowered = name.lower()
    for phrase in _NOTE_WORDS:
        if phrase in lowered:
            lowered = lowered.replace(phrase, " ")
            notes.append(phrase)
    name = " ".join(lowered.split())
    if amount is not None:
        amount = (amount * factor).quantize(_QUANTUM)
        if amount <= 0:
            amount = None
        if unit is None and amount is not None:
            unit = "pcs"
    return ParsedLine(
        original_text=original[:200],
        name=name,
        amount=amount,
        unit=unit,
        preparation_note="; ".join(notes) or None,
    )


def _singular(word: str) -> str:
    for suffix, repl in (("ies", "y"), ("oes", "o"), ("es", "e"), ("s", "")):
        if word.endswith(suffix) and len(word) > len(suffix) + 2:
            return word[: -len(suffix)] + repl
    return word


def _fold(text: str) -> str:
    return " ".join(_singular(w) for w in normalize_query(text).split())


def score(query: str, names: list[str]) -> Decimal:
    q = normalize_query(query)
    if not q:
        return Decimal(0)
    cands = [normalize_query(n) for n in names if n]
    if q in cands:
        return Decimal("0.95")
    fq = _fold(q)
    folded = [_fold(c) for c in cands]
    if fq in folded:
        return Decimal("0.90")
    if any(fq.endswith(" " + c) for c in folded):
        return Decimal("0.80")
    if any(c.startswith(fq) or fq.startswith(c) for c in folded):
        return Decimal("0.70")
    if any(set(fq.split()) & set(c.split()) for c in folded):
        return Decimal("0.60")
    return Decimal("0.50")


async def parse_line(session: AsyncSession, text: str) -> ParsedLine:
    line = split_line(text)
    if not line.name:
        return line
    hits = await search_ingredients(session, line.name, None, None, limit=5)
    if not hits and _fold(line.name) != line.name:
        hits = await search_ingredients(session, _fold(line.name), None, None, limit=5)
    if not hits:
        return line
    best = max(hits, key=lambda h: score(line.name, [h.name, *h.aliases]))
    conf = score(line.name, [best.name, *best.aliases])
    line.ingredient_id = best.id
    line.ingredient_name = best.name
    line.default_unit = best.default_unit
    line.confidence = conf
    line.status = "auto" if conf >= CONFIRM_BELOW else "needs_confirmation"
    if line.unit is None and line.amount is not None:
        line.unit = best.default_unit
    return line
