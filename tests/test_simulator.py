import json

import pandas as pd
import pytest


@pytest.fixture(scope="module")
def models(data_dir):
    from app.simulator import fit_models

    return fit_models(use_cache=False)


def test_elasticity_within_25_percent(models, data_dir):
    truth = json.loads((data_dir / "ground_truth.json").read_text(encoding="utf-8"))["elasticity_by_category"]
    est = models.elasticity
    for cat in ["Phone", "Tablet", "Laptop", "Wearable", "Audio", "Accessory"]:
        e = est[(est["category"] == cat) & (est["channel_id"] == "OM")]["estimate"].iloc[0]
        assert abs(e / truth[cat] - 1) <= 0.25, (cat, e, truth[cat])


def test_cannibalisation_close_to_truth(models):
    r = models.rates["cross_channel_cannibalisation"]
    assert 0.15 <= r["estimate"] <= 0.35


def test_forecast_beats_seasonal_naive(models):
    assert models.backtest["wape_lgbm"] < models.backtest["wape_naive"]


def test_scenario_runs_and_is_consistent(models):
    from app.simulator import ScenarioInput, run_scenario

    start = models.last_date + pd.Timedelta(days=5)
    inp = ScenarioInput(
        "BBD", "OM", start, start + pd.Timedelta(days=2), 0.25, banana_share=1.0, fixed_cost=3000
    )
    r = run_scenario(models, inp)
    b = r.breakdown
    assert b.promo_units > b.baseline_units > 0
    assert b.promo_profit == pytest.approx(
        b.net_incremental_margin + b.halo_margin - b.discount_cost_banana - b.fixed_cost_banana
    )
    assert len(r.curve) == 31
    # Vendor funding makes the same promo better for Banana.
    inp2 = ScenarioInput(
        "BBD",
        "OM",
        start,
        start + pd.Timedelta(days=2),
        0.25,
        banana_share=0.0,
        vendor_share=1.0,
        fixed_cost=3000,
    )
    assert run_scenario(models, inp2).breakdown.promo_profit > b.promo_profit
