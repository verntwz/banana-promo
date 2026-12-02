"""Cannibalisation, pull-forward and halo, measured on past promos.

For each past promo we compare actual units with the baseline forecast (the counterfactual
from `forecast.BaselineModel`):

- gross lift:  promo SKU on the promo channel, during the promo
- channel loss: same SKU on the other channels, during the promo
- substitute loss: substitute SKUs on the promo channel, during the promo
- pull-forward: promo SKU on the promo channel, in the 14 days after the promo
- halo: accessories on the promo channel during a device promo, per extra device unit

Each rate is a ratio of sums across promos (loss / gross lift). The 95% interval comes from a
bootstrap over promos.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.data_access import PULL_FORWARD_DAYS, halo_map, substitutes

CALIBRATION_DAYS = 28
BIG_EVENTS = {"9.9", "10.10", "11.11", "12.12", "Phone launch"}
DEVICE_CATEGORIES = {"Phone", "Tablet", "Laptop", "Wearable", "Audio"}


def per_promo_effects(panel: pd.DataFrame, baseline: pd.Series, tables: dict) -> pd.DataFrame:
    df = panel.assign(baseline=baseline.to_numpy())
    units = df.set_index(["sku", "channel_id", "date"])["units"].astype(float)
    base = df.set_index(["sku", "channel_id", "date"])["baseline"]
    clean = df.set_index(["sku", "channel_id", "date"])["clean_units"]
    cat_of = dict(zip(tables["dim_product"]["sku"], tables["dim_product"]["category"], strict=True))
    halo = halo_map(tables)
    cal_events = tables["dim_calendar"].set_index("date")["event_name"]
    rows = []
    for p in tables["fact_promo"].itertuples(index=False):
        days = pd.date_range(p.start_date, p.end_date)
        post = pd.date_range(p.end_date + pd.Timedelta(days=1), periods=PULL_FORWARD_DAYS)

        pre = pd.date_range(
            p.start_date - pd.Timedelta(days=CALIBRATION_DAYS), periods=CALIBRATION_DAYS
        )

        def total(sku, ch, dates, pre=pre):
            """Sum of (actual - baseline) over the dates, per channel.

            The baseline is first scaled so it matches the clean days just before the promo.
            This removes level errors of the forecast for that series.
            """
            out = 0.0
            for c in ch if isinstance(ch, list) else [ch]:
                kp = pd.MultiIndex.from_product([[sku], [c], pre])
                a, b = clean.reindex(kp), base.reindex(kp)
                ok = a.notna() & b.notna()
                scale = (
                    float(a[ok].sum() / b[ok].sum()) if ok.sum() >= 7 and b[ok].sum() > 0 else 1.0
                )
                k = pd.MultiIndex.from_product([[sku], [c], dates])
                u, bb = units.reindex(k), base.reindex(k)
                ok = u.notna() & bb.notna()
                out += float((u[ok] - scale * bb[ok]).sum())
            return out

        other_ch = [c for c in ["OM", "KM", "BSO"] if c != p.channel_id]
        subs = substitutes(tables, p.sku)
        gross = total(p.sku, p.channel_id, days)
        row = {
            "promo_id": p.promo_id,
            "sku": p.sku,
            "category": cat_of[p.sku],
            "channel_id": p.channel_id,
            "discount_pct": p.discount_pct,
            "gross": gross,
            "channel_loss": -total(p.sku, other_ch, days),
            "has_substitute": bool(subs),
            "substitute_loss": -sum(total(s, p.channel_id, days) for s in subs),
            "pull_forward": -total(p.sku, p.channel_id, post),
            # The forecast is less sure when a mega sale or a launch falls in the 14 days after.
            "post_window_ok": not (set(cal_events.reindex(post).dropna()) & BIG_EVENTS),
            # Accessory forecasts are noisy on mega-sale days, so halo skips those promos.
            "promo_window_ok": not (set(cal_events.reindex(days).dropna()) & BIG_EVENTS),
        }
        if cat_of[p.sku] in DEVICE_CATEGORIES:
            for acc, cats in halo.items():
                if cat_of[p.sku] in cats:
                    row[f"halo_{acc}"] = total(acc, p.channel_id, days)
                else:
                    row[f"halo_{acc}"] = np.nan
        rows.append(row)
    return pd.DataFrame(rows)


def _ratio_with_ci(num: np.ndarray, den: np.ndarray, n_boot: int = 2000, seed: int = 0) -> dict:
    num, den = np.asarray(num, float), np.asarray(den, float)
    ok = ~(np.isnan(num) | np.isnan(den))
    num, den = num[ok], den[ok]
    if len(num) == 0 or den.sum() <= 0:
        return {"estimate": float("nan"), "ci_low": float("nan"), "ci_high": float("nan"), "n": 0}
    est = num.sum() / den.sum()
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(n_boot):
        k = rng.integers(0, len(num), len(num))
        if den[k].sum() > 0:
            boots.append(num[k].sum() / den[k].sum())
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"estimate": float(est), "ci_low": float(lo), "ci_high": float(hi), "n": int(len(num))}


def estimate_rates(effects: pd.DataFrame, tables: dict) -> dict:
    e = effects[effects["gross"] > 0]
    out = {
        "cross_channel_cannibalisation": _ratio_with_ci(e["channel_loss"], e["gross"]),
        "substitute_cannibalisation": _ratio_with_ci(
            e.loc[e["has_substitute"], "substitute_loss"], e.loc[e["has_substitute"], "gross"]
        ),
        "pull_forward_rate": _ratio_with_ci(
            e.loc[e["post_window_ok"], "pull_forward"], e.loc[e["post_window_ok"], "gross"]
        ),
    }
    # One attach rate per accessory, pooled over the device categories it attaches to.
    attach = []
    for acc, cats in halo_map(tables).items():
        col = f"halo_{acc}"
        sub = e[e["category"].isin(cats) & e["promo_window_ok"]]
        if col not in sub:
            continue
        res = _ratio_with_ci(sub[col], sub["gross"])
        attach.append({"accessory_sku": acc, "device_categories": cats, **res})
    out["attach_rates"] = attach
    return out
