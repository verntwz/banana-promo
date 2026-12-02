"""Own-price elasticity: log-log regression of units on (1 - discount).

One regression per category:

    log(units) = b * log(1 - d) + g * log(1 - d) * KiwiMall
                 + series fixed effects + day-of-week + month + event x channel type + trend
                 + controls for days touched by other promos

The elasticity is b on OrangeMart and Banana Store Online, and b + g on KiwiMall
(we let KiwiMall have its own slope because it is a more price-sensitive marketplace).
"""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

MIN_DAYS_SINCE_LAUNCH = 21


def _design(panel: pd.DataFrame, category: str, bp8_launch: pd.Timestamp | None) -> pd.DataFrame:
    df = panel[
        (panel["category"] == category)
        & (panel["units"] > 0)
        & (panel["days_since_launch"] >= MIN_DAYS_SINCE_LAUNCH)
    ].copy()
    df["y"] = np.log(df["units"])
    df["x"] = np.log(1 - df["discount"])
    df["x_km"] = df["x"] * (df["channel_id"] == "KM")
    phase = (
        np.where(
            (df["sku"] == "BP-7") & (bp8_launch is not None) & (df["date"] >= bp8_launch),
            "old",
            "main",
        )
        if bp8_launch is not None
        else "main"
    )
    df["series"] = df["sku"] + "|" + df["channel_id"] + "|" + pd.Series(phase, index=df.index)
    df["chtype"] = np.where(df["channel_id"] == "BSO", "own", "mkt")
    df["event_ch"] = df["event_name"].astype(str) + "|" + df["chtype"]
    df["trend"] = (df["date"] - df["date"].min()).dt.days / 365
    for c in ["post_promo", "xchan_promo", "sub_promo", "halo_src_promo"]:
        df[c] = df[c].astype(int)
    return df


def estimate(panel: pd.DataFrame, tables: dict | None = None) -> pd.DataFrame:
    """Return one row per category x channel with estimate and 95% CI."""
    bp8 = None
    if tables is not None:
        prod = tables["dim_product"]
        if (prod["sku"] == "BP-8").any():
            bp8 = prod.loc[prod["sku"] == "BP-8", "launch_date"].iloc[0]
    rows = []
    for cat in sorted(panel["category"].unique()):
        df = _design(panel, cat, bp8)
        promo_days = df[df["discount"] > 0]
        if promo_days["promo_id"].nunique() < 2:
            for ch in ["OM", "KM", "BSO"]:
                rows.append(
                    {
                        "category": cat,
                        "channel_id": ch,
                        "estimate": np.nan,
                        "ci_low": np.nan,
                        "ci_high": np.nan,
                        "n_promos": 0,
                        "n_promo_days": 0,
                    }
                )
            continue
        controls = [
            c
            for c in ["post_promo", "xchan_promo", "sub_promo", "halo_src_promo"]
            if df[c].nunique() > 1
        ]
        formula = " + ".join(
            [
                "y ~ x + x_km + C(series) + C(day_of_week) + C(month)",
                "C(event_ch) + trend",
                *controls,
            ]
        )
        with warnings.catch_warnings():
            # Some fixed effects overlap (for example a series that only sells in one phase).
            # The elasticity is still identified, so we hide the rank warning.
            warnings.simplefilter("ignore")
            fit = smf.ols(formula, data=df).fit(cov_type="HC1")
        for ch in ["OM", "KM", "BSO"]:
            w = np.zeros(len(fit.params))
            names = list(fit.params.index)
            w[names.index("x")] = 1
            if ch == "KM":
                w[names.index("x_km")] = 1
            est = float(w @ fit.params.to_numpy())
            se = float(np.sqrt(w @ fit.cov_params().to_numpy() @ w))
            chdays = promo_days if ch != "KM" else promo_days[promo_days["channel_id"] == "KM"]
            if ch != "KM":
                chdays = promo_days[promo_days["channel_id"] != "KM"]
            rows.append(
                {
                    "category": cat,
                    "channel_id": ch,
                    "estimate": est,
                    "ci_low": est - 1.96 * se,
                    "ci_high": est + 1.96 * se,
                    "se": se,
                    "n_promos": int(chdays["promo_id"].nunique()),
                    "n_promo_days": int(len(chdays)),
                }
            )
    return pd.DataFrame(rows)


def kiwimall_multiplier(est: pd.DataFrame) -> float:
    """Ratio of KiwiMall to OrangeMart elasticity, weighted across categories."""
    piv = est.pivot(index="category", columns="channel_id", values="estimate").dropna()
    if piv.empty:
        return float("nan")
    return float(piv["KM"].sum() / piv["OM"].sum())


def lookup(est: pd.DataFrame, category: str, channel_id: str) -> dict:
    row = est[(est["category"] == category) & (est["channel_id"] == channel_id)]
    if row.empty or pd.isna(row["estimate"].iloc[0]):
        # Fall back to the mean of the other categories on this channel.
        sub = est[est["channel_id"] == channel_id].dropna(subset=["estimate"])
        return {
            "estimate": float(sub["estimate"].mean()),
            "ci_low": np.nan,
            "ci_high": np.nan,
            "n_promos": 0,
            "fallback": True,
        }
    r = row.iloc[0]
    return {
        "estimate": float(r["estimate"]),
        "ci_low": float(r["ci_low"]),
        "ci_high": float(r["ci_high"]),
        "n_promos": int(r["n_promos"]),
        "fallback": False,
    }
