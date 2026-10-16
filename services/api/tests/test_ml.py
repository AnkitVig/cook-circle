"""Learning-to-rank pipeline: scorer parity, consent (T44), train/evaluate, shadow and promotion."""

import math
import random

import pytest

from cookcircle_api.common.switches import reset_cache
from cookcircle_api.db import worker_session
from cookcircle_api.ml import dataset as ds
from cookcircle_api.ml.predict import FEATURES, TreeModel
from cookcircle_api.ml.registry import reset_model_cache
from cookcircle_api.recommendations.data import reset_catalog_cache
from tests.conftest import User
from tests.rec_fixtures import seed_rec_catalog, stock

lgb = pytest.importorskip("lightgbm")
np = pytest.importorskip("numpy")


def test_tree_scorer_matches_lightgbm_including_missing_values() -> None:
    rng = random.Random(3)
    x = np.array([[rng.random() for _ in FEATURES] for _ in range(400)])
    x[::7, 2] = np.nan  # macro_fit unknown for some rows
    y = np.array([rng.randint(0, 3) for _ in range(400)])
    model = lgb.LGBMRanker(
        objective="lambdarank", n_estimators=30, num_leaves=7, min_child_samples=5, verbose=-1
    )
    model.fit(x, y, group=[5] * 80, feature_name=FEATURES)
    scorer = TreeModel(model.booster_.dump_model())
    expected = model.predict(x)
    for row, want in zip(x, expected, strict=True):
        assert math.isclose(scorer.predict(list(row)), float(want), rel_tol=1e-9, abs_tol=1e-9)


async def test_t44_dataset_contains_only_consenting_users_and_fails_closed(
    new_user, owner_sql, monkeypatch
) -> None:
    await seed_rec_catalog(owner_sql)
    reset_catalog_cache()
    consenting: User = await new_user()
    await consenting.put("/v1/me/consents", json={"personalization": True, "model_training": True})
    private: User = await new_user()
    await private.put("/v1/me/consents", json={"personalization": True})
    for user in (consenting, private):
        hh = (await user.get("/v1/household")).json()["id"]
        await stock(owner_sql, hh, "rx_rice", "rx_salt")
        await user.post("/v1/recommendations", json={})

    async with worker_session() as session:
        built = await ds.build_dataset(session)
    assert built.user_ids == {str(consenting.id)}

    await consenting.put("/v1/me/consents", json={"model_training": False})
    async with worker_session() as session:
        rebuilt = await ds.build_dataset(session)
    assert str(consenting.id) not in rebuilt.user_ids

    async def leaky(session, user_ids):
        return set()

    await consenting.put("/v1/me/consents", json={"model_training": True})
    monkeypatch.setattr(ds, "_consenting", leaky)
    with pytest.raises(ds.DatasetConsentError):
        async with worker_session() as session:
            await ds.build_dataset(session)


async def test_train_beats_baseline_then_shadow_and_promotion(
    new_user, owner_sql, tmp_path, monkeypatch
) -> None:
    from cookcircle_api.ml.simulate import simulate
    from cookcircle_api.ml.train import train
    from cookcircle_api.settings import get_settings

    monkeypatch.setattr(get_settings(), "model_dir", str(tmp_path / "models"))
    await seed_rec_catalog(owner_sql)
    reset_catalog_cache()
    async with worker_session() as session:
        await simulate(session, households=30, sessions_each=12, seed=5)
    async with worker_session() as session:
        dataset = await ds.build_dataset(session, out_dir=tmp_path / "datasets")
    result = train(dataset.path, dataset.version)
    assert result.metrics["ndcg5_model"] > result.metrics["ndcg5_baseline"]

    await owner_sql(
        "insert into app.ml_model_versions (id, dataset_version, status, metrics, artifact_path)"
        " values (:i, :d, 'shadow', '{}'::jsonb, :p)",
        {"i": result.model_version, "d": dataset.version, "p": str(result.artifact_path)},
    )
    reset_model_cache()
    user: User = await new_user()
    await user.put("/v1/me/consents", json={"personalization": True})
    hh = (await user.get("/v1/household")).json()["id"]
    await stock(owner_sql, hh, "rx_rice", "rx_salt", "rx_tomato", "rx_onion", "rx_dal")
    body = (await user.post("/v1/recommendations", json={})).json()
    assert body["ranking_mode"] == "personalized"  # shadow never changes what users see
    shadow = await owner_sql(
        "select count(*) from app.recommendation_impressions where session_id = :s and shadow_score is not null",
        {"s": body["session_id"]},
    )
    assert shadow[0][0] > 0

    await owner_sql(
        "update app.ml_model_versions set status = 'promoted' where id = :i", {"i": result.model_version}
    )
    await owner_sql(
        "insert into app.feature_switches (key, enabled, reason) values ('ml.ranker.enabled', true, 'test')"
        " on conflict (key) do update set enabled = true"
    )
    reset_model_cache()
    reset_cache()
    try:
        promoted = (await user.post("/v1/recommendations", json={})).json()
        assert promoted["ranking_mode"] == f"learned:{result.model_version}"
    finally:
        await owner_sql("update app.feature_switches set enabled = false where key = 'ml.ranker.enabled'")
        await owner_sql(
            "update app.ml_model_versions set status = 'retired' where id = :i", {"i": result.model_version}
        )
        reset_model_cache()
        reset_cache()
