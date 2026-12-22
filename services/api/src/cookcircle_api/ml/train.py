"""Train and evaluate a LightGBM LambdaRank model (E16-T03/T04, D-051).

Split by household (no household appears in both train and test) to limit leakage, report
NDCG@5 for the model and for the logged baseline ranking on the same test sessions, and write
the model as a JSON tree dump for the dependency-free scorer. Requires the `ml` dependency group.
"""

import json
import math
import random
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cookcircle_api.ml.predict import FEATURES, TreeModel
from cookcircle_api.settings import get_settings


@dataclass
class TrainResult:
    model_version: str
    artifact_path: Path
    metrics: dict[str, Any]


def ndcg_at_k(labels_in_order: list[int], k: int = 5) -> float:
    def dcg(labels: list[int]) -> float:
        return float(sum((2**rel - 1) / math.log2(i + 2) for i, rel in enumerate(labels[:k])))

    ideal = dcg(sorted(labels_in_order, reverse=True))
    return float(dcg(labels_in_order) / ideal) if ideal > 0 else 0.0


def _groups(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        out[r["group"]].append(r)
    return out


def _mean_ndcg(groups: dict[str, list[dict[str, Any]]], scorer: Callable[[dict[str, Any]], float]) -> float:
    values = []
    for items in groups.values():
        if not any(i["label"] for i in items):
            continue
        ordered = sorted(items, key=scorer, reverse=True)
        values.append(ndcg_at_k([i["label"] for i in ordered]))
    return sum(values) / len(values) if values else 0.0


def train(dataset_path: Path, dataset_version: str, *, seed: int = 7) -> TrainResult:
    import lightgbm as lgb  # optional dependency, only for training
    import numpy as np

    rows = [json.loads(line) for line in dataset_path.read_text().splitlines() if line]
    households = sorted({r["household"] for r in rows})
    random.Random(seed).shuffle(households)  # noqa: S311 - deterministic split, not security
    test_households = set(households[: max(1, len(households) // 5)])
    train_rows = [r for r in rows if r["household"] not in test_households]
    test_rows = [r for r in rows if r["household"] in test_households]
    if not train_rows or not test_rows:
        raise ValueError("not enough households to split train/test")

    def matrix(part: list[dict[str, Any]]) -> tuple[Any, Any, list[int]]:
        groups = _groups(part)
        order = [r for g in groups.values() for r in g]
        x = np.array([r["x"] for r in order], dtype=float)
        y = np.array([r["label"] for r in order], dtype=int)
        return x, y, [len(g) for g in groups.values()]

    x_train, y_train, g_train = matrix(train_rows)
    model = lgb.LGBMRanker(
        objective="lambdarank",
        n_estimators=150,
        learning_rate=0.05,
        num_leaves=15,
        min_child_samples=20,
        random_state=seed,
        verbose=-1,
    )
    model.fit(x_train, y_train, group=g_train, feature_name=FEATURES)

    dump = model.booster_.dump_model()
    version = f"m-{dataset_version.removeprefix('ds-')}-{seed}"
    out_dir = Path(get_settings().model_dir) / version
    out_dir.mkdir(parents=True, exist_ok=True)
    artifact = out_dir / "model.json"
    artifact.write_text(json.dumps(dump))

    scorer = TreeModel(dump)
    test_groups = _groups(test_rows)
    metrics: dict[str, Any] = {
        "train_rows": len(train_rows),
        "test_rows": len(test_rows),
        "test_households": len(test_households),
        "ndcg5_model": round(_mean_ndcg(test_groups, lambda r: scorer.predict(r["x"])), 4),
        "ndcg5_baseline": round(_mean_ndcg(test_groups, lambda r: r["baseline_score"]), 4),
        "feature_importance": dict(
            zip(FEATURES, (int(v) for v in model.booster_.feature_importance()), strict=True)
        ),
    }
    metrics["lift"] = round(float(metrics["ndcg5_model"]) - float(metrics["ndcg5_baseline"]), 4)
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2))
    return TrainResult(model_version=version, artifact_path=artifact, metrics=metrics)
