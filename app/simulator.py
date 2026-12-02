"""Scenario engine: combine the baseline forecast, elasticity and promo effects.

`fit_models()` trains everything once (cached on disk). `run_scenario()` answers one
"what if" question in well under a second.
"""

from __future__ import annotations

import hashlib
import pickle
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from app import config, effects, elasticity
from app.data_access import build_panel, load_tables, substitutes
from app.forecast import BaselineModel, backtest
from app.metrics import (
    HaloLine,
    ProfitBreakdown,
    PromoEconomics,
    break_even_discount,
    profit_breakdown,
)

MODEL_VERSION = "3"


@dataclass
class Models:
    tables: dict
    panel: pd.DataFrame
    baseline: BaselineModel
    elasticity: pd.DataFrame
    rates: dict
    promo_effects: pd.DataFrame
    backtest: dict = field(default_factory=dict)

    @property
    def last_date(self) -> pd.Timestamp:
        return self.panel["date"].max()


def _db_fingerprint() -> str:
    p = config.db_path()
    st = p.stat()
    return hashlib.md5(f"{p}|{st.st_size}|{st.st_mtime_ns}|{MODEL_VERSION}".encode()).hexdigest()[
        :12
    ]


def fit_models(use_cache: bool = True) -> Models:
    cache = config.cache_dir() / f"models_{_db_fingerprint()}.pkl"
    if use_cache and cache.exists():
        with cache.open("rb") as f:
            return pickle.load(f)
    tables = load_tables()
    panel = build_panel(tables)
    base = BaselineModel().fit(
        panel, calendar=tables["dim_calendar"], products=tables["dim_product"]
    )
    hist = base.predict_history(panel)
    eff = effects.per_promo_effects(panel, hist, tables)
    m = Models(
        tables=tables,
        panel=panel,
        baseline=base,
        elasticity=elasticity.estimate(panel, tables),
        rates=effects.estimate_rates(eff, tables),
        promo_effects=eff,
    )
    bt = backtest(panel, tables["dim_calendar"])
    bt.pop("detail", None)
    m.backtest = bt
    with cache.open("wb") as f:
        pickle.dump(m, f)
    return m


@dataclass
class ScenarioInput:
    sku: str
    channel_id: str
    start_date: pd.Timestamp
    end_date: pd.Timestamp
    discount: float  # 0.15 = 15%
    banana_share: float = 1.0
    vendor_share: float = 0.0
    platform_share: float = 0.0
    fixed_cost: float = 0.0
    vendor_id: str | None = None

    def __post_init__(self):
        self.start_date = pd.Timestamp(self.start_date)
        self.end_date = pd.Timestamp(self.end_date)
        total = self.banana_share + self.vendor_share + self.platform_share
        if abs(total - 1) > 1e-6:
            raise ValueError(f"Funding shares must add to 100%, got {total:.0%}.")
        if self.end_date < self.start_date:
            raise ValueError("End date is before start date.")


@dataclass
class ScenarioResult:
    inputs: ScenarioInput
    breakdown: ProfitBreakdown
    daily: pd.DataFrame
    assumptions: pd.DataFrame
    curve: pd.DataFrame
    break_even: float | None
    flows: dict


def _product(m: Models, sku: str) -> dict:
    p = m.tables["dim_product"].set_index("sku").loc[sku]
    return {
        "name": p["name"],
        "category": p["category"],
        "list_price": float(p["list_price"]),
        "unit_margin": float(p["list_price"] - p["unit_cost"]),
    }


def _rate(m: Models, key: str) -> float:
    v = m.rates[key]["estimate"]
    return float(v) if np.isfinite(v) else 0.0


def _economics(
    m: Models, inp: ScenarioInput, baseline_units: float, discount: float, el: float
) -> tuple[PromoEconomics, dict]:
    prod = _product(m, inp.sku)
    mult = (1 - discount) ** el
    promo_units = baseline_units * mult
    gross = promo_units - baseline_units
    subs = [s for s in substitutes(m.tables, inp.sku)]
    sub_rate = _rate(m, "substitute_cannibalisation") if subs else 0.0
    ch = gross * _rate(m, "cross_channel_cannibalisation")
    sub = gross * sub_rate
    pf = gross * _rate(m, "pull_forward_rate")
    net = gross - ch - sub - pf
    halo = []
    for a in m.rates["attach_rates"]:
        if prod["category"] in a["device_categories"] and np.isfinite(a["estimate"]):
            ap = _product(m, a["accessory_sku"])
            halo.append(
                HaloLine(a["accessory_sku"], max(a["estimate"], 0.0) * net, ap["unit_margin"])
            )
    econ = PromoEconomics(
        list_price=prod["list_price"],
        unit_margin=prod["unit_margin"],
        discount=discount,
        banana_share=inp.banana_share,
        fixed_cost=inp.fixed_cost,
        baseline_units=baseline_units,
        promo_units=promo_units,
        cannibalised_channel_units=ch,
        cannibalised_substitute_units=sub,
        substitute_unit_margin=_product(m, subs[0])["unit_margin"] if subs else 0.0,
        pull_forward_units=pf,
        halo=halo,
    )
    flows = {"subs": subs, "halo": {h.sku: h.units for h in halo}}
    return econ, flows


def run_scenario(m: Models, inp: ScenarioInput) -> ScenarioResult:
    prod = _product(m, inp.sku)
    dates = pd.date_range(inp.start_date, inp.end_date)
    daily = m.baseline.forecast(m.panel, [(inp.sku, inp.channel_id)], dates)
    baseline_units = float(daily["baseline_units"].sum())
    el_row = elasticity.lookup(m.elasticity, prod["category"], inp.channel_id)
    el = el_row["estimate"]
    econ, flows = _economics(m, inp, baseline_units, inp.discount, el)
    b = profit_breakdown(econ)
    daily["promo_units"] = daily["baseline_units"] * (1 - inp.discount) ** el

    def profit_at(d: float) -> float:
        return profit_breakdown(_economics(m, inp, baseline_units, d, el)[0]).promo_profit

    grid = np.round(np.arange(0, 0.3001, 0.01), 2)
    curve = pd.DataFrame({"discount": grid, "promo_profit": [profit_at(d) for d in grid]})
    be = (
        break_even_discount(profit_at, 0.0, 0.5)
        if inp.banana_share > 0 or inp.fixed_cost > 0
        else None
    )

    eff = m.promo_effects
    n_sub = int(eff["has_substitute"].sum())
    rows = [
        (
            "Elasticity",
            f"{el:.2f}",
            f"{prod['category']} on this channel, 95% CI {el_row['ci_low']:.2f} to {el_row['ci_high']:.2f}"
            if not el_row["fallback"]
            else "No past promos in this category; average of other categories",
            f"Log-log regression on {el_row['n_promos']} past promos",
        ),
        (
            "Units taken from other channels",
            f"{_rate(m, 'cross_channel_cannibalisation'):.0%}",
            "Share of the extra units",
            f"Estimated from {m.rates['cross_channel_cannibalisation']['n']} past promos",
        ),
        (
            "Units taken from substitutes",
            f"{_rate(m, 'substitute_cannibalisation'):.0%}" if flows["subs"] else "0%",
            "Share of the extra units" if flows["subs"] else "This product has no substitute",
            f"Estimated from {n_sub} past promos",
        ),
        (
            "Pull-forward (next 14 days)",
            f"{_rate(m, 'pull_forward_rate'):.0%}",
            "Share of the extra units bought early",
            f"Estimated from {m.rates['pull_forward_rate']['n']} past promos",
        ),
    ]
    for a in m.rates["attach_rates"]:
        if prod["category"] in a["device_categories"]:
            rows.append(
                (
                    f"Attach rate: {_product(m, a['accessory_sku'])['name']}",
                    f"{max(a['estimate'], 0):.0%}",
                    "Accessory units per extra device",
                    f"Estimated from {a['n']} past device promos",
                )
            )
    rows.append(
        (
            "Baseline forecast",
            f"{baseline_units:,.0f} units",
            f"{len(dates)} days, no promo",
            "LightGBM model trained on clean days",
        )
    )
    assumptions = pd.DataFrame(rows, columns=["Assumption", "Value", "Meaning", "Source"])
    return ScenarioResult(inp, b, daily, assumptions, curve, be, flows)


def default_vendor(m: Models, sku: str, channel_id: str) -> str:
    s = m.panel[(m.panel["sku"] == sku) & (m.panel["channel_id"] == channel_id)]
    return str(s["vendor_id"].iloc[-1]) if len(s) else "V0"


def replay_past_promos(m: Models) -> pd.DataFrame:
    """Run the Simulator on every past promo and put the result next to the true profit."""
    from app.data_access import load_truth

    truth = {t["promo_id"]: t for t in (load_truth() or {}).get("promos", [])}
    rows = []
    for p in m.tables["fact_promo"].itertuples(index=False):
        inp = ScenarioInput(
            p.sku,
            p.channel_id,
            p.start_date,
            p.end_date,
            p.discount_pct,
            p.banana_share,
            p.vendor_share,
            p.platform_share,
            p.fixed_cost,
        )
        r = run_scenario(m, inp)
        t = truth.get(p.promo_id, {})
        rows.append(
            {
                "promo_id": p.promo_id,
                "sku": p.sku,
                "channel_id": p.channel_id,
                "discount_pct": p.discount_pct,
                "banana_share": p.banana_share,
                "estimated_profit": r.breakdown.promo_profit,
                "true_profit": t.get("promo_profit"),
                "estimated_extra_units": r.breakdown.gross_incremental_units,
                "true_extra_units": t.get("gross_incremental_units"),
            }
        )
    return pd.DataFrame(rows)
