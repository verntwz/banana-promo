"""Promo Simulator page."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import demo, ui
from app.calendar_util import rule_based_event
from app.components import d3graph, tour
from app.data_access import load_truth
from app.simulator import ScenarioInput, default_vendor, run_scenario

ui.setup_page("Promo Simulator")
h1, h2 = st.columns([6, 1.3], vertical_alignment="bottom")
with h1:
    ui.hero(
        "Promo Simulator",
        "Is this promo worth it?",
        "See the profit to Banana after every effect: sales you would make anyway, sales taken "
        "from other channels, early buying, accessories, and who pays.",
    )
if h2.button(
    "Take the tour",
    type="primary",
    width="stretch",
    key="tour_btn",
    help="A one-minute guided walk through this page.",
):
    st.session_state["tour_force"] = True
    st.session_state["tour_nonce"] = st.session_state.get("tour_nonce", 0) + 1

if not ui.data_ready():
    st.stop()
demo.welcome("simulator")
m = ui.get_models()
P, C, V = ui.product_labels(m), ui.channel_labels(m), ui.vendor_labels(m)
promos = m.tables["fact_promo"]
TRUTH = load_truth() or {}
truth = {t["promo_id"]: t for t in TRUTH.get("promos", [])}


def next_mega_event(after: pd.Timestamp) -> pd.Timestamp:
    for k in range(1, 400):
        d = after + pd.Timedelta(days=k)
        if rule_based_event(d) in ("9.9", "10.10", "11.11", "12.12"):
            return d
    return after + pd.Timedelta(days=14)


def promo_label(r) -> str:
    t = truth.get(r.promo_id)
    tag = "" if t is None else (" · lost money" if t["promo_profit"] < 0 else " · made money")
    return (
        f"{r.promo_id} · {P[r.sku].split(' (')[0]} · {C[r.channel_id]} · "
        f"{r.start_date:%d %b %Y} · {r.discount_pct:.0%}{tag}"
    )


# ---------------------------------------------------------------- state and presets
ss = st.session_state
if "sim_init" not in ss:
    start = next_mega_event(m.last_date)
    ss.update(
        sim_init=True,
        sku="BBD",
        channel="OM",
        start=start.date(),
        end=start.date(),
        discount=20,
        banana=100,
        vendor=0,
        fixed=3000,
        preset="A new promo",
    )
    ss.setdefault("saved", [])

preset_options = ["A new promo"] + [promo_label(r) for r in promos.itertuples(index=False)]
losers = [
    promo_label(r)
    for r in promos.itertuples(index=False)
    if r.promo_id in set(TRUTH.get("loses_money_despite_volume", []))
]


def apply_preset():
    label = ss.preset
    if label == "A new promo":
        return
    pid = label.split(" · ")[0]
    r = promos.set_index("promo_id").loc[pid]
    ss.update(
        sku=r["sku"],
        channel=r["channel_id"],
        start=r["start_date"].date(),
        end=r["end_date"].date(),
        discount=int(round(r["discount_pct"] * 100)),
        banana=int(round(r["banana_share"] * 100)),
        vendor=int(round(r["vendor_share"] * 100)),
        fixed=int(r["fixed_cost"]),
    )


def fix_shares():
    if ss.channel == "BSO":
        ss.banana, ss.vendor = 100, 0
    ss.vendor = min(ss.vendor, 100 - ss.banana)


# ---------------------------------------------------------------- layout
left, right = st.columns([1.25, 2.4], gap="medium")
with left:
    with st.container(key="tour_plan"):
        st.markdown('<p class="card-title">Your plan</p>', unsafe_allow_html=True)
        st.selectbox(
            "Start from",
            preset_options,
            key="preset",
            on_change=apply_preset,
            help="Load a past promo to replay it, or plan a new one.",
        )
        if losers:
            st.caption(
                f"Try a past promo marked *lost money*: {len(losers)} of them grew "
                "units by 25% or more and still lost money."
            )
        st.selectbox("Product", list(P), format_func=P.get, key="sku")
        st.selectbox("Channel", list(C), format_func=C.get, key="channel", on_change=fix_shares)
        vendor = default_vendor(m, ss.sku, ss.channel)
        st.text_input("Vendor (seller on this channel)", V.get(vendor, vendor), disabled=True)
        c1, c2 = st.columns(2)
        c1.date_input("Start", key="start", format="DD/MM/YYYY")
        c2.date_input("End", key="end", format="DD/MM/YYYY")
        st.slider("Discount", 0, 30, key="discount", format="%d%%")
    with st.container(key="tour_funding"):
        st.markdown('<p class="card-title">Who pays?</p>', unsafe_allow_html=True)
        own = ss.channel == "BSO"
        st.slider("Banana", 0, 100, key="banana", format="%d%%", disabled=own, on_change=fix_shares)
        st.slider("Vendor", 0, 100, key="vendor", format="%d%%", disabled=own, on_change=fix_shares)
        platform = max(0, 100 - ss.banana - ss.vendor)
        st.slider(
            "Platform voucher (the rest)",
            0,
            100,
            value=platform,
            format="%d%%",
            disabled=True,
            help="The three shares always add to 100%.",
        )
        ui.funding_bar(ss.banana, ss.vendor, platform)
        if own:
            st.caption("Banana Store Online has no vendor or platform. Banana pays 100%.")
        st.number_input("Fixed cost (ads, placement fees), SGD", 0, 100_000, step=500, key="fixed")

if ss.end < ss.start:
    right.error("The end date is before the start date.")
    st.stop()

inp = ScenarioInput(
    sku=ss.sku,
    channel_id=ss.channel,
    start_date=ss.start,
    end_date=ss.end,
    discount=ss.discount / 100,
    banana_share=ss.banana / 100,
    vendor_share=ss.vendor / 100,
    platform_share=platform / 100,
    fixed_cost=float(ss.fixed),
    vendor_id=vendor,
)
res = run_scenario(m, inp)
b = res.breakdown
vol_pct = 100 * b.gross_incremental_units / max(b.baseline_units, 1e-9)
name = P[ss.sku].split(" (")[0]

with right:
    with st.container(key="tour_verdict"):
        ui.verdict(
            b.promo_profit,
            b.roi,
            b.gross_incremental_units,
            vol_pct,
            banana_share=inp.banana_share,
            baseline_units=b.baseline_units,
            discount=inp.discount,
        )
    with st.container(key="tour_kpis"):
        k = st.columns(4)
        ui.kpi(
            k[0],
            "Extra units",
            ui.units(b.gross_incremental_units, sign=True),
            f"{vol_pct:.0f}% above baseline",
        )
        ui.kpi(
            k[1],
            "Truly new units",
            ui.units(b.net_incremental_units, sign=True),
            "after other channels and early buying",
        )
        ui.kpi(
            k[2],
            "Discount cost",
            ui.sgd(b.discount_cost_banana),
            f"Banana's {inp.banana_share:.0%} share",
            tone="cost",
        )
        be = res.break_even
        ui.kpi(
            k[3],
            "Break-even",
            "None" if be is None else f"{be:.1%}",
            ("loses money at any discount" if b.promo_profit < 0 else "makes money at any discount")
            if be is None
            else "the discount where profit is zero",
            tone="neutral",
        )
    st.write("")
    tabs_box = st.container(key="tour_tabs")
    tabs_box.markdown('<p class="card-title">Where the money goes</p>', unsafe_allow_html=True)
    t1, t2, t3, t4, t5 = tabs_box.tabs(
        ["Bridge", "By discount", "Impact map", "Assumptions", "Daily forecast"]
    )
    with t1:
        st.plotly_chart(ui.waterfall(b), width="stretch", theme=None)
        st.caption(
            "Start from the margin Banana would make with no promo. Blue bars add money, "
            f"orange bars cost money. Promo profit = margin with promo − no-promo margin = **{ui.sgd(b.promo_profit)}**."
        )
    with t2:
        st.plotly_chart(
            ui.profit_curve(res.curve, inp.discount, res.break_even), width="stretch", theme=None
        )
        best = res.curve.loc[res.curve["promo_profit"].idxmax()]
        st.caption(
            f"With this funding split, the most profitable discount in 0–30% is "
            f"**{best['discount']:.0%}** ({ui.sgd(best['promo_profit'])})."
        )
    with t3:
        nodes = [
            {
                "id": "c",
                "label": f"{name} on {C[ss.channel]}",
                "kind": "center",
                "side": 0,
                "sub": f"{ui.units(b.gross_incremental_units, True)} units",
                "value": b.gross_incremental_units,
                "tooltip": f"<b>{name}</b> on {C[ss.channel]}<br>Baseline {b.baseline_units:,.0f} → "
                f"promo {b.promo_units:,.0f} units",
            }
        ]
        links = []
        if b.cannibalised_channel_units > 0:
            nodes.append(
                {
                    "id": "ch",
                    "label": "Other channels",
                    "kind": "loss",
                    "side": -1,
                    "sub": ui.units(-b.cannibalised_channel_units),
                    "value": b.cannibalised_channel_units,
                    "tooltip": "Shoppers who would have bought the same product on another channel.",
                }
            )
            links.append(
                {
                    "source": "ch",
                    "target": "c",
                    "value": b.cannibalised_channel_units,
                    "kind": "loss",
                    "animate": True,
                }
            )
        if b.cannibalised_substitute_units > 0:
            subs = ", ".join(P[s].split(" (")[0] for s in res.flows["subs"])
            nodes.append(
                {
                    "id": "sub",
                    "label": subs,
                    "kind": "loss",
                    "side": -1,
                    "sub": ui.units(-b.cannibalised_substitute_units),
                    "value": b.cannibalised_substitute_units,
                    "tooltip": "Shoppers who switched from a similar Banana product.",
                }
            )
            links.append(
                {
                    "source": "sub",
                    "target": "c",
                    "value": b.cannibalised_substitute_units,
                    "kind": "loss",
                    "animate": True,
                }
            )
        if b.pull_forward_units > 0:
            nodes.append(
                {
                    "id": "pf",
                    "label": "Next 14 days",
                    "kind": "loss",
                    "side": -1,
                    "sub": ui.units(-b.pull_forward_units),
                    "value": b.pull_forward_units,
                    "tooltip": "Shoppers who bought early. Sales dip after the promo.",
                }
            )
            links.append(
                {
                    "source": "pf",
                    "target": "c",
                    "value": b.pull_forward_units,
                    "kind": "loss",
                    "animate": True,
                }
            )
        for acc, u in res.flows["halo"].items():
            if u > 0.5:
                nodes.append(
                    {
                        "id": acc,
                        "label": P[acc].split(" (")[0],
                        "kind": "gain",
                        "side": 1,
                        "sub": ui.units(u, True),
                        "value": u,
                        "tooltip": "Accessory sold together with the extra devices.",
                    }
                )
                links.append(
                    {"source": "c", "target": acc, "value": u, "kind": "gain", "animate": True}
                )
        nodes.append(
            {
                "id": "new",
                "side": -1,
                "label": "Truly new buyers",
                "kind": "gain" if b.net_incremental_units >= 0 else "loss",
                "sub": ui.units(b.net_incremental_units, True),
                "value": abs(b.net_incremental_units),
                "tooltip": "Extra units that did not come from somewhere else.",
            }
        )
        links.append(
            {
                "source": "new",
                "target": "c",
                "value": abs(b.net_incremental_units),
                "kind": "gain",
                "animate": True,
            }
        )
        st.caption(
            "Where do the extra units come from? Left: the sources of the extra units. Orange ones are "
            "sales Banana would have made anyway. Right: accessories sold with the extra devices. "
            "Drag the circles. Hover for details."
        )
        d3graph.render(nodes, links, height=440)
    with t4:
        st.dataframe(res.assumptions, hide_index=True, width="stretch")
        st.caption(
            "Every rate is measured on past promos. See the Validation page for how close "
            "these methods get to the true values."
        )
    with t5:
        d = res.daily.copy()
        fig = go.Figure()
        fig.add_bar(
            x=d["date"],
            y=d["baseline_units"],
            name="Baseline",
            marker_color="#D1D1D6",
            marker_cornerradius=4,
        )
        fig.add_bar(
            x=d["date"],
            y=d["promo_units"] - d["baseline_units"],
            name="Extra from promo",
            marker_color=ui.BLUE,
            marker_cornerradius=4,
        )
        fig.update_layout(
            barmode="stack",
            height=320,
            margin=dict(l=8, r=8, t=24, b=8),
            legend=dict(orientation="h", y=1.12),
        )
        st.plotly_chart(fig, width="stretch", theme=None)

    c1, c2 = st.columns([1, 2])
    if c1.container(key="tour_save").button("Save for comparison", width="stretch"):
        label = f"{name} · {C[ss.channel]} · {ss.discount}% · Banana {ss.banana}%"
        ss.saved = (ss.saved + [{"label": label, "inputs": inp}])[-3:]
        c2.success(f"Saved. {len(ss.saved)} of 3 scenarios on the Compare page.")
    t = truth.get(ss.preset.split(" · ")[0]) if ss.preset != "A new promo" else None
    if t is not None:
        with st.expander("How did this past promo really do? (true value from the data generator)"):
            st.write(
                f"True promo profit: **{ui.sgd(t['promo_profit'])}** · true extra units: "
                f"**{t['gross_incremental_units']:,.0f}** · Simulator estimate: "
                f"**{ui.sgd(b.promo_profit)}**."
            )

tour.run(
    tour.SIMULATOR_STEPS,
    "simulator",
    force=ss.pop("tour_force", False),
    nonce=ss.get("tour_nonce", 0),
)
