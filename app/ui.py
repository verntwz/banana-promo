"""Shared UI helpers: style, cached models, formatting and charts."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

from app import config

# Apple-inspired palette: one blue accent, orange for costs, graphite for totals.
BLUE, ORANGE, GRAPHITE, INDIGO = "#0A66D6", "#E8780F", "#3A3A3C", "#5E5CE6"
GREEN, RED, GREY, INK, MUTED = "#248A3D", "#C4161C", "#8E8E93", "#1D1D1F", "#6E6E73"
GOLD = BLUE  # older name for the accent, kept for pages that use it
FONT = "Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"

# One chart style for every Plotly chart in the app.
pio.templates["banana"] = go.layout.Template(
    layout=dict(
        font=dict(family=FONT, size=13, color=INK),
        colorway=[BLUE, ORANGE, INDIGO, GREEN, GREY, RED],
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        hoverlabel=dict(font=dict(family=FONT, size=13), bgcolor="white", bordercolor="#E5E5EA"),
        xaxis=dict(
            showgrid=False,
            zeroline=False,
            showline=False,
            ticks="",
            tickfont=dict(color=MUTED, size=12),
            title=dict(font=dict(color=MUTED, size=12)),
        ),
        yaxis=dict(
            gridcolor="#E5E5EA",
            zeroline=False,
            showline=False,
            ticks="",
            tickfont=dict(color=MUTED, size=12),
            title=dict(font=dict(color=MUTED, size=12)),
        ),
        legend=dict(font=dict(color="#424245", size=12), bgcolor="rgba(0,0,0,0)"),
    )
)
pio.templates.default = "plotly_white+banana"

CSS = """
<style>
  .block-container { padding-top: 3.5rem; padding-bottom: 5rem; max-width: 1200px; }
  h1, h2, h3, h4 { letter-spacing: -0.02em; color: #1D1D1F; }
  header[data-testid="stHeader"] { background: rgba(251,251,253,0.82); backdrop-filter: saturate(180%) blur(20px);
    -webkit-backdrop-filter: saturate(180%) blur(20px); border-bottom: 1px solid rgba(0,0,0,0.08); }
  .hero .eyebrow { margin: 0 0 6px; font-size: 17px; font-weight: 600; color: #0A66D6; }
  .hero h1 { margin: 0; padding: 0; font-size: clamp(36px, 5vw, 56px); line-height: 1.07; font-weight: 700; letter-spacing: -0.03em; }
  .hero .sub { margin: 14px 0 28px; font-size: clamp(17px, 2vw, 21px); line-height: 1.4; color: #6E6E73; max-width: 760px; }
  /* Cards: any container keyed card_*, plus the tour targets */
  [class*="st-key-card"], .st-key-tour_plan, .st-key-tour_funding, .st-key-tour_tabs, .st-key-copilot_settings {
    background: #FFFFFF; border-radius: 22px; padding: 24px; border: 0; }
  .card-title { margin: 0 0 4px !important; font-size: 22px !important; font-weight: 700; letter-spacing: -0.02em; color: #1D1D1F; }
  .verdict { background: #FFFFFF; border-radius: 22px; padding: 28px 32px; margin: 0 0 4px 0; }
  .verdict .tag { display: flex; align-items: center; gap: 8px; font-size: 15px; font-weight: 600; }
  .verdict .num { font-size: clamp(44px, 6vw, 72px); line-height: 1.05; font-weight: 800; letter-spacing: -0.04em; margin-top: 6px; }
  .verdict .sub { margin-top: 10px; font-size: 18px; line-height: 1.45; color: #424245; max-width: 680px; }
  .verdict.good .tag, .verdict.good .num { color: #248A3D; }
  .verdict.bad .tag, .verdict.bad .num { color: #C4161C; }
  .kpi { background: #FFFFFF; border-radius: 18px; padding: 18px 20px; height: 100%; }
  .kpi .label { font-size: 13px; font-weight: 600; color: #0A66D6; }
  .kpi.cost .label { color: #B35400; } .kpi.neutral .label { color: #6E6E73; }
  .kpi .value { font-size: clamp(22px, 1.9vw, 30px); white-space: nowrap; font-weight: 700; letter-spacing: -0.02em; color: #1D1D1F; margin-top: 4px; line-height: 1.15; }
  .kpi .value .cur { font-size: 0.5em; font-weight: 600; color: #6E6E73; margin-right: 4px; letter-spacing: 0; }
  .kpi .hint { font-size: 13px; color: #6E6E73; margin-top: 4px; }
  .pill { display: inline-block; padding: 5px 12px; border-radius: 980px; font-size: 13px; background: #F5F5F7; color: #1D1D1F; margin: 0 6px 6px 0; }
  .pill.warn { background: #FFF4E5; color: #8A4100; font-weight: 600; }
  .muted { color: #6E6E73; font-size: 15px; }
  .split { display: flex; height: 12px; border-radius: 6px; overflow: hidden; gap: 2px; margin: 6px 0 2px; }
  /* Tabs drawn as a segmented control */
  [data-testid="stTabs"] [role="tablist"] { gap: 2px; padding: 2px; border-radius: 10px; background: #E8E8ED;
    width: fit-content; max-width: 100%; overflow-x: auto; border: 0 !important; box-shadow: none !important; margin-bottom: 12px; }
  [data-testid="stTabs"] [role="tablist"]::before, [data-testid="stTabs"] [role="tablist"]::after { display: none !important; }
  [data-testid="stTab"] { border-radius: 8px; padding: 6px 14px; min-height: 34px; border: 0 !important; background: transparent; }
  [data-testid="stTab"][aria-selected="true"] { background: #FFFFFF; box-shadow: 0 1px 3px rgba(0,0,0,0.12); }
  [data-testid="stTab"] > div[data-rac] { display: none !important; }
  [data-testid="stTab"] p { font-size: 13px; font-weight: 500; color: #1D1D1F !important; }
  [data-testid="stTab"][aria-selected="true"] p { font-weight: 600; }
  /* Chat: the user's messages as blue bubbles on the right */
  div[data-testid="stChatMessage"] { background: #FFFFFF; border-radius: 22px; padding: 20px 24px; }
  div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
    background: #0A66D6; color: #FFFFFF; margin-left: auto; max-width: 75%; width: fit-content;
    border-radius: 22px 22px 6px 22px; padding: 10px 18px; }
  div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) p { color: #FFFFFF; font-size: 17px; }
  div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stChatMessageAvatarUser"] { display: none; }
  [data-testid="stChatInput"] { background: #FFFFFF !important; border-radius: 980px !important; border: 1px solid rgba(0,0,0,0.06) !important;
    box-shadow: 0 8px 30px rgba(0,0,0,0.10); }
  [data-testid="stBottomBlockContainer"], [data-testid="stBottom"] > div { background: transparent !important; }
  div[data-testid="stExpander"] details { border: 0; background: #F5F5F7; border-radius: 14px; }
  div[data-testid="stAlert"] { border-radius: 18px; }
</style>
"""


def setup_page(title: str) -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def hero(eyebrow: str, title: str, sub: str = "") -> None:
    """Page header: a blue eyebrow, a big title and a grey subtitle."""
    st.markdown(
        f'<div class="hero"><p class="eyebrow">{eyebrow}</p><h1>{title}</h1>'
        + (f'<p class="sub">{sub}</p>' if sub else '<div style="height:24px"></div>')
        + "</div>",
        unsafe_allow_html=True,
    )


def card(key: str):
    """A white rounded card (a keyed container styled by CSS)."""
    return st.container(key=f"card_{key}")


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


def kpi(col, label: str, value: str, hint: str = "", tone: str = "") -> None:
    """A stat tile. tone: '' (blue label), 'cost' (orange) or 'neutral' (grey)."""
    for cur in ("−SGD ", "SGD "):  # show the currency small, so the number fits
        if value.startswith(cur):
            value = f'{cur[:-4]}<span class="cur">SGD</span>{value[len(cur) :]}'
            break
    col.markdown(
        f'<div class="kpi {tone}"><div class="label">{label}</div><div class="value">{value}</div>'
        f'<div class="hint">{hint}</div></div>',
        unsafe_allow_html=True,
    )


_ICON_BAD = (
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v6M12 16.5v.5"/></svg>'
)
_ICON_GOOD = (
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/></svg>'
)


def verdict(
    profit: float,
    roi: float | None,
    extra_units: float,
    volume_pct: float,
    banana_share: float = 1.0,
    baseline_units: float = 0.0,
    discount: float = 0.0,
) -> None:
    good = profit >= 0
    roi_txt = "No cost to Banana." if roi is None else f"ROI {roi:+.0%}."
    if good:
        tag = "Worth running"
        sub = f"Units grow by {volume_pct:.0f}% and the promo pays for itself after every effect. {roi_txt}"
    elif volume_pct >= 15:
        tag = "Loses money after all effects"
        sub = (
            f"Units grow by {volume_pct:.0f}% ({units(extra_units, True)}), so it looks like a win on volume. "
            f"But Banana pays {banana_share:.0%} of a {discount:.0%} discount on every unit, including the "
            f"{baseline_units:,.0f} it would have sold anyway. {roi_txt}"
        )
    else:
        tag = "Not worth running at these terms"
        sub = f"The cost is larger than the extra margin. {roi_txt}"
    st.markdown(
        f'<div class="verdict {"good" if good else "bad"}"><div class="tag">{_ICON_GOOD if good else _ICON_BAD}{tag}</div>'
        f'<div class="num">{sgd(profit)}</div><div class="sub">Expected profit to Banana. {sub}</div></div>',
        unsafe_allow_html=True,
    )


def funding_bar(banana: float, vendor: float, platform: float) -> None:
    segs = [(banana, BLUE), (vendor, INDIGO), (platform, "#AEAEB2")]
    bar = "".join(f'<div style="flex:{v};background:{c}"></div>' for v, c in segs if v > 0)
    st.markdown(f'<div class="split" aria-hidden="true">{bar}</div>', unsafe_allow_html=True)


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
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=36, b=8), showlegend=False)
    return fig


def _k(x: float, sign: bool = False) -> str:
    """Compact money label for chart bars: 24.2k, +25.0k, −0.9k."""
    s = f"{abs(x) / 1000:,.1f}k" if abs(x) >= 1000 else f"{abs(x):,.0f}"
    return ("−" + s) if x < 0 else (("+" + s) if sign and x > 0 else s)


def waterfall(b) -> go.Figure:
    """Profit bridge with thin rounded bars: blue adds margin, orange costs it, graphite totals."""
    steps = [
        ("No promo", b.baseline_margin, "total"),
        ("Extra units", b.gross_incremental_margin, "step"),
        ("Other channels<br>& substitutes", -b.cannibalisation_margin, "step"),
        ("Early buying", -b.pull_forward_margin, "step"),
        ("Accessories", b.halo_margin, "step"),
        ("Discount<br>(Banana)", -b.discount_cost_banana, "step"),
        ("Fixed cost<br>(Banana)", -b.fixed_cost_banana, "step"),
        ("With promo", b.margin_with_promo, "total"),
    ]
    run, bases, heights, colors, texts = 0.0, [], [], [], []
    for _, v, kind in steps:
        if kind == "total":
            lo, hi, color, text = min(0, v), max(0, v), GRAPHITE, _k(v)
            run = v
        else:
            lo, hi = sorted((run, run + v))
            color, text = (BLUE if v >= 0 else ORANGE), _k(v, sign=True)
            run += v
        bases.append(lo)
        heights.append(max(hi - lo, abs(b.baseline_margin) * 0.006))
        colors.append(color)
        texts.append(text)
    fig = go.Figure(
        go.Bar(
            x=[s[0] for s in steps],
            y=heights,
            base=bases,
            marker=dict(color=colors, cornerradius=8),
            width=0.5,
            text=texts,
            textposition="outside",
            cliponaxis=False,
            constraintext="none",
            textfont=dict(size=12, color=INK),
            customdata=[sgd(v, sign=k == "step") for _, v, k in steps],
            hovertemplate="%{x}<br>%{customdata}<extra></extra>",
        )
    )
    fig.add_hline(y=b.baseline_margin, line_dash="dot", line_color=GREY, line_width=1)
    fig = _layout(fig, 420)
    fig.update_yaxes(tickprefix="SGD ", separatethousands=True, rangemode="tozero")
    return fig


def profit_curve(curve: pd.DataFrame, chosen: float, break_even: float | None) -> go.Figure:
    x = curve["discount"] * 100
    y = curve["promo_profit"]
    yc = float(
        pd.Series(y.values, index=curve["discount"].round(2)).get(round(chosen, 2), y.iloc[0])
    )
    line = BLUE if yc >= 0 else ORANGE
    fill = "rgba(10,102,214,0.10)" if yc >= 0 else "rgba(232,120,15,0.10)"
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=x,
            y=y,
            mode="lines",
            line=dict(color=line, width=3, shape="spline", smoothing=0.6),
            fill="tozeroy",
            fillcolor=fill,
            hovertemplate="Discount %{x:.0f}%<br>Profit SGD %{y:,.0f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=[chosen * 100],
            y=[yc],
            mode="markers+text",
            marker=dict(size=14, color="white", line=dict(color=INK, width=3)),
            text=[f"Your plan · {chosen:.0%} · {sgd(yc)}"],
            textposition="top center",
            textfont=dict(size=12, color=INK),
            hovertemplate="Your plan<br>SGD %{y:,.0f}<extra></extra>",
        )
    )
    fig.add_vline(x=chosen * 100, line_dash="dot", line_color=INK, line_width=1)
    if break_even is not None and break_even <= 0.3:
        fig.add_vline(
            x=break_even * 100,
            line_dash="dash",
            line_color=GREY,
            annotation_text=f"Break-even {break_even:.1%}",
            annotation_position="top",
            annotation_font=dict(color=MUTED, size=12),
        )
    fig.add_hline(y=0, line_color="#C7C7CC", line_width=1)
    fig = _layout(fig, 340)
    fig.update_xaxes(ticksuffix="%", range=[0, 30])
    fig.update_yaxes(tickprefix="SGD ", separatethousands=True)
    return fig
