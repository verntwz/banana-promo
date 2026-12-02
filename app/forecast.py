"""Baseline forecast: units with no promo.

Main model: one LightGBM model (Poisson loss) trained on clean days only. A clean day has no
promo on the SKU, on the same SKU in another channel, or on a substitute, and is not in
the 14 days after a promo.
Comparison: a seasonal-naive model (mean of the same weekday in the last 4 clean weeks).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import lightgbm as lgb
import numpy as np
import pandas as pd

from app.calendar_util import calendar_for

CAT_FEATURES = ["sku", "channel_id", "event_name"]
NUM_FEATURES = [
    "day_of_week",
    "month",
    "days_since_launch",
    "days_since_newer_model",
    "lag7",
    "lag14",
    "lag28",
    "level14",
]
FEATURES = CAT_FEATURES + NUM_FEATURES
LAUNCH_WARMUP_DAYS = 21


def _lags(values: np.ndarray, i: int) -> tuple[float, float, float, float]:
    """Lag features for position i from a 1-D array with NaN for unknown days."""

    def at(k: int) -> float:
        j = i - k
        return float(values[j]) if j >= 0 else np.nan

    past = values[max(0, i - 120) : i]
    ok = past[~np.isnan(past)][-14:]
    level = float(ok.mean()) if len(ok) >= 7 else np.nan
    return at(7), at(14), at(28), level


def add_lag_features(panel: pd.DataFrame) -> pd.DataFrame:
    df = panel.sort_values(["sku", "channel_id", "date"]).copy()
    g = df.groupby(["sku", "channel_id"], sort=False)["clean_units"]
    df["lag7"] = g.shift(7)
    df["lag14"] = g.shift(14)
    df["lag28"] = g.shift(28)
    df["level14"] = g.transform(_level14)
    return df


def _level14(x: pd.Series) -> pd.Series:
    """Mean of the last 14 clean days before each day (looks back past promo windows)."""
    valid = x.dropna()
    lev = valid.rolling(14, min_periods=7).mean()
    return lev.reindex(x.index).shift(1).ffill()


def newer_model_launches(products: pd.DataFrame) -> dict[str, list[pd.Timestamp]]:
    """For each SKU, launch dates of newer SKUs in the same category."""
    out = {}
    for r in products.itertuples(index=False):
        same = products[
            (products["category"] == r.category) & (products["launch_date"] > r.launch_date)
        ]
        out[r.sku] = sorted(same["launch_date"])
    return out


def days_since_newer(sku: str, dates, newer: dict) -> np.ndarray:
    dates = pd.to_datetime(pd.Series(dates)).to_numpy()
    out = np.full(len(dates), np.nan)
    for d in newer.get(sku, []):
        delta = (dates - np.datetime64(d)) / np.timedelta64(1, "D")
        out = np.where(delta >= 0, np.minimum(np.nan_to_num(out, nan=1e9), delta), out)
    return out


@dataclass
class BaselineModel:
    categories: dict[str, list[str]] = field(default_factory=dict)
    model: lgb.LGBMRegressor | None = None
    calendar: pd.DataFrame | None = None
    launch: dict[str, pd.Timestamp] = field(default_factory=dict)
    newer: dict[str, list] = field(default_factory=dict)

    def _prep(self, X: pd.DataFrame) -> pd.DataFrame:
        X = X[FEATURES].copy()
        for c in CAT_FEATURES:
            X[c] = pd.Categorical(X[c].astype(str), categories=self.categories[c])
        X["days_since_launch"] = X["days_since_launch"].clip(upper=400)
        X["days_since_newer_model"] = X["days_since_newer_model"].clip(upper=400)
        return X

    def _features(self, panel: pd.DataFrame) -> pd.DataFrame:
        df = add_lag_features(panel)
        df["days_since_newer_model"] = np.nan
        for sku, idx in df.groupby("sku").groups.items():
            df.loc[idx, "days_since_newer_model"] = days_since_newer(
                sku, df.loc[idx, "date"], self.newer
            )
        return df

    def fit(
        self,
        panel: pd.DataFrame,
        cutoff: pd.Timestamp | None = None,
        calendar: pd.DataFrame | None = None,
        products: pd.DataFrame | None = None,
    ) -> BaselineModel:
        if products is None:
            products = panel.drop_duplicates("sku")[["sku", "category", "launch_date"]]
        self.newer = newer_model_launches(products)
        df = self._features(panel)
        self.categories = {
            "sku": sorted(df["sku"].unique()),
            "channel_id": sorted(df["channel_id"].unique()),
            "event_name": sorted(set(df["event_name"].astype(str)) | {"none"}),
        }
        self.calendar = calendar
        self.launch = dict(zip(df["sku"], df["launch_date"], strict=False))
        train = df[
            df["clean_units"].notna()
            & df["level14"].notna()
            & (df["days_since_launch"] >= LAUNCH_WARMUP_DAYS)
        ]
        if cutoff is not None:
            train = train[train["date"] <= cutoff]
        self.model = lgb.LGBMRegressor(
            objective="poisson",
            n_estimators=500,
            learning_rate=0.03,
            num_leaves=31,
            min_child_samples=15,
            subsample=0.9,
            subsample_freq=1,
            colsample_bytree=0.9,
            random_state=0,
            verbose=-1,
        )
        self.model.fit(self._prep(train), train["clean_units"])
        return self

    def predict_frame(self, X: pd.DataFrame) -> np.ndarray:
        return self.model.predict(self._prep(X))

    def predict_history(self, panel: pd.DataFrame) -> pd.Series:
        """Counterfactual units for every panel row, using real clean history for lags."""
        df = self._features(panel)
        pred = pd.Series(self.predict_frame(df), index=df.index)
        return pred.reindex(panel.index)

    def forecast(
        self,
        panel: pd.DataFrame,
        series: list[tuple[str, str]],
        dates: pd.DatetimeIndex,
        origin: pd.Timestamp | None = None,
    ) -> pd.DataFrame:
        """Forecast baseline units for each (sku, channel) on each date.

        History up to `origin` (default: the last day in the panel) is real; after it, the
        model feeds its own predictions back as lags (recursive forecast).
        """
        origin = origin or panel["date"].max()
        dates = pd.DatetimeIndex(sorted(dates))
        first = min(dates.min(), origin + pd.Timedelta(days=1))
        all_days = pd.date_range(first - pd.Timedelta(days=60), dates.max())
        cal = calendar_for(all_days, self.calendar).set_index("date")
        n = len(series)
        vals = np.full((n, len(all_days)), np.nan)
        preds = np.full((n, len(all_days)), np.nan)
        launch = np.array(
            [self.launch.get(s, all_days[0]) for s, _ in series], dtype="datetime64[ns]"
        )
        for k, (sku, ch) in enumerate(series):
            h = panel[(panel["sku"] == sku) & (panel["channel_id"] == ch)].set_index("date")
            vals[k] = h["clean_units"].reindex(all_days).to_numpy(dtype=float)
        vals[:, all_days > origin] = np.nan
        want = set(dates)
        for i, d in enumerate(all_days):
            if d <= origin and d not in want:
                continue
            feats = [_lags(vals[k], i) for k in range(n)]
            dsl = ((np.datetime64(d) - launch) / np.timedelta64(1, "D")).astype(int)
            X = pd.DataFrame(
                {
                    "sku": [s for s, _ in series],
                    "channel_id": [c for _, c in series],
                    "event_name": cal.at[d, "event_name"],
                    "day_of_week": cal.at[d, "day_of_week"],
                    "month": cal.at[d, "month"],
                    "days_since_launch": dsl,
                    "days_since_newer_model": [
                        days_since_newer(s, [d], self.newer)[0] for s, _ in series
                    ],
                    "lag7": [f[0] for f in feats],
                    "lag14": [f[1] for f in feats],
                    "lag28": [f[2] for f in feats],
                    "level14": [f[3] for f in feats],
                }
            )
            p = self.predict_frame(X)
            p = np.where(dsl < 0, 0.0, p)
            preds[:, i] = p
            if d > origin:
                vals[:, i] = p  # feed predictions back as lags
        sel = np.isin(all_days, dates)
        out = []
        for k, (sku, ch) in enumerate(series):
            out.append(
                pd.DataFrame(
                    {
                        "date": all_days[sel],
                        "sku": sku,
                        "channel_id": ch,
                        "baseline_units": preds[k, sel],
                    }
                )
            )
        return pd.concat(out, ignore_index=True)


def seasonal_naive(
    panel: pd.DataFrame,
    series: list[tuple[str, str]],
    dates: pd.DatetimeIndex,
    origin: pd.Timestamp,
) -> pd.DataFrame:
    """Mean of the same weekday over the last 4 clean weeks before the origin."""
    out = []
    for sku, ch in series:
        h = panel[(panel["sku"] == sku) & (panel["channel_id"] == ch) & (panel["date"] <= origin)]
        h = h[h["clean_units"].notna()].tail(56)
        by_dow = h.groupby(h["date"].dt.day_of_week)["clean_units"].apply(
            lambda x: x.tail(4).mean()
        )
        fallback = h["clean_units"].mean() if len(h) else 0.0
        vals = [by_dow.get(d.day_of_week, fallback) for d in dates]
        out.append(
            pd.DataFrame({"date": dates, "sku": sku, "channel_id": ch, "baseline_units": vals})
        )
    return pd.concat(out, ignore_index=True)


def wape(actual: np.ndarray, pred: np.ndarray) -> float:
    actual, pred = np.asarray(actual, float), np.asarray(pred, float)
    return float(np.abs(actual - pred).sum() / max(np.abs(actual).sum(), 1e-9))


def backtest(panel: pd.DataFrame, calendar: pd.DataFrame | None = None, horizon: int = 90) -> dict:
    """Train up to (end - horizon), forecast the last `horizon` days, score on clean days."""
    end = panel["date"].max()
    origin = end - pd.Timedelta(days=horizon)
    m = BaselineModel().fit(panel, cutoff=origin, calendar=calendar)
    dates = pd.date_range(origin + pd.Timedelta(days=1), end)
    series = sorted(set(zip(panel["sku"], panel["channel_id"], strict=True)))
    lgbm = m.forecast(panel, series, dates, origin=origin)
    naive = seasonal_naive(panel, series, dates, origin)
    actual = panel[["date", "sku", "channel_id", "clean_units", "event_name"]]
    j = lgbm.merge(naive, on=["date", "sku", "channel_id"], suffixes=("_lgbm", "_naive")).merge(
        actual, on=["date", "sku", "channel_id"]
    )
    j = j[j["clean_units"].notna()]
    ev = j["event_name"] != "none"
    return {
        "origin": str(origin.date()),
        "horizon_days": horizon,
        "rows_scored": int(len(j)),
        "wape_lgbm": wape(j["clean_units"], j["baseline_units_lgbm"]),
        "wape_naive": wape(j["clean_units"], j["baseline_units_naive"]),
        "wape_lgbm_event_days": wape(j.loc[ev, "clean_units"], j.loc[ev, "baseline_units_lgbm"]),
        "wape_naive_event_days": wape(j.loc[ev, "clean_units"], j.loc[ev, "baseline_units_naive"]),
        "bias_lgbm": float(j["baseline_units_lgbm"].sum() / j["clean_units"].sum() - 1),
        "detail": j,
    }
