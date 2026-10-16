"""Regenerate the synthetic CNF fixture: `uv run python tests/fixtures/cnf/make_fixture.py`.

SYNTHETIC TEST FIXTURE. The file layout (names, headers, Windows-1252 encoding) follows the
Canadian Nutrient File 2015 CSV release so the real importer can read it, but every value is
made up for tests. Do not use these numbers as nutrition data.
"""

import csv
import io
from pathlib import Path

HERE = Path(__file__).parent

# FoodID, English, French (with accents to exercise cp1252 decoding)
FOODS = [
    ("900001", "Peas, pigeon (red gram), raw", "Pois cajan, cru"),
    ("900002", "Onion, raw", "Oignon, cru"),
    ("900003", "Tomato, red, ripe, raw, year round average", "Tomate rouge, mûre, crue"),
    ("900004", "Garlic, raw", "Ail, cru"),
    ("900005", "Spices, cumin seed", "Épices, graines de cumin"),
    ("900006", "Spices, turmeric, ground", "Épices, curcuma, moulu"),
    ("900007", "Butter oil, anhydrous", "Huile de beurre, anhydre"),
    ("900008", "Salt, table", "Sel de table"),
    ("900009", "Grains, rice, white, long-grain, regular, dry", "Riz blanc, à grain long, sec"),
    ("900010", "Peas, split, boiled", "Pois cassés, bouillis"),
    ("900011", "Cheese souffle", "Soufflé au fromage"),
]

# NutrientID order: kcal 208, protein 203, carb 205, fat 204, fibre 291, sugars 269,
# sat fat 606, sodium 307. None = no row (missing). "AZ" = assumed zero (source 12).
# "" = a row with a blank value (must stay missing).
IDS = ["208", "203", "205", "204", "291", "269", "606", "307"]
VALUES: dict[str, list[object]] = {
    "900001": [340, 22, 62, 1.5, 15, 3, 0.3, 17],
    "900002": [40, 1.1, 9.3, 0.1, 1.7, 4.2, 0.04, 4],
    "900003": [18, 0.9, 3.9, 0.2, 1.2, 2.6, 0.03, 5],
    "900004": [150, 6.4, 33, 0.5, 2.1, 1, 0.09, 17],
    "900005": [375, 18, 44, 22, 10.5, 2.3, 1.5, 168],
    "900006": [312, 9.7, 67, 3.3, 22.7, 3.2, 1.8, 27],
    "900007": [876, 0.3, 0, 99.5, None, 0, 62, 2],
    "900008": ["AZ", "AZ", "AZ", "AZ", "AZ", "AZ", "AZ", 38758],
    "900009": [365, 7.1, 80, 0.7, 1.3, 0.1, 0.18, 5],
    "900010": [118, 8.3, 21, 0.4, 8.3, "", 0.05, 2],
    "900011": [200, 10, 6, 15, None, None, None, None],
}


def _write(name: str, header: list[str], rows: list[list[object]]) -> None:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows(rows)
    (HERE / name).write_bytes(buf.getvalue().encode("cp1252"))


def main() -> None:
    _write(
        "FOOD NAME.csv",
        [
            "FoodID",
            "FoodCode",
            "FoodGroupID",
            "FoodSourceID",
            "FoodDescription",
            "FoodDescriptionF",
            "FoodDateOfEntry",
            "FoodDateOfPublication",
            "CountryCode",
            "ScientificName",
        ],
        [[fid, fid, 99, 0, en, fr, "2015-01-01", "", "", ""] for fid, en, fr in FOODS],
    )
    amounts: list[list[object]] = []
    for fid, values in VALUES.items():
        for nid, value in zip(IDS, values, strict=True):
            if value is None:
                continue
            if value == "AZ":
                amounts.append([fid, nid, 0, 0, 0, 12, "2015-01-01"])
            else:
                amounts.append([fid, nid, value, 0, 0, 3, "2015-01-01"])
        amounts.append([fid, "268", 999, 0, 0, 3, "2015-01-01"])  # kJ: not in the code map
    _write(
        "NUTRIENT AMOUNT.csv",
        [
            "FoodID",
            "NutrientID",
            "NutrientValue",
            "StandardError",
            "NumberofObservations",
            "NutrientSourceID",
            "NutrientDateOfEntry",
        ],
        amounts,
    )
    _write(
        "NUTRIENT NAME.csv",
        [
            "NutrientID",
            "NutrientCode",
            "NutrientSymbol",
            "NutrientUnit",
            "NutrientName",
            "NutrientNameF",
            "Tagname",
            "NutrientDecimals",
        ],
        [
            ["203", "203", "PROT", "g", "PROTEIN", "PROTÉINES", "PROCNT", 2],
            [
                "208",
                "208",
                "KCAL",
                "kCal",
                "ENERGY (KILOCALORIES)",
                "ÉNERGIE (KILOCALORIES)",
                "ENERC_KCAL",
                0,
            ],
        ],
    )
    _write(
        "NUTRIENT SOURCE.csv",
        ["NutrientSourceID", "NutrientSourceCode", "NutrientSourceDescription", "NutrientSourc DescriptionF"],
        [
            ["3", "3", "Synthetic fixture value", "Valeur fictive"],
            ["12", "12", "Nutrient value is an assumed zero", "Nutriment estimé à zéro"],
        ],
    )
    _write(
        "MEASURE NAME.csv",
        ["MeasureID", "MeasureDescription", "MeasureDescriptionF", "", ""],
        [["341", "1 tsp", "1 c. à thé", "", ""]],
    )
    _write(
        "CONVERSION FACTOR.csv",
        ["FoodID", "MeasureID", "ConversionFactorValue", "ConvFactorDateOfEntry"],
        [["900005", "341", "0.02100", "2015-01-01"]],
    )
    _write(
        "REFUSE AMOUNT.csv",
        ["FoodID", "RefuseID", "RefuseAmount", "RefuseDateOfEntry"],
        [["900002", "750", "10", "2015-01-01"]],
    )


if __name__ == "__main__":
    main()
