"""Dependency-free scorer for LightGBM models exported with `Booster.dump_model()`.

The API serves the learned ranker in-process without importing LightGBM (gap 19 step 5).
"""

import json
import math
from pathlib import Path
from typing import Any

FEATURES = [
    "pantry",
    "use_soon",
    "macro_fit",
    "taste",
    "time",
    "context",
    "quality",
    "novelty",
    "repeat_penalty",
    "fatigue",
    "spice_penalty",
    "missing_count",
    "check_count",
    "source_strength",
    "base",
]


def vectorize(features: dict[str, Any]) -> list[float]:
    out = []
    for name in FEATURES:
        value = features.get(name)
        out.append(float("nan") if value is None else float(value))
    return out


class TreeModel:
    def __init__(self, dump: dict[str, Any]) -> None:
        self.trees = [t["tree_structure"] for t in dump["tree_info"]]
        self.feature_names: list[str] = dump["feature_names"]

    @classmethod
    def load(cls, path: str | Path) -> "TreeModel":
        return cls(json.loads(Path(path).read_text()))

    @staticmethod
    def _go_left(node: dict[str, Any], value: float) -> bool:
        missing = node.get("missing_type", "None")
        is_nan = math.isnan(value)
        if missing == "NaN" and is_nan:
            return bool(node["default_left"])
        if missing == "Zero" and (is_nan or value == 0.0):
            return bool(node["default_left"])
        if is_nan:
            value = 0.0
        if node.get("decision_type", "<=") == "<=":
            return value <= float(node["threshold"])
        raise ValueError("categorical splits are not used by this model")

    def predict(self, vector: list[float]) -> float:
        total = 0.0
        for tree in self.trees:
            node = tree
            while "leaf_value" not in node:
                value = vector[node["split_feature"]]
                node = node["left_child"] if self._go_left(node, value) else node["right_child"]
            total += float(node["leaf_value"])
        return total
