"""Post-mortem of a past promo: measure the true lift with difference-in-differences.

Treatment: the promo SKU on the promo channel. Control: another SKU on the same channel that
is not a substitute (same category first, otherwise the closest list price). Periods: the 28
clean days before the promo, and the promo days.

    lift = (T_promo / T_pre) / (C_promo / C_pre) - 1     (ratio of means, so seasonality cancels)

The numbers come from code. An LLM (if configured) only writes the words.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from app import llm
from app.data_access import substitutes

PRE_DAYS = 28


@dataclass
class PostMortem:
    promo: dict
    control_sku: str
    lift: float
    actual_units: float
    counterfactual_units: float
    incremental_units: float
    pre_t: float
    pre_c: float
    promo_t: float
    promo_c: float
    series: pd.DataFrame


def pick_control(tables: dict, sku: str, channel_id: str, start, panel: pd.DataFrame) -> str:
    prod = tables["dim_product"].set_index("sku")
    banned = {sku, *substitutes(tables, sku)}
    live = set(panel.loc[(panel["channel_id"] == channel_id) & (panel["date"] == start), "sku"])
    cands = [
        s
        for s in prod.index
        if s not in banned and s in live and prod.loc[s, "category"] != "Service"
    ]
    promos = tables["fact_promo"]
    busy = set(
        promos.loc[
            (promos["start_date"] <= start + pd.Timedelta(days=14))
            & (promos["end_date"] >= start - pd.Timedelta(days=PRE_DAYS)),
            "sku",
        ]
    )
    cands = [s for s in cands if s not in busy] or cands
    cat = prod.loc[sku, "category"]
    same = [s for s in cands if prod.loc[s, "category"] == cat]
    pool = same or cands
    return min(pool, key=lambda s: abs(prod.loc[s, "list_price"] - prod.loc[sku, "list_price"]))


def run(tables: dict, panel: pd.DataFrame, promo_id: str) -> PostMortem:
    p = tables["fact_promo"].set_index("promo_id").loc[promo_id]
    start, end = pd.Timestamp(p["start_date"]), pd.Timestamp(p["end_date"])
    ctrl = pick_control(tables, p["sku"], p["channel_id"], start, panel)
    ch = panel[panel["channel_id"] == p["channel_id"]]
    pre = (ch["date"] >= start - pd.Timedelta(days=PRE_DAYS)) & (ch["date"] < start)
    during = (ch["date"] >= start) & (ch["date"] <= end)
    t, c = ch["sku"] == p["sku"], ch["sku"] == ctrl
    clean_pre_t = ch.loc[t & pre, "clean_units"].dropna()
    pre_t = clean_pre_t.mean() if len(clean_pre_t) >= 7 else ch.loc[t & pre, "units"].mean()
    pre_c = ch.loc[c & pre, "units"].mean()
    promo_t, promo_c = ch.loc[t & during, "units"].mean(), ch.loc[c & during, "units"].mean()
    lift = (promo_t / pre_t) / (promo_c / pre_c) - 1
    days = int((end - start).days + 1)
    actual = promo_t * days
    cf = actual / (1 + lift)
    window = (ch["date"] >= start - pd.Timedelta(days=PRE_DAYS)) & (
        ch["date"] <= end + pd.Timedelta(days=14)
    )
    s = ch.loc[window & (t | c), ["date", "sku", "units"]].pivot(
        index="date", columns="sku", values="units"
    )
    s = s / s.loc[s.index < start].mean() * 100  # index: pre-period = 100
    return PostMortem(
        dict(p, promo_id=promo_id),
        ctrl,
        float(lift),
        float(actual),
        float(cf),
        float(actual - cf),
        float(pre_t),
        float(pre_c),
        float(promo_t),
        float(promo_c),
        s,
    )


def leadership_summary(
    pm: PostMortem, names: dict, channels: dict, sim_profit: float | None
) -> str:
    p = pm.promo
    facts = {
        "promo": pm.promo["promo_id"],
        "product": names[p["sku"]],
        "channel": channels[p["channel_id"]],
        "dates": f"{p['start_date']:%d %b %Y} to {p['end_date']:%d %b %Y}",
        "discount": f"{p['discount_pct']:.0%}",
        "funding": f"Banana {p['banana_share']:.0%}, vendor {p['vendor_share']:.0%}, platform {p['platform_share']:.0%}",
        "measured_lift": f"{pm.lift:+.0%}",
        "units_sold": f"{pm.actual_units:,.0f}",
        "units_without_promo": f"{pm.counterfactual_units:,.0f}",
        "extra_units": f"{pm.incremental_units:,.0f}",
        "control_product": names[pm.control_sku],
        "estimated_profit_to_banana": None
        if sim_profit is None
        else ("−" if sim_profit < 0 else "") + f"SGD {abs(sim_profit):,.0f}",
    }
    if llm.available():
        try:
            return llm.complete(
                "Write a one-page summary for leadership about this promo, in plain short English. "
                "Sections: Result, Numbers, Caveats, Recommendation. Use only these numbers and do not "
                f"add new ones:\n{facts}",
                "You write clear, honest business summaries.",
                max_tokens=1500,
                purpose="postmortem",
            )
        except llm.LLMError:
            pass
    verdict = "made money" if (sim_profit or 0) >= 0 else "lost money"
    rec = (
        "Repeat it with the same funding split."
        if verdict == "made money"
        else "Do not repeat it as is. Ask the vendor or platform to fund more, or use a smaller discount."
    )
    return f"""**Result.** The {facts["discount"]} promo on the {facts["product"]} on {facts["channel"]} ({facts["dates"]}) lifted units by {facts["measured_lift"]}. After all effects, it {verdict} for Banana ({facts["estimated_profit_to_banana"]}).

**Numbers.**
- Units sold during the promo: {facts["units_sold"]}
- Units we would have sold anyway: about {facts["units_without_promo"]}
- Extra units: about {facts["extra_units"]}
- Funding: {facts["funding"]}

**Caveats.** We compare against the {facts["control_product"]} on the same channel, so the result assumes both products would have moved together without the promo. The extra units include sales taken from other channels and early buying; the profit figure accounts for both.

**Recommendation.** {rec}"""
