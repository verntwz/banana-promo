"""Post-mortem page: what did a past promo really do?"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import llm, ui
from app.data_access import load_truth
from app.postmortem import leadership_summary, run
from app.simulator import ScenarioInput, run_scenario

ui.setup_page("Post-mortem")
st.title("Post-mortem")
st.markdown(
    '<p class="muted">Pick a past promo. We measure its real lift against a similar product on '
    "the same channel (difference-in-differences), then write a one-page summary for leadership. "
    "The numbers come from code; the language model only writes the words.</p>",
    unsafe_allow_html=True,
)
if not ui.data_ready():
    st.stop()
m = ui.get_models()
P, C = ui.product_labels(m), ui.channel_labels(m)
names = {k: v.split(" (")[0] for k, v in P.items()}
promos = m.tables["fact_promo"].sort_values("start_date", ascending=False)
truth = {t["promo_id"]: t for t in (load_truth() or {}).get("promos", [])}
labels = {
    r.promo_id: f"{r.promo_id} · {names[r.sku]} · {C[r.channel_id]} · {r.start_date:%d %b %Y} · {r.discount_pct:.0%}"
    for r in promos.itertuples(index=False)
}
pid = st.selectbox("Promo", list(labels), format_func=labels.get)

pm = run(m.tables, m.panel, pid)
p = pm.promo
sim = run_scenario(
    m,
    ScenarioInput(
        p["sku"],
        p["channel_id"],
        p["start_date"],
        p["end_date"],
        p["discount_pct"],
        p["banana_share"],
        p["vendor_share"],
        p["platform_share"],
        p["fixed_cost"],
    ),
)
k = st.columns(4)
ui.kpi(k[0], "Measured lift", f"{pm.lift:+.0%}", f"vs control: {names[pm.control_sku]}")
ui.kpi(
    k[1],
    "Extra units",
    ui.units(pm.incremental_units, True),
    f"{pm.actual_units:,.0f} sold in total",
)
ui.kpi(k[2], "Profit to Banana", ui.sgd(sim.breakdown.promo_profit), "Simulator, after all effects")
t = truth.get(pid)
ui.kpi(
    k[3],
    "True extra units",
    "n/a" if t is None else ui.units(t["gross_incremental_units"], True),
    "from the data generator (check)",
)
st.write("")
left, right = st.columns([1.3, 1])
with left:
    fig = go.Figure()
    for sku, color in [(p["sku"], ui.GOLD), (pm.control_sku, "#1A73E8")]:
        fig.add_scatter(
            x=pm.series.index, y=pm.series[sku], name=names[sku], line=dict(color=color, width=2.5)
        )
    fig.add_vrect(
        x0=p["start_date"],
        x1=p["end_date"] + pd.Timedelta(hours=23),
        fillcolor="rgba(232,181,0,.15)",
        line_width=0,
        annotation_text="promo",
    )
    fig.update_layout(
        height=360,
        plot_bgcolor="white",
        margin=dict(l=10, r=10, t=30, b=10),
        yaxis_title="Units (pre-promo average = 100)",
        legend=dict(orientation="h", y=1.12),
    )
    st.plotly_chart(fig, width="stretch")
    st.caption(
        "Both products are scaled so their 28 days before the promo average 100. "
        "The gap during the promo is the lift."
    )
with right, st.container(border=True):
    st.markdown("#### Summary for leadership")
    st.caption(
        "Written by "
        + ("the language model" if llm.available() else "a template (no LLM configured)")
    )
    st.markdown(leadership_summary(pm, names, C, sim.breakdown.promo_profit))
