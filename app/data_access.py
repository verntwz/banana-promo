"""Load the sales panel with promo flags. Shared by forecast, elasticity and effects."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from app import config

PULL_FORWARD_DAYS = 14


def load_tables(con=None) -> dict[str, pd.DataFrame]:
    own = con is None
    con = con or config.connect()
    try:
        names = [
            "dim_product",
            "dim_channel",
            "dim_vendor",
            "dim_vendor_channel",
            "dim_calendar",
            "fact_promo",
            "rel_product_substitute",
            "rel_product_halo",
        ]
        out = {n: con.execute(f"SELECT * FROM {n}").df() for n in names}
        out["fact_daily_sales"] = con.execute(
            "SELECT * FROM fact_daily_sales ORDER BY sku, channel_id, date"
        ).df()
    finally:
        if own:
            con.close()
    for df in out.values():
        for c in df.columns:
            if c in ("date", "start_date", "end_date", "launch_date"):
                df[c] = pd.to_datetime(df[c])
    return out


def load_truth() -> dict | None:
    p = config.truth_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def substitutes(tables: dict, sku: str) -> list[str]:
    r = tables["rel_product_substitute"]
    return list(r.loc[r["sku"] == sku, "substitute_sku"])


def halo_map(tables: dict) -> dict[str, list[str]]:
    """accessory_sku -> device categories it attaches to."""
    r = tables["rel_product_halo"]
    return r.groupby("accessory_sku")["device_sku_or_category"].apply(list).to_dict()


def build_panel(tables: dict) -> pd.DataFrame:
    s = tables["fact_daily_sales"].copy()
    prod = tables["dim_product"][["sku", "category", "launch_date", "list_price", "unit_cost"]]
    cal = tables["dim_calendar"][["date", "day_of_week", "month", "event_name"]]
    s = s.drop(columns=["list_price"]).merge(prod, on="sku").merge(cal, on="date")
    s["event_name"] = s["event_name"].fillna("none")
    s["days_since_launch"] = (s["date"] - s["launch_date"]).dt.days
    s["discount"] = 1 - s["net_price"] / s["list_price"]
    s["discount"] = s["discount"].clip(lower=0).round(4)
    for col in ["on_promo", "post_promo", "xchan_promo", "sub_promo", "halo_src_promo"]:
        s[col] = False
    s["promo_id"] = ""
    halo = halo_map(tables)
    cat_of = dict(zip(prod["sku"], prod["category"], strict=True))
    for p in tables["fact_promo"].itertuples(index=False):
        dates = pd.date_range(p.start_date, p.end_date)
        post = pd.date_range(p.end_date + pd.Timedelta(days=1), periods=PULL_FORWARD_DAYS)
        on = s["date"].isin(dates)
        m_own = (s["sku"] == p.sku) & (s["channel_id"] == p.channel_id)
        s.loc[m_own & on, "on_promo"] = True
        s.loc[m_own & on, "promo_id"] = p.promo_id
        s.loc[m_own & s["date"].isin(post), "post_promo"] = True
        s.loc[(s["sku"] == p.sku) & (s["channel_id"] != p.channel_id) & on, "xchan_promo"] = True
        subs = substitutes(tables, p.sku)
        s.loc[s["sku"].isin(subs) & (s["channel_id"] == p.channel_id) & on, "sub_promo"] = True
        accs = [a for a, cats in halo.items() if cat_of[p.sku] in cats]
        s.loc[s["sku"].isin(accs) & (s["channel_id"] == p.channel_id) & on, "halo_src_promo"] = True
    s["affected"] = s["on_promo"] | s["post_promo"] | s["xchan_promo"] | s["sub_promo"]
    s["clean_units"] = np.where(s["affected"], np.nan, s["units"]).astype(float)
    return s.sort_values(["sku", "channel_id", "date"]).reset_index(drop=True)
