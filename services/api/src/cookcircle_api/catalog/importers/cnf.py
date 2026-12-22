"""Canadian Nutrient File importer (Part 1d "Import pipeline"; E03-T02; T46, T47).

Steps: stage raw rows exactly as published -> normalise per 100 g edible portion -> map
NutrientIDs to our codes through `nutrient_code_map` -> upsert `food_sources` and
`food_nutrients` under the release's `data_version`.

Rules:
- CNF values may not be modified (rescaling is allowed); we copy them, only applying the code
  map's factor (1 for every code today).
- A missing value stays absent (no row). The CNF "assumed zero" source code (NutrientSourceID
  12) is stored as 0 with `value_basis = 'assumed_zero'`, which is different from missing.
- Idempotent: every upsert only writes rows whose content differs, so re-running the same
  release changes zero rows. The run itself is logged in `food_import_runs`.
- Conversion-factor, refuse and yield files are staged but do not seed `unit_conversions` yet:
  CNF measures are per food, not per canonical ingredient, and need editorial mapping first.
"""

import csv
import hashlib
import io
import json
import re
import zipfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

# Health Canada, "Canadian Nutrient File (CNF) - 2015", CSV download (all files, zip).
CNF_URL = (
    "https://www.canada.ca/content/dam/hc-sc/migration/hc-sc/fn-an/alt_formats/zip/"
    "nutrition/fiche-nutri-data/cnf-fcen-csv.zip"
)
DEFAULT_RELEASE = "CNF-2015"
PROVIDER = "CNF"
RIGHTS_CLASS = "crown-open"
ATTRIBUTION = "Canadian Nutrient File (Health Canada), 2015"

ASSUMED_ZERO_SOURCE_IDS = frozenset({"12"})
CALCULATED_SOURCE_IDS = frozenset({"2", "4", "102", "106", "107"})
CHUNK = 5000

FOOD_FILE = "FOOD NAME.csv"
AMOUNT_FILE = "NUTRIENT AMOUNT.csv"
CONVERSION_FILE = "CONVERSION FACTOR.csv"
REFUSE_FILE = "REFUSE AMOUNT.csv"

_COOKED = re.compile(
    r"\b(cooked|boiled|baked|roasted|fried|broiled|stewed|steamed|microwaved|braised|simmered"
    r"|grilled|sauteed|toasted|prepared|poached|scrambled)\b",
    re.IGNORECASE,
)
_RAW = re.compile(r"\braw\b", re.IGNORECASE)


def classify_state(description: str) -> str:
    """'raw' unless the CNF description names a cooking method ("raw" wins when present)."""
    if _RAW.search(description):
        return "raw"
    return "cooked" if _COOKED.search(description) else "raw"


@dataclass
class CnfRelease:
    source_name: str
    sha256: str
    files: dict[str, list[dict[str, str]]]


@dataclass
class ImportCounts:
    staged_inserted: int = 0
    staged_updated: int = 0
    foods_inserted: int = 0
    foods_updated: int = 0
    nutrients_inserted: int = 0
    nutrients_updated: int = 0
    nutrients_assumed_zero: int = 0
    nutrients_blank_skipped: int = 0
    conversion_factor_rows: int = 0
    refuse_rows: int = 0
    unit_conversions_seeded: int = 0
    notes: list[str] = field(default_factory=list)

    @property
    def changed(self) -> int:
        return (
            self.staged_inserted
            + self.staged_updated
            + self.foods_inserted
            + self.foods_updated
            + self.nutrients_inserted
            + self.nutrients_updated
        )

    def as_dict(self) -> dict[str, Any]:
        return {**self.__dict__, "changed": self.changed}


# ---------------------------------------------------------------- reading files


def _decode(raw: bytes) -> str:
    """CNF 2015 CSVs are Windows-1252; accept UTF-8 fixtures too."""
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def _parse_csv(raw: bytes) -> list[dict[str, str]]:
    reader = csv.reader(io.StringIO(_decode(raw), newline=""))
    try:
        header = next(reader)
    except StopIteration:
        return []
    names = [h.strip() or f"col{i}" for i, h in enumerate(header)]
    rows = []
    for values in reader:
        if not any(v.strip() for v in values):
            continue
        rows.append({names[i]: (values[i] if i < len(values) else "") for i in range(len(names))})
    return rows


def _iter_sources(path: Path) -> Iterator[tuple[str, bytes]]:
    if path.is_dir():
        for file in sorted(path.iterdir()):
            if file.suffix.lower() == ".csv":
                yield file.name, file.read_bytes()
        return
    with zipfile.ZipFile(path) as archive:
        for info in sorted(archive.infolist(), key=lambda i: i.filename):
            name = Path(info.filename).name
            if not info.is_dir() and name.lower().endswith(".csv"):
                yield name, archive.read(info)


def read_release(path: Path) -> CnfRelease:
    if not path.exists():
        raise FileNotFoundError(path)
    digest = hashlib.sha256()
    files: dict[str, list[dict[str, str]]] = {}
    if path.is_file():
        digest.update(path.read_bytes())
    for name, raw in _iter_sources(path):
        if path.is_dir():
            digest.update(name.encode() + b"\0" + hashlib.sha256(raw).digest())
        files[name.upper()] = _parse_csv(raw)
    if FOOD_FILE.upper() not in files or AMOUNT_FILE.upper() not in files:
        raise ValueError(f"{path} is not a CNF CSV release: needs '{FOOD_FILE}' and '{AMOUNT_FILE}'")
    return CnfRelease(source_name=path.name, sha256=digest.hexdigest(), files=files)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download(dest_dir: Path, url: str = CNF_URL) -> tuple[Path, str]:
    """Download the release zip and return (path, sha256). Network only here (Part 1d step 1)."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / "cnf-fcen-csv-2015.zip"
    partial = target.with_suffix(".zip.part")
    with httpx.stream("GET", url, follow_redirects=True, timeout=120.0) as response:
        response.raise_for_status()
        with partial.open("wb") as fh:
            for chunk in response.iter_bytes():
                fh.write(chunk)
    if not zipfile.is_zipfile(partial):
        partial.unlink(missing_ok=True)
        raise ValueError(f"{url} did not return a zip archive")
    partial.replace(target)
    return target, sha256_file(target)


# ---------------------------------------------------------------- database writes


def _chunks[T](items: Sequence[T], size: int = CHUNK) -> Iterator[Sequence[T]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


async def _count(conn: AsyncConnection, sql: str, params: dict[str, Any]) -> tuple[int, int]:
    flags = (await conn.execute(text(sql), params)).scalars().all()
    inserted = sum(1 for f in flags if f)
    return inserted, len(flags) - inserted


STAGE_SQL = """
insert into staging.cnf_rows (release, file, row_no, data)
select :release, t.f, t.n, cast(t.d as jsonb)
from unnest(cast(:files as text[]), cast(:nums as int[]), cast(:datas as text[])) as t(f, n, d)
on conflict (release, file, row_no) do update set data = excluded.data
  where staging.cnf_rows.data is distinct from excluded.data
returning (xmax = 0)
"""

FOOD_SQL = """
insert into app.food_sources
  (provider, external_id, data_version, description, description_fr, food_state,
   basis_amount, basis_unit, rights_class)
select :provider, t.e, :version, t.d, nullif(t.f, ''), t.s, 100, 'g', :rights
from unnest(cast(:ext as text[]), cast(:descs as text[]), cast(:frs as text[]), cast(:states as text[]))
  as t(e, d, f, s)
on conflict (provider, external_id, data_version) do update
  set description = excluded.description, description_fr = excluded.description_fr,
      food_state = excluded.food_state
  where (app.food_sources.description, app.food_sources.description_fr, app.food_sources.food_state)
    is distinct from (excluded.description, excluded.description_fr, excluded.food_state)
returning (xmax = 0)
"""

NUTRIENT_SQL = """
insert into app.food_nutrients (food_source_id, nutrient_code, value, unit, value_basis)
select cast(t.i as uuid), t.c, cast(t.v as numeric), t.u, t.b
from unnest(cast(:ids as text[]), cast(:codes as text[]), cast(:vals as text[]),
            cast(:units as text[]), cast(:bases as text[])) as t(i, c, v, u, b)
on conflict (food_source_id, nutrient_code) do update
  set value = excluded.value, unit = excluded.unit, value_basis = excluded.value_basis
  where (app.food_nutrients.value, app.food_nutrients.unit, app.food_nutrients.value_basis)
    is distinct from (excluded.value, excluded.unit, excluded.value_basis)
returning (xmax = 0)
"""


async def _stage(conn: AsyncConnection, release: str, data: CnfRelease, counts: ImportCounts) -> None:
    rows: list[tuple[str, int, str]] = []
    for name, file_rows in sorted(data.files.items()):
        rows.extend(
            (name, n, json.dumps(r, ensure_ascii=False, sort_keys=True)) for n, r in enumerate(file_rows)
        )
    for chunk in _chunks(rows):
        ins, upd = await _count(
            conn,
            STAGE_SQL,
            {
                "release": release,
                "files": [r[0] for r in chunk],
                "nums": [r[1] for r in chunk],
                "datas": [r[2] for r in chunk],
            },
        )
        counts.staged_inserted += ins
        counts.staged_updated += upd


def _decimal(raw: str) -> Decimal | None:
    try:
        return Decimal(raw.strip()) if raw and raw.strip() else None
    except InvalidOperation:
        return None


async def import_cnf(conn: AsyncConnection, path: Path, *, release: str = DEFAULT_RELEASE) -> ImportCounts:
    """Import one CNF release in the caller's transaction. Requires the schema-owner connection."""
    data = read_release(path)
    counts = ImportCounts()
    run_id = (
        await conn.execute(
            text(
                "insert into app.food_import_runs (provider, data_version, source_name, sha256)"
                " values (:p, :v, :n, :s) returning id"
            ),
            {"p": PROVIDER, "v": release, "n": data.source_name, "s": data.sha256},
        )
    ).scalar_one()

    await _stage(conn, release, data, counts)

    foods = data.files[FOOD_FILE.upper()]
    seen: set[str] = set()
    food_rows: list[tuple[str, str, str, str]] = []
    for row in foods:
        external_id = row.get("FoodID", "").strip()
        description = row.get("FoodDescription", "").strip()
        if not external_id or not description or external_id in seen:
            continue
        seen.add(external_id)
        food_rows.append(
            (external_id, description, row.get("FoodDescriptionF", "").strip(), classify_state(description))
        )
    for chunk in _chunks(food_rows):
        ins, upd = await _count(
            conn,
            FOOD_SQL,
            {
                "provider": PROVIDER,
                "version": release,
                "rights": RIGHTS_CLASS,
                "ext": [r[0] for r in chunk],
                "descs": [r[1] for r in chunk],
                "frs": [r[2] for r in chunk],
                "states": [r[3] for r in chunk],
            },
        )
        counts.foods_inserted += ins
        counts.foods_updated += upd

    ids = {
        r.external_id: str(r.id)
        for r in (
            await conn.execute(
                text(
                    "select id, external_id from app.food_sources where provider = :p and data_version = :v"
                ),
                {"p": PROVIDER, "v": release},
            )
        ).all()
    }
    code_map = {
        r.source_nutrient_id: (r.nutrient_code, r.unit, r.factor)
        for r in (
            await conn.execute(
                text(
                    "select source_nutrient_id, nutrient_code, unit, factor"
                    " from app.nutrient_code_map where provider = :p"
                ),
                {"p": PROVIDER},
            )
        ).all()
    }

    nutrient_rows: dict[tuple[str, str], tuple[str, str, str]] = {}
    for row in data.files[AMOUNT_FILE.upper()]:
        food_id = ids.get(row.get("FoodID", "").strip())
        mapped = code_map.get(row.get("NutrientID", "").strip())
        if food_id is None or mapped is None:
            continue
        code, unit, factor = mapped
        if row.get("NutrientSourceID", "").strip() in ASSUMED_ZERO_SOURCE_IDS:
            nutrient_rows[(food_id, code)] = ("0", unit, "assumed_zero")
            counts.nutrients_assumed_zero += 1
            continue
        value = _decimal(row.get("NutrientValue", ""))
        if value is None:
            counts.nutrients_blank_skipped += 1  # missing stays missing (T47)
            continue
        basis = (
            "calculated" if row.get("NutrientSourceID", "").strip() in CALCULATED_SOURCE_IDS else "measured"
        )
        nutrient_rows[(food_id, code)] = (str(value * Decimal(factor)), unit, basis)
    flat = [(k[0], k[1], *v) for k, v in sorted(nutrient_rows.items())]
    for batch in _chunks(flat):
        ins, upd = await _count(
            conn,
            NUTRIENT_SQL,
            {
                "ids": [r[0] for r in batch],
                "codes": [r[1] for r in batch],
                "vals": [r[2] for r in batch],
                "units": [r[3] for r in batch],
                "bases": [r[4] for r in batch],
            },
        )
        counts.nutrients_inserted += ins
        counts.nutrients_updated += upd

    counts.conversion_factor_rows = len(data.files.get(CONVERSION_FILE.upper(), []))
    counts.refuse_rows = len(data.files.get(REFUSE_FILE.upper(), []))
    if counts.conversion_factor_rows or counts.refuse_rows:
        counts.notes.append(
            "Conversion-factor and refuse rows are staged only; unit_conversions need editorial mapping"
        )

    await conn.execute(
        text(
            "update app.food_import_runs set counts = cast(:c as jsonb), finished_at = now() where id = :id"
        ),
        {"c": json.dumps(counts.as_dict()), "id": run_id},
    )
    return counts
