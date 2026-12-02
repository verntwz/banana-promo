"""Validation: do the methods find the true effects that the generator planted?"""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import ui
from app.data_access import load_truth

ui.setup_page("Validation")
st.title("Validation")
st.markdown(
    '<p class="muted">The data is synthetic, so we know the true effects. This page puts '
    "each estimate next to the truth, errors included. If the methods find the planted "
    "effects here, we can trust them more on real data.</p>",
    unsafe_allow_html=True,
)
if not ui.data_ready():
    st.stop()
m = ui.get_models()
truth = load_truth()
if truth is None:
    st.warning("ground_truth.json is missing. Run `make data`.")
    st.stop()


@st.cache_data(show_spinner="Replaying every past promo through the Simulator…")
def replay(_key: str) -> pd.DataFrame:
    from app.simulator import replay_past_promos

    return replay_past_promos(m)


# ---------------------------------------------------------------- headline
rp = replay(truth["end_date"] + str(len(m.panel)))
same_sign = (np.sign(rp["estimated_profit"]) == np.sign(rp["true_profit"])).mean()
el = m.elasticity.dropna(subset=["estimate"]).copy()
el["truth"] = [
    truth["elasticity_by_category_channel"][f"{c}|{ch}"]
    for c, ch in zip(el["category"], el["channel_id"], strict=True)
]
el["error_pct"] = 100 * (el["estimate"] / el["truth"] - 1)
el_om = el[el["channel_id"] != "BSO"]
k = st.columns(4)
ui.kpi(
    k[0],
    "Right call on past promos",
    f"{same_sign:.0%}",
    "Simulator says make/lose money and the truth agrees",
)
ui.kpi(
    k[1],
    "Elasticity error",
    f"{el_om['error_pct'].abs().median():.0f}%",
    "median absolute error, all categories",
)
ui.kpi(
    k[2],
    "Forecast error (WAPE)",
    f"{m.backtest['wape_lgbm']:.1%}",
    f"vs {m.backtest['wape_naive']:.1%} for seasonal-naive",
)
cc = m.rates["cross_channel_cannibalisation"]["estimate"]
ui.kpi(
    k[3],
    "Cross-channel loss",
    f"{cc:.0%}",
    f"true value {truth['cross_channel_cannibalisation']:.0%}",
)
st.write("")

t1, t2, t3, t4 = st.tabs(
    [
        "Elasticity",
        "Cannibalisation, pull-forward, halo",
        "Baseline forecast",
        "Simulator on past promos",
    ]
)
with t1:
    names = {"OM": "OrangeMart", "KM": "KiwiMall"}
    fig = go.Figure()
    for ch, color in [("OM", ui.GOLD), ("KM", "#1A73E8")]:
        d = el[el["channel_id"] == ch]
        fig.add_scatter(
            x=d["category"],
            y=d["estimate"],
            mode="markers",
            name=f"Estimate · {names[ch]}",
            marker=dict(size=12, color=color),
            error_y=dict(
                type="data",
                symmetric=False,
                array=d["ci_high"] - d["estimate"],
                arrayminus=d["estimate"] - d["ci_low"],
                color=color,
            ),
        )
        fig.add_scatter(
            x=d["category"],
            y=d["truth"],
            mode="markers",
            name=f"True · {names[ch]}",
            marker=dict(size=14, symbol="line-ew-open", color=ui.INK, line=dict(width=3)),
        )
    fig.update_layout(
        height=420,
        plot_bgcolor="white",
        margin=dict(l=10, r=10, t=20, b=10),
        yaxis_title="Elasticity (units % change per 1% price change)",
        legend=dict(orientation="h", y=1.12),
    )
    st.plotly_chart(fig, width="stretch")
    st.caption(
        "Dots with bars: estimate and 95% interval. Black dashes: true value. "
        "Banana Store Online shares the OrangeMart slope in this model. Service has no promos, so it has no estimate."
    )
    show = el[el["channel_id"] != "BSO"][
        [
            "category",
            "channel_id",
            "estimate",
            "ci_low",
            "ci_high",
            "truth",
            "error_pct",
            "n_promos",
        ]
    ]
    st.dataframe(show.round(2), hide_index=True, width="stretch")
    km = el[el.channel_id == "KM"]["estimate"].sum() / el[el.channel_id == "OM"]["estimate"].sum()
    st.markdown(
        f"KiwiMall price sensitivity vs OrangeMart: estimated **{km:.2f}×**, "
        f"true **{truth['kiwimall_elasticity_multiplier']:.2f}×**."
    )

with t2:
    rows = []
    for key, label in [
        ("cross_channel_cannibalisation", "Units taken from other channels"),
        ("substitute_cannibalisation", "Units taken from substitutes"),
        ("pull_forward_rate", "Pull-forward (next 14 days)"),
    ]:
        r = m.rates[key]
        rows.append(
            {
                "Effect": label,
                "Estimate": r["estimate"],
                "Low": r["ci_low"],
                "High": r["ci_high"],
                "True": truth[key],
                "Promos used": r["n"],
            }
        )
    true_attach = {}
    for a in truth["attach_rates"]:
        true_attach.setdefault(a["accessory_sku"], a["attach_rate"])
    P = ui.product_labels(m)
    for a in m.rates["attach_rates"]:
        rows.append(
            {
                "Effect": f"Attach rate: {P[a['accessory_sku']].split(' (')[0]}",
                "Estimate": a["estimate"],
                "Low": a["ci_low"],
                "High": a["ci_high"],
                "True": true_attach.get(a["accessory_sku"]),
                "Promos used": a["n"],
            }
        )
    df = pd.DataFrame(rows)
    df["Inside interval"] = np.where(
        (df["True"] >= df["Low"]) & (df["True"] <= df["High"]), "✅ yes", "❌ no"
    )
    fig = go.Figure()
    fig.add_scatter(
        y=df["Effect"],
        x=df["Estimate"],
        mode="markers",
        name="Estimate",
        marker=dict(size=12, color=ui.GOLD),
        error_x=dict(
            type="data",
            symmetric=False,
            array=df["High"] - df["Estimate"],
            arrayminus=df["Estimate"] - df["Low"],
            color=ui.GOLD,
        ),
    )
    fig.add_scatter(
        y=df["Effect"],
        x=df["True"],
        mode="markers",
        name="True",
        marker=dict(size=14, symbol="line-ns-open", color=ui.INK, line=dict(width=3)),
    )
    fig.update_layout(
        height=420,
        plot_bgcolor="white",
        margin=dict(l=10, r=10, t=20, b=10),
        xaxis_tickformat=".0%",
        legend=dict(orientation="h", y=1.1),
    )
    fig.update_yaxes(autorange="reversed")
    st.plotly_chart(fig, width="stretch")
    st.dataframe(
        df.style.format(
            {"Estimate": "{:.1%}", "Low": "{:.1%}", "High": "{:.1%}", "True": "{:.1%}"}
        ),
        hide_index=True,
        width="stretch",
    )
    st.caption(
        "Honest note: pull-forward and attach rates are small effects hidden in daily noise, so their "
        "intervals are wide. Cross-channel loss and elasticity are measured well."
    )

with t3:
    bt = m.backtest
    c1, c2 = st.columns(2)
    ui.kpi(
        c1,
        "All clean days",
        f"LightGBM {bt['wape_lgbm']:.1%}",
        f"Seasonal-naive {bt['wape_naive']:.1%}",
    )
    ui.kpi(
        c2,
        "Event days only",
        f"LightGBM {bt['wape_lgbm_event_days']:.1%}",
        f"Seasonal-naive {bt['wape_naive_event_days']:.1%}",
    )
    st.caption(
        f"Trained on data up to {bt['origin']}, then forecast {bt['horizon_days']} days ahead with no "
        f"peeking. Scored on {bt['rows_scored']:,} days with no promo effects. WAPE = total absolute "
        f"error ÷ total units. Lower is better. Forecast bias: {bt['bias_lgbm']:+.1%}."
    )

with t4:
    rp["result"] = np.where(
        np.sign(rp["estimated_profit"]) == np.sign(rp["true_profit"]), "Right call", "Wrong call"
    )
    fig = go.Figure()
    for res, color in [("Right call", ui.GREEN), ("Wrong call", ui.RED)]:
        d = rp[rp["result"] == res]
        fig.add_scatter(
            x=d["true_profit"],
            y=d["estimated_profit"],
            mode="markers",
            name=res,
            marker=dict(size=10, color=color, opacity=0.8),
            text=d["promo_id"],
            hovertemplate="%{text}<br>True SGD %{x:,.0f}<br>Estimated SGD %{y:,.0f}<extra></extra>",
        )
    lo, hi = (
        float(min(rp["true_profit"].min(), rp["estimated_profit"].min())),
        float(max(rp["true_profit"].max(), rp["estimated_profit"].max())),
    )
    fig.add_scatter(
        x=[lo, hi], y=[lo, hi], mode="lines", line=dict(dash="dash", color=ui.GREY), name="Perfect"
    )
    fig.add_hline(y=0, line_color="#ccc")
    fig.add_vline(x=0, line_color="#ccc")
    fig.update_layout(
        height=460,
        plot_bgcolor="white",
        margin=dict(l=10, r=10, t=20, b=10),
        xaxis_title="True promo profit (SGD)",
        yaxis_title="Simulator estimate (SGD)",
        legend=dict(orientation="h", y=1.1),
    )
    st.plotly_chart(fig, width="stretch")
    err = (rp["estimated_profit"] - rp["true_profit"]).abs()
    st.caption(
        f"Each dot is a past promo. The Simulator made the right make-or-lose call on {same_sign:.0%} of "
        f"them. Median profit error: {ui.sgd(err.median())}."
    )
