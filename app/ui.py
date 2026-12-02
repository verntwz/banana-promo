"""Shared UI helpers: style, cached models, formatting and charts."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import config

GREEN, RED, GOLD, GREY, INK = "#1E8E3E", "#D93025", "#E8B500", "#8A8F98", "#1F2328"

CSS = """
<style>
  .block-container { padding-top: 2rem; max-width: 1250px; }
  h1, h2, h3 { letter-spacing: -0.01em; }
  .verdict { border-radius: 14px; padding: 18px 22px; margin: 4px 0 14px 0; color: #fff; }
  .verdict.good { background: linear-gradient(135deg, #1E8E3E, #2EA44F); }
  .verdict.bad  { background: linear-gradient(135deg, #C5221F, #E8453C); }
  .verdict .big { font-size: 1.5rem; font-weight: 700; line-height: 1.2; }
  .verdict .small { font-size: 0.98rem; opacity: 0.95; margin-top: 4px; }
  .kpi { background: #FBF7EA; border: 1px solid #F0E6C4; border-radius: 12px; padding: 12px 14px; height: 100%; }
  .kpi .label { font-size: 0.8rem; color: #6B6F76; text-transform: uppercase; letter-spacing: .04em; }
  .kpi .value { font-size: 1.35rem; font-weight: 700; color: #1F2328; margin-top: 2px; }
  .kpi .hint { font-size: 0.8rem; color: #6B6F76; margin-top: 2px; }
  .pill { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 0.8rem;
          background: #FFF3C4; color: #7A5B00; margin-right: 6px; }
  .muted { color: #6B6F76; font-size: 0.9rem; }
  div[data-testid="stSidebarNav"] { padding-top: .5rem; }
</style>
"""


def setup_page(title: str) -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def sgd(x: float, sign: bool = False) -> str:
    s = f"SGD {abs(x):,.0f}"
    if x < 0:
        return "−" + s
    return ("+" + s) if sign and x > 0 else s


def units(x: float, sign: bool = False) -> str:
    s = f"{abs(x):,.0f}"
    if x < 0:
        return "−" + s
    return ("+" + s) if sign and x > 0 else s


def kpi(col, label: str, value: str, hint: str = "") -> None:
    col.markdown(
        f'<div class="kpi"><div class="label">{label}</div><div class="value">{value}</div>'
        f'<div class="hint">{hint}</div></div>',
        unsafe_allow_html=True,
    )


def verdict(profit: float, roi: float | None, extra_units: float, volume_pct: float) -> None:
    good = profit >= 0
    roi_txt = "no cost to Banana" if roi is None else f"ROI {roi:+.0%}"
    head = f"Expected profit to Banana: {sgd(profit)} ({roi_txt})"
    if good:
        small = f"Worth running. Units grow by {volume_pct:.0f}% and the promo pays for itself."
    elif volume_pct >= 15:
        small = (
            f"Looks good on volume (+{volume_pct:.0f}% units, {units(extra_units)} extra), "
            "but it loses money after all effects."
        )
    else:
        small = "Not worth running at these terms. The cost is larger than the extra margin."
    st.markdown(
        f'<div class="verdict {"good" if good else "bad"}"><div class="big">{head}</div>'
        f'<div class="small">{small}</div></div>',
        unsafe_allow_html=True,
    )


@st.cache_resource(show_spinner="Training the forecast and estimating effects (first run only)…")
def get_models():
    from app.simulator import fit_models

    return fit_models()


def data_ready() -> bool:
    if config.db_path().exists():
        return True
    st.error("No data yet. Run `make data` in a terminal, then reload this page.")
    return False


def product_labels(m) -> dict[str, str]:
    p = m.tables["dim_product"]
    return {r.sku: f"{r.name} ({r.category})" for r in p.itertuples(index=False)}


def channel_labels(m) -> dict[str, str]:
    c = m.tables["dim_channel"]
    return dict(zip(c["channel_id"], c["name"], strict=True))


def vendor_labels(m) -> dict[str, str]:
    v = m.tables["dim_vendor"]
    return dict(zip(v["vendor_id"], v["name"], strict=True))


def _layout(fig: go.Figure, height: int = 400) -> go.Figure:
    fig.update_layout(
        height=height,
        margin=dict(l=10, r=10, t=30, b=10),
        plot_bgcolor="white",
        paper_bgcolor="white",
        font=dict(size=13, color=INK),
        hoverlabel=dict(font_size=13),
        showlegend=False,
    )
    fig.update_yaxes(gridcolor="#EEE", zerolinecolor="#BBB")
    return fig


def waterfall(b) -> go.Figure:
    steps = [
        ("Baseline margin", b.baseline_margin, "absolute"),
        ("Extra units margin", b.gross_incremental_margin, "relative"),
        ("Taken from other<br>channels & substitutes", -b.cannibalisation_margin, "relative"),
        ("Pull-forward", -b.pull_forward_margin, "relative"),
        ("Accessory halo", b.halo_margin, "relative"),
        ("Discount cost<br>(Banana share)", -b.discount_cost_banana, "relative"),
        ("Fixed cost<br>(Banana share)", -b.fixed_cost_banana, "relative"),
        ("Margin with promo", b.margin_with_promo, "total"),
    ]
    fig = go.Figure(
        go.Waterfall(
            x=[s[0] for s in steps],
            y=[s[1] for s in steps],
            measure=[s[2] for s in steps],
            text=[sgd(s[1], sign=s[2] == "relative") for s in steps],
            textposition="outside",
            cliponaxis=False,
            increasing=dict(marker=dict(color=GREEN)),
            decreasing=dict(marker=dict(color=RED)),
            totals=dict(marker=dict(color=GOLD)),
            connector=dict(line=dict(color="#CCC", dash="dot")),
            hovertemplate="%{x}<br>%{text}<extra></extra>",
        )
    )
    fig.add_hline(
        y=b.baseline_margin,
        line_dash="dash",
        line_color=GREY,
        annotation_text="no-promo margin",
        annotation_position="bottom right",
        annotation_font_color=GREY,
    )
    fig = _layout(fig, 440)
    fig.update_yaxes(title="SGD")
    return fig


def profit_curve(curve: pd.DataFrame, chosen: float, break_even: float | None) -> go.Figure:
    x = curve["discount"] * 100
    y = curve["promo_profit"]
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=x,
            y=y.clip(lower=0),
            fill="tozeroy",
            mode="none",
            fillcolor="rgba(30,142,62,.12)",
            hoverinfo="skip",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=x,
            y=y.clip(upper=0),
            fill="tozeroy",
            mode="none",
            fillcolor="rgba(217,48,37,.10)",
            hoverinfo="skip",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=x,
            y=y,
            mode="lines",
            line=dict(color=INK, width=3),
            hovertemplate="Discount %{x:.0f}%<br>Profit SGD %{y:,.0f}<extra></extra>",
        )
    )
    yc = float(
        pd.Series(y.values, index=curve["discount"].round(2)).get(round(chosen, 2), y.iloc[0])
    )
    fig.add_trace(
        go.Scatter(
            x=[chosen * 100],
            y=[yc],
            mode="markers+text",
            marker=dict(size=14, color=GOLD, line=dict(color=INK, width=2)),
            text=[f"Your plan: {chosen:.0%}"],
            textposition="top center",
            hovertemplate="Your plan<br>SGD %{y:,.0f}<extra></extra>",
        )
    )
    if break_even is not None and break_even <= 0.3:
        fig.add_vline(
            x=break_even * 100,
            line_dash="dash",
            line_color=GREY,
            annotation_text=f"Break-even {break_even:.1%}",
            annotation_position="top",
        )
    fig.add_hline(y=0, line_color="#999")
    fig = _layout(fig, 380)
    fig.update_xaxes(title="Discount (%)", ticksuffix="%")
    fig.update_yaxes(title="Promo profit to Banana (SGD)")
    return fig
