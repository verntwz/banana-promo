"""Compare up to 3 scenarios side by side."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import ui
from app.simulator import run_scenario

ui.setup_page("Compare")
st.title("Compare scenarios")
st.markdown(
    '<p class="muted">Put up to three promo plans side by side. Save plans from the '
    "Promo Simulator with <b>➕ Save for comparison</b>.</p>",
    unsafe_allow_html=True,
)
if not ui.data_ready():
    st.stop()
m = ui.get_models()
saved = st.session_state.get("saved", [])

if not saved:
    st.info("No saved scenarios yet. Here are three ways to fund the same promo, to show the idea.")
    from app.simulator import ScenarioInput

    start = m.last_date + pd.Timedelta(days=10)
    base = dict(
        sku="BP-8L",
        channel_id="OM",
        start_date=start,
        end_date=start + pd.Timedelta(days=2),
        discount=0.15,
        fixed_cost=4000,
    )
    saved = [
        {"label": "Banana pays all", "inputs": ScenarioInput(**base, banana_share=1.0)},
        {
            "label": "50 / 30 / 20 split",
            "inputs": ScenarioInput(**base, banana_share=0.5, vendor_share=0.3, platform_share=0.2),
        },
        {
            "label": "Vendor pays all",
            "inputs": ScenarioInput(**base, banana_share=0.0, vendor_share=1.0),
        },
    ]

results = [(s["label"], run_scenario(m, s["inputs"])) for s in saved]
cols = st.columns(len(results))
P, C = ui.product_labels(m), ui.channel_labels(m)
for col, (label, r) in zip(cols, results, strict=True):
    b, i = r.breakdown, r.inputs
    good = b.promo_profit >= 0
    with col.container(border=True):
        st.markdown(f"**{label}**")
        st.markdown(
            f'<span class="pill">{P[i.sku].split(" (")[0]}</span><span class="pill">{C[i.channel_id]}</span>'
            f'<span class="pill">{i.discount:.0%} off</span>',
            unsafe_allow_html=True,
        )
        color = ui.GREEN if good else ui.RED
        st.markdown(
            f'<div style="font-size:1.7rem;font-weight:700;color:{color}">{ui.sgd(b.promo_profit)}</div>'
            f'<div class="muted">profit to Banana · ROI {"n/a" if b.roi is None else f"{b.roi:+.0%}"}</div>',
            unsafe_allow_html=True,
        )
        st.write("")
        st.markdown(
            f"- Extra units: **{ui.units(b.gross_incremental_units, True)}**\n"
            f"- Truly new units: **{ui.units(b.net_incremental_units, True)}**\n"
            f"- Discount cost to Banana: **{ui.sgd(b.discount_cost_banana)}**\n"
            f"- Funding: Banana {i.banana_share:.0%} · Vendor {i.vendor_share:.0%} · Platform {i.platform_share:.0%}\n"
            f"- Break-even discount: **{'none' if r.break_even is None else f'{r.break_even:.1%}'}**"
        )

st.subheader("Profit against discount")
fig = go.Figure()
palette = [ui.GOLD, "#1A73E8", "#9334E6"]
for (label, r), c in zip(results, palette, strict=False):
    fig.add_scatter(
        x=r.curve["discount"] * 100,
        y=r.curve["promo_profit"],
        name=label,
        line=dict(color=c, width=3),
        hovertemplate=label + "<br>%{x:.0f}% → SGD %{y:,.0f}<extra></extra>",
    )
fig.add_hline(y=0, line_color="#999")
fig.update_layout(
    height=380,
    plot_bgcolor="white",
    margin=dict(l=10, r=10, t=20, b=10),
    legend=dict(orientation="h", y=1.12),
    xaxis_title="Discount (%)",
    yaxis_title="Promo profit (SGD)",
)
st.plotly_chart(fig, width="stretch")

st.subheader("Side by side")
rows = {}
for label, r in results:
    b = r.breakdown
    rows[label] = {
        "Baseline units": f"{b.baseline_units:,.0f}",
        "Promo units": f"{b.promo_units:,.0f}",
        "Extra margin": ui.sgd(b.gross_incremental_margin),
        "Lost to other channels & substitutes": ui.sgd(-b.cannibalisation_margin),
        "Lost to pull-forward": ui.sgd(-b.pull_forward_margin),
        "Halo margin": ui.sgd(b.halo_margin),
        "Discount cost (Banana)": ui.sgd(-b.discount_cost_banana),
        "Fixed cost (Banana)": ui.sgd(-b.fixed_cost_banana),
        "Promo profit": ui.sgd(b.promo_profit),
    }
st.dataframe(pd.DataFrame(rows), width="stretch")
if st.session_state.get("saved") and st.button("Clear saved scenarios"):
    st.session_state.saved = []
    st.rerun()
