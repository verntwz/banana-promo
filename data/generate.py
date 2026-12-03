"""Generate the synthetic Banana dataset with known true effects.

Run: uv run python -m data.generate  (or `make data`)

Writes:
- data/banana.duckdb        all tables
- data/ground_truth.json    the true parameters and the true effect of every promo
- data/docs/*.md            synthetic documents that agree with the data
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.metrics import HaloLine, PromoEconomics, profit_breakdown  # noqa: E402
from data import world as W  # noqa: E402

DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "banana.duckdb"
TRUTH_PATH = DATA_DIR / "ground_truth.json"
DOCS_DIR = DATA_DIR / "docs"
N_DAYS = 730


# --------------------------------------------------------------------------- calendar
def phone_launch_date(end: date) -> date:
    """BananaPhone 8 launched on the latest 10 September at least 270 days before the end."""
    limit = end - timedelta(days=270)
    year = limit.year if limit >= date(limit.year, 9, 10) else limit.year - 1
    return date(year, 9, 10)


def launch_dates(start: date, end: date) -> dict[str, date]:
    bp8 = phone_launch_date(end)
    bp7 = date(bp8.year - 1, 9, 10)
    offsets = {
        "BPD-A": 420,
        "BPD-M": 380,
        "BBK-13": 500,
        "BBK-15": 500,
        "BW-5": 300,
        "BBD-P": 600,
        "BBD": 700,
        "ACC-PEEL": 900,
        "ACC-BUNCH": 900,
        "ACC-STEM": 900,
        "SVC-CARE": 1000,
    }
    out = {"BP-8": bp8, "BP-8L": bp8, "BP-7": bp7}
    for sku, k in offsets.items():
        out[sku] = start - timedelta(days=k)
    return out


def build_calendar(start: date, end: date, launches: dict[str, date]) -> pd.DataFrame:
    days = pd.date_range(start, end, freq="D")
    lny_days = set()
    for d in W.LUNAR_NEW_YEAR.values():
        d0 = pd.Timestamp(d)
        for k in range(-2, 5):
            lny_days.add((d0 + pd.Timedelta(days=k)).date())
    launch_days = {d for d in launches.values() if start <= d <= end and d.month == 9}
    rows = []
    for ts in days:
        d = ts.date()
        event = None
        if (d.month, d.day) in W.MEGA_EVENTS:
            event = W.MEGA_EVENTS[(d.month, d.day)]
        elif d in launch_days:
            event = "Phone launch"
        elif d.day == 25:
            event = "Payday"
        elif d in lny_days:
            event = "Lunar New Year"
        rows.append(
            {
                "date": d,
                "day_of_week": ts.isoweekday(),
                "month": d.month,
                "is_payday": d.day == 25,
                "event_name": event,
            }
        )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- promos
FUNDING_MIXES = [
    (0.5, 0.3, 0.2),
    (0.4, 0.4, 0.2),
    (0.3, 0.5, 0.2),
    (0.6, 0.2, 0.2),
    (0.2, 0.6, 0.2),
    (0.5, 0.5, 0.0),
    (0.7, 0.0, 0.3),
    (0.25, 0.25, 0.5),
]


def pick_funding(rng: np.random.Generator, channel: str, mega: bool) -> tuple[float, float, float]:
    if channel == "BSO":
        return (1.0, 0.0, 0.0)
    r = rng.random()
    if r < 0.22:
        return (1.0, 0.0, 0.0)
    if r < 0.40:
        return (0.0, 1.0, 0.0)
    if r < 0.50 + (0.08 if mega else 0):
        return (0.0, 0.0, 1.0)
    return FUNDING_MIXES[rng.integers(len(FUNDING_MIXES))]


def plan_promos(
    rng: np.random.Generator, cal: pd.DataFrame, launches: dict[str, date], n_target: int = 62
) -> list[dict]:
    T = len(cal)
    dates = list(cal["date"])
    first_ok, last_ok = 60, T - W.PULL_FORWARD_DAYS - 2
    busy: dict[str, list[tuple[int, int]]] = defaultdict(list)
    promos: list[dict] = []
    cat_count = {c: 0 for c in ["Phone", "Tablet", "Laptop", "Wearable", "Audio", "Accessory"]}
    bp8_launch = launches["BP-8"]

    def launched(sku: str, s: int) -> bool:
        return dates[s] >= launches[sku] + timedelta(days=21)

    def free(sku: str, s: int, e: int) -> bool:
        lo, hi = s - 3, e + W.PULL_FORWARD_DAYS + 1
        for k in [sku, *W.substitutes_of(sku)]:
            for a, b in busy[k]:
                if not (hi < a or lo > b):
                    return False
        return True

    def choose_sku(s: int, e: int) -> str | None:
        cats = sorted(cat_count, key=lambda c: (cat_count[c], rng.random()))
        for cat in cats:
            skus = [p for p in W.PROMOTABLE_SKUS if W.PRODUCT[p]["category"] == cat]
            rng.shuffle(skus)
            for sku in skus:
                if launched(sku, s) and free(sku, s, e):
                    return sku
        return None

    def add(sku: str, ch: str, s: int, e: int, kind: str) -> None:
        cat = W.PRODUCT[sku]["category"]
        lim = int(round(W.DISCOUNT_LIMIT[cat] * 100))
        low = 10 if kind == "Mega sale" else 5
        disc = int(rng.integers(low, lim + 1))
        b, v, p = pick_funding(rng, ch, kind == "Mega sale")
        if kind == "Mega sale":
            fixed = float(rng.integers(30, 121) * 100)
        elif kind == "Payday sale":
            fixed = float(rng.integers(10, 41) * 100)
        else:
            fixed = float(rng.integers(5, 31) * 100)
        if ch == "BSO":
            fixed = float(rng.integers(0, 16) * 100)
        if sku == "BP-7" and dates[s] > bp8_launch and kind not in ("Mega sale",):
            kind = "Clearance"
        busy[sku].append((s, e + W.PULL_FORWARD_DAYS))
        cat_count[cat] += 1
        promos.append(
            {
                "sku": sku,
                "channel_id": ch,
                "vendor_id": W.vendor_for(sku, ch),
                "start_idx": s,
                "end_idx": e,
                "discount_pct": disc / 100,
                "banana_share": b,
                "vendor_share": v,
                "platform_share": p,
                "promo_type": kind,
                "fixed_cost": fixed,
            }
        )

    # 1) Mega sale promos: 3 per event on the marketplaces (sometimes own channel).
    event_idx = [
        i
        for i, ev in enumerate(cal["event_name"])
        if ev in ("9.9", "10.10", "11.11", "12.12") and first_ok <= i <= last_ok
    ]
    for i in event_idx:
        channels = ["OM", "KM", ["OM", "KM", "BSO"][rng.integers(3)]]
        for ch in channels:
            s = i - int(rng.integers(0, 2))
            e = i + int(rng.integers(0, 2))
            sku = choose_sku(s, e)
            if sku:
                add(sku, ch, s, e, "Mega sale")
    # 2) Payday promos.
    paydays = [
        i for i, ev in enumerate(cal["event_name"]) if ev == "Payday" and first_ok <= i <= last_ok
    ]
    for i in rng.choice(paydays, size=min(10, len(paydays)), replace=False):
        ch = ["OM", "KM", "BSO"][rng.choice(3, p=[0.45, 0.35, 0.2])]
        e = int(i) + int(rng.integers(0, 3))
        sku = choose_sku(int(i), e)
        if sku:
            add(sku, ch, int(i), e, "Payday sale")
    # 3) Regular deals until we reach the target.
    tries = 0
    while len(promos) < n_target and tries < 5000:
        tries += 1
        s = int(rng.integers(first_ok, last_ok - 7))
        dur = int(rng.integers(3, 8))
        e = s + dur - 1
        evs = set(cal["event_name"].iloc[s : e + 1].dropna())
        if evs & {"9.9", "10.10", "11.11", "12.12"}:
            continue
        ch = ["OM", "KM", "BSO"][rng.choice(3, p=[0.45, 0.32, 0.23])]
        sku = choose_sku(s, e)
        if sku:
            add(sku, ch, s, e, "Flash deal" if dur <= 3 else "Seasonal deal")

    promos.sort(key=lambda p: (p["start_idx"], p["channel_id"], p["sku"]))
    for k, p in enumerate(promos, start=1):
        p["promo_id"] = f"P{k:03d}"
        p["start_date"] = dates[p["start_idx"]]
        p["end_date"] = dates[p["end_idx"]]
    return promos


# --------------------------------------------------------------------------- demand
def apply_promo(
    E: np.ndarray,
    pre: np.ndarray,
    p: dict,
    s_i: int,
    c_i: int,
    sku_index: dict[str, int],
    live: np.ndarray,
    T: int,
) -> dict:
    """Apply one promo to the expected-units array E in place. Return the true effects."""
    sku = p["sku"]
    cat = W.PRODUCT[sku]["category"]
    el = W.ELASTICITY[cat] * (W.KIWI_ELASTICITY_MULTIPLIER if p["channel_id"] == "KM" else 1.0)
    mult = (1 - p["discount_pct"]) ** el
    days = range(p["start_idx"], p["end_idx"] + 1)
    baseline = promo_units = cannib_ch = cannib_sub = pf = 0.0
    for t in days:
        b = pre[s_i, c_i, t]
        incr = b * (mult - 1)
        baseline += b
        promo_units += b * mult
        E[s_i, c_i, t] += incr
        # Cross-channel cannibalisation, split by the other channels' size that day.
        others = [c for c in range(E.shape[1]) if c != c_i and live[s_i, c, t]]
        total = sum(pre[s_i, c, t] for c in others)
        for c in others:
            take = min(
                W.CROSS_CHANNEL_CANNIBALISATION * incr * pre[s_i, c, t] / total, 0.6 * E[s_i, c, t]
            )
            E[s_i, c, t] -= take
            cannib_ch += take
        # Substitute cannibalisation on the same channel.
        subs = [sku_index[x] for x in W.substitutes_of(sku) if live[sku_index[x], c_i, t]]
        for s2 in subs:
            take = min(W.SUBSTITUTE_CANNIBALISATION * incr / len(subs), 0.6 * E[s2, c_i, t])
            E[s2, c_i, t] -= take
            cannib_sub += take
    gross = promo_units - baseline
    per_day = W.PULL_FORWARD_RATE * gross / W.PULL_FORWARD_DAYS
    for t in range(p["end_idx"] + 1, min(T, p["end_idx"] + 1 + W.PULL_FORWARD_DAYS)):
        take = min(per_day, 0.6 * E[s_i, c_i, t])
        E[s_i, c_i, t] -= take
        pf += take
    return {
        "elasticity": el,
        "multiplier": mult,
        "baseline_units": baseline,
        "promo_units": promo_units,
        "gross_incremental_units": gross,
        "cannibalised_channel_units": cannib_ch,
        "cannibalised_substitute_units": cannib_sub,
        "pull_forward_units": pf,
    }


def simulate(
    cal: pd.DataFrame, launches: dict[str, date], promos: list[dict], rng: np.random.Generator
) -> tuple[pd.DataFrame, np.ndarray, dict]:
    T = len(cal)
    S, C = len(W.SKUS), len(W.CHANNEL_IDS)
    sku_index = {s: i for i, s in enumerate(W.SKUS)}
    dates = pd.to_datetime(cal["date"])
    dow = np.array([W.DOW_FACTOR[d - 1] for d in cal["day_of_week"]])
    mon = np.array([W.MONTH_FACTOR[m] for m in cal["month"]])
    trend = 1.0 + 0.04 * np.arange(T) / 365
    bp8 = pd.Timestamp(launches["BP-8"])

    base = np.zeros((S, C, T))
    live = np.zeros((S, C, T), dtype=bool)
    for s_i, sku in enumerate(W.SKUS):
        launch = pd.Timestamp(launches[sku])
        days_since = (dates - launch).dt.days.to_numpy()
        life = (days_since >= 0).astype(float)
        boost = np.where(
            (days_since >= 0) & (days_since < 14), 1 + 1.0 * (1 - days_since / 14), 1.0
        )
        life = life * boost
        if sku == "BP-7":
            life = life * np.where(dates >= bp8, 0.45, 1.0)
        for c_i, ch in enumerate(W.CHANNEL_IDS):
            ev = np.array(
                [W.EVENT_MULT[e][ch] if isinstance(e, str) else 1.0 for e in cal["event_name"]]
            )
            base[s_i, c_i] = W.BASE_LEVEL[sku] * W.CHANNEL_SCALE[ch] * dow * mon * ev * trend * life
            live[s_i, c_i] = days_since >= 0

    device_idx = [sku_index[s] for s in W.SKUS if W.PRODUCT[s]["category"] in W.DEVICE_CATEGORIES]
    halo_idx = [sku_index[s] for s in W.HALO_SKUS]

    # Discount and promo id per cell.
    disc = np.zeros((S, C, T))
    promo_of = np.full((S, C, T), "", dtype=object)
    for p in promos:
        s_i, c_i = sku_index[p["sku"]], W.CHANNEL_IDS.index(p["channel_id"])
        disc[s_i, c_i, p["start_idx"] : p["end_idx"] + 1] = p["discount_pct"]
        promo_of[s_i, c_i, p["start_idx"] : p["end_idx"] + 1] = p["promo_id"]

    # True no-promo baseline.
    truth_base = base.copy()
    for h in halo_idx:
        acc = W.SKUS[h]
        for d in device_idx:
            r = W.halo_rates_for_category(W.PRODUCT[W.SKUS[d]]["category"]).get(acc, 0.0)
            truth_base[h] += r * base[d]

    # Pass 1: device promos.
    E = base.copy()
    effects: dict[str, dict] = {}
    for p in promos:
        if p["sku"] in W.HALO_SKUS or W.PRODUCT[p["sku"]]["category"] == "Accessory":
            continue
        s_i, c_i = sku_index[p["sku"]], W.CHANNEL_IDS.index(p["channel_id"])
        effects[p["promo_id"]] = apply_promo(E, base, p, s_i, c_i, sku_index, live, T)
    # Halo: accessory and service units follow device units.
    for h in halo_idx:
        acc = W.SKUS[h]
        for d in device_idx:
            r = W.halo_rates_for_category(W.PRODUCT[W.SKUS[d]]["category"]).get(acc, 0.0)
            E[h] += r * E[d]
    # Pass 2: accessory promos (on top of the halo demand).
    pre = E.copy()
    for p in promos:
        if p["promo_id"] in effects:
            continue
        s_i, c_i = sku_index[p["sku"]], W.CHANNEL_IDS.index(p["channel_id"])
        effects[p["promo_id"]] = apply_promo(E, pre, p, s_i, c_i, sku_index, live, T)

    # Halo per device promo: attach rate x net device change.
    for p in promos:
        eff = effects[p["promo_id"]]
        cat = W.PRODUCT[p["sku"]]["category"]
        net = (
            eff["gross_incremental_units"]
            - eff["cannibalised_channel_units"]
            - eff["cannibalised_substitute_units"]
            - eff["pull_forward_units"]
        )
        eff["net_incremental_units"] = net
        eff["halo_units"] = {acc: r * net for acc, r in W.halo_rates_for_category(cat).items()}

    # Noise and rows.
    noise = np.exp(rng.normal(-(W.NOISE_SIGMA**2) / 2, W.NOISE_SIGMA, size=E.shape))
    units = np.maximum(np.round(E * noise), 0).astype(int)
    rows = []
    for s_i, sku in enumerate(W.SKUS):
        prod = W.PRODUCT[sku]
        for c_i, ch in enumerate(W.CHANNEL_IDS):
            idx = np.nonzero(live[s_i, c_i])[0]
            u = units[s_i, c_i, idx]
            d = disc[s_i, c_i, idx]
            df = pd.DataFrame(
                {
                    "date": cal["date"].to_numpy()[idx],
                    "sku": sku,
                    "channel_id": ch,
                    "vendor_id": W.vendor_for(sku, ch),
                    "units": u,
                    "list_price": float(prod["list_price"]),
                    "discount": d,
                    "promo_id": promo_of[s_i, c_i, idx],
                }
            )
            rows.append(df)
    sales = pd.concat(rows, ignore_index=True)
    share = {p["promo_id"]: p["banana_share"] for p in promos}
    sales["net_price"] = (sales["list_price"] * (1 - sales["discount"])).round(2)
    sales["gross_revenue"] = (sales["units"] * sales["net_price"]).round(2)
    sales["discount_cost_total"] = (sales["units"] * sales["list_price"] * sales["discount"]).round(
        2
    )
    sales["discount_cost_banana"] = (
        sales["discount_cost_total"] * sales["promo_id"].map(share).fillna(0.0)
    ).round(2)
    rr = sales["sku"].map(lambda s: W.RETURN_RATE[W.PRODUCT[s]["category"]])
    sales["returns_units"] = rng.binomial(sales["units"].to_numpy(), rr.to_numpy())
    return sales, truth_base, {"effects": effects, "E": E, "live": live}


# --------------------------------------------------------------------------- truth
def unit_margin(sku: str) -> float:
    p = W.PRODUCT[sku]
    return p["list_price"] * p["margin"]


def promo_truth(p: dict, eff: dict) -> dict:
    subs = W.substitutes_of(p["sku"])
    econ = PromoEconomics(
        list_price=W.PRODUCT[p["sku"]]["list_price"],
        unit_margin=unit_margin(p["sku"]),
        discount=p["discount_pct"],
        banana_share=p["banana_share"],
        fixed_cost=p["fixed_cost"],
        baseline_units=eff["baseline_units"],
        promo_units=eff["promo_units"],
        cannibalised_channel_units=eff["cannibalised_channel_units"],
        cannibalised_substitute_units=eff["cannibalised_substitute_units"],
        substitute_unit_margin=unit_margin(subs[0]) if subs else 0.0,
        pull_forward_units=eff["pull_forward_units"],
        halo=[HaloLine(a, u, unit_margin(a)) for a, u in eff["halo_units"].items()],
    )
    b = profit_breakdown(econ)
    return {
        "promo_id": p["promo_id"],
        "sku": p["sku"],
        "channel_id": p["channel_id"],
        "elasticity": round(eff["elasticity"], 4),
        "baseline_units": round(b.baseline_units, 1),
        "promo_units": round(b.promo_units, 1),
        "gross_incremental_units": round(b.gross_incremental_units, 1),
        "cannibalised_channel_units": round(b.cannibalised_channel_units, 1),
        "cannibalised_substitute_units": round(b.cannibalised_substitute_units, 1),
        "pull_forward_units": round(b.pull_forward_units, 1),
        "net_incremental_units": round(b.net_incremental_units, 1),
        "halo_units": {k: round(v, 1) for k, v in eff["halo_units"].items()},
        "volume_lift_pct": round(100 * b.gross_incremental_units / max(b.baseline_units, 1e-9), 1),
        "discount_cost_banana": round(b.discount_cost_banana, 0),
        "promo_profit": round(b.promo_profit, 0),
        "roi": None if b.roi is None else round(b.roi, 3),
    }


# --------------------------------------------------------------------------- main
def generate(
    end: date | None = None, seed: int = 42, out_dir: Path = DATA_DIR, write_docs: bool = True
) -> dict:
    out_dir = Path(out_dir)
    out_db = out_dir / "banana.duckdb"
    rng = np.random.default_rng(seed)
    end = end or date.today()
    start = end - timedelta(days=N_DAYS - 1)
    launches = launch_dates(start, end)
    cal = build_calendar(start, end, launches)
    promos = plan_promos(rng, cal, launches)
    sales, truth_base, sim = simulate(cal, launches, promos, rng)

    truths = [promo_truth(p, sim["effects"][p["promo_id"]]) for p in promos]
    by_id = {t["promo_id"]: t for t in truths}

    # Tables.
    dim_product = pd.DataFrame(
        [
            {
                "sku": s,
                "name": W.PRODUCT[s]["name"],
                "category": W.PRODUCT[s]["category"],
                "list_price": float(W.PRODUCT[s]["list_price"]),
                "unit_cost": round(W.PRODUCT[s]["list_price"] * (1 - W.PRODUCT[s]["margin"]), 2),
                "launch_date": launches[s],
            }
            for s in W.SKUS
        ]
    )
    dim_channel = pd.DataFrame(W.CHANNELS, columns=["channel_id", "name", "type"])
    dim_vendor = pd.DataFrame(W.VENDORS, columns=["vendor_id", "name"])
    dim_vendor_channel = pd.DataFrame(W.VENDOR_CHANNELS, columns=["vendor_id", "channel_id"])
    fact_promo = pd.DataFrame(promos)[
        [
            "promo_id",
            "sku",
            "channel_id",
            "vendor_id",
            "start_date",
            "end_date",
            "discount_pct",
            "banana_share",
            "vendor_share",
            "platform_share",
            "promo_type",
            "fixed_cost",
        ]
    ]
    fact_daily_sales = sales[
        [
            "date",
            "sku",
            "channel_id",
            "vendor_id",
            "units",
            "list_price",
            "net_price",
            "gross_revenue",
            "discount_cost_total",
            "discount_cost_banana",
            "returns_units",
        ]
    ]
    rel_sub = pd.DataFrame(
        [(a, b, s) for a, b, s in W.SUBSTITUTES] + [(b, a, s) for a, b, s in W.SUBSTITUTES],
        columns=["sku", "substitute_sku", "strength"],
    )
    rel_halo = pd.DataFrame(
        W.HALO, columns=["device_sku_or_category", "accessory_sku", "attach_rate"]
    )

    out_db.parent.mkdir(parents=True, exist_ok=True)
    if out_db.exists():
        out_db.unlink()
    con = duckdb.connect(str(out_db))
    for name, df in {
        "dim_product": dim_product,
        "dim_channel": dim_channel,
        "dim_vendor": dim_vendor,
        "dim_vendor_channel": dim_vendor_channel,
        "dim_calendar": cal,
        "fact_promo": fact_promo,
        "fact_daily_sales": fact_daily_sales,
        "rel_product_substitute": rel_sub,
        "rel_product_halo": rel_halo,
    }.items():
        con.register("tmp_df", df)
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM tmp_df")
        con.unregister("tmp_df")
    con.execute("ALTER TABLE dim_calendar ALTER date TYPE DATE")
    con.execute("ALTER TABLE fact_daily_sales ALTER date TYPE DATE")
    con.execute("ALTER TABLE fact_promo ALTER start_date TYPE DATE")
    con.execute("ALTER TABLE fact_promo ALTER end_date TYPE DATE")
    con.execute("ALTER TABLE dim_product ALTER launch_date TYPE DATE")
    con.close()

    truth = {
        "seed": seed,
        "start_date": str(start),
        "end_date": str(end),
        "elasticity_by_category": W.ELASTICITY,
        "kiwimall_elasticity_multiplier": W.KIWI_ELASTICITY_MULTIPLIER,
        "elasticity_by_category_channel": {
            f"{cat}|{ch}": round(e * (W.KIWI_ELASTICITY_MULTIPLIER if ch == "KM" else 1.0), 4)
            for cat, e in W.ELASTICITY.items()
            for ch in W.CHANNEL_IDS
        },
        "cross_channel_cannibalisation": W.CROSS_CHANNEL_CANNIBALISATION,
        "substitute_cannibalisation": W.SUBSTITUTE_CANNIBALISATION,
        "pull_forward_rate": W.PULL_FORWARD_RATE,
        "pull_forward_days": W.PULL_FORWARD_DAYS,
        "attach_rates": [
            {"device_category": c, "accessory_sku": a, "attach_rate": r} for c, a, r in W.HALO
        ],
        "noise_sigma": W.NOISE_SIGMA,
        "base_level_om": W.BASE_LEVEL,
        "channel_scale": W.CHANNEL_SCALE,
        "promos": truths,
        "loses_money_despite_volume": [
            t["promo_id"] for t in truths if t["volume_lift_pct"] >= 25 and t["promo_profit"] < 0
        ],
    }
    (out_dir / "ground_truth.json").write_text(json.dumps(truth, indent=2, default=str), encoding="utf-8")

    if write_docs:
        from data.docs_gen import write_documents

        sim["truth_base"] = truth_base
        write_documents(out_dir / "docs", fact_promo, sales, by_id, launches, sim, cal)
    return truth


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--end-date", help="Last day of data (YYYY-MM-DD). Default: today.")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--no-docs", action="store_true")
    args = ap.parse_args()
    end = date.fromisoformat(args.end_date) if args.end_date else None
    truth = generate(end=end, seed=args.seed, write_docs=not args.no_docs)
    n = len(truth["promos"])
    losers = truth["loses_money_despite_volume"]
    print(
        f"Wrote {DB_PATH.relative_to(ROOT)} with {n} promos ({truth['start_date']} to {truth['end_date']})."
    )
    print(
        f"Promos that grow volume by 25%+ but lose money: {len(losers)} -> {', '.join(losers[:8])}"
    )


if __name__ == "__main__":
    main()
