"""Shared UI helpers: style, cached models, formatting and charts."""

from __future__ import annotations

import re

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

from app import config

# Palette: one blue accent, orange for costs, grey for totals.
BLUE, ORANGE, GRAPHITE, INDIGO = "#0071E3", "#F56300", "#86868B", "#5E5CE6"
GREEN, RED, GREY, INK, MUTED = "#248A3D", "#D70015", "#86868B", "#1D1D1F", "#6E6E73"
HAIRLINE = "#E8E8ED"
GOLD = BLUE  # older name for the accent, kept for pages that use it
FONT = "Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"

# One chart style for every Plotly chart in the app.
pio.templates["banana"] = go.layout.Template(
    layout=dict(
        font=dict(family=FONT, size=13, color=INK),
        colorway=[BLUE, ORANGE, INDIGO, GREEN, GREY, RED],
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        hoverlabel=dict(font=dict(family=FONT, size=13), bgcolor="white", bordercolor="#D2D2D7"),
        xaxis=dict(
            showgrid=False,
            zeroline=False,
            showline=False,
            ticks="",
            tickfont=dict(color=MUTED, size=12),
            title=dict(font=dict(color=MUTED, size=12)),
        ),
        yaxis=dict(
            gridcolor=HAIRLINE,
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
  h1, h2, h3, h4 { letter-spacing: -0.02em; color: #1D1D1F; font-weight: 600; }
  header[data-testid="stHeader"] { background: rgba(255,255,255,0.8); backdrop-filter: saturate(180%) blur(20px);
    -webkit-backdrop-filter: saturate(180%) blur(20px); border-bottom: 1px solid rgba(0,0,0,0.08); }
  /* Hero: orange eyebrow, big tight headline, grey intro */
  .hero .eyebrow { margin: 0 0 8px; font-size: 17px; font-weight: 600; color: #B64400; }
  .hero h1 { margin: 0; padding: 0; font-size: clamp(40px, 5.6vw, 64px); line-height: 1.05; font-weight: 600; letter-spacing: -0.035em; }
  .hero .sub { margin: 16px 0 32px; font-size: clamp(17px, 2vw, 21px); line-height: 1.4; font-weight: 600; color: #86868B; max-width: 760px; }
  .hero .sub b { color: #1D1D1F; font-weight: 600; }
  /* Cards: light grey panels on the white page, no shadow (any container keyed card_*, plus the tour targets) */
  [class*="st-key-card"], .st-key-tour_plan, .st-key-tour_funding, .st-key-tour_tabs, .st-key-copilot_settings {
    background: #F5F5F7; border-radius: 28px; padding: 28px; border: 0; }
  /* Form fields inside a grey card are white, so they still stand out */
  :is([class*="st-key-card"], .st-key-tour_plan, .st-key-tour_funding, .st-key-copilot_settings)
    :is([data-baseweb="select"] > div, [data-baseweb="input"], [data-baseweb="base-input"], [data-testid="stNumberInputContainer"], input, textarea) {
    background-color: #FFFFFF !important; }
  .card-title { margin: 0 0 6px !important; font-size: 28px !important; font-weight: 600; letter-spacing: -0.02em; color: #1D1D1F; line-height: 1.15; }
  /* Verdict: the answer in one big number, with three activity rings beside it */
  .verdict { background: #F5F5F7; border-radius: 28px; padding: 32px 36px; margin: 0 0 8px 0;
    display: flex; flex-wrap: wrap; gap: 24px 36px; align-items: center; }
  .verdict .vtext { flex: 1 1 320px; min-width: 0; }
  .verdict .tag { display: flex; align-items: center; gap: 8px; font-size: 17px; font-weight: 600; }
  .verdict .num { font-size: clamp(44px, 6vw, 72px); line-height: 1.05; font-weight: 600; letter-spacing: -0.04em; margin-top: 8px; white-space: nowrap; }
  .verdict .sub { margin-top: 12px; font-size: 17px; line-height: 1.47; color: #6E6E73; max-width: 620px; }
  .verdict .sub b { color: #1D1D1F; font-weight: 600; }
  .verdict.good .tag, .verdict.good .num { color: #248A3D; }
  .verdict.bad .tag, .verdict.bad .num { color: #D70015; }
  .rings { flex: 0 1 auto; display: flex; align-items: center; gap: 20px; }
  .rings svg { flex: none; }
  .rings ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 12px; }
  .rings li { display: grid; grid-template-columns: 10px auto; column-gap: 10px; align-items: baseline; max-width: 260px; }
  .rings li i { width: 10px; height: 10px; border-radius: 5px; align-self: center; }
  .rings li b { font-size: 21px; font-weight: 600; letter-spacing: -0.01em; }
  .rings li span { grid-column: 2; font-size: 13px; line-height: 1.35; color: #6E6E73; }
  /* Stat badges: no box, a hairline between them, a big number and a grey caption */
  .kpi { padding: 4px 0 4px 20px; border-left: 1px solid #D2D2D7; height: 100%; }
  [data-testid="stColumn"]:first-child .kpi { border-left: 0; padding-left: 0; }
  .kpi .label { font-size: 14px; font-weight: 600; color: #0066CC; }
  .kpi.cost .label { color: #B64400; } .kpi.neutral .label { color: #6E6E73; }
  .kpi .value { font-size: clamp(26px, 2.4vw, 40px); white-space: nowrap; font-weight: 600; letter-spacing: -0.025em; color: #1D1D1F; margin-top: 4px; line-height: 1.1; }
  .kpi .value .cur { font-size: 0.45em; font-weight: 600; color: #6E6E73; margin-right: 4px; letter-spacing: 0; }
  .kpi .hint { font-size: 14px; line-height: 1.35; color: #6E6E73; margin-top: 6px; }
  .pill { display: inline-block; padding: 5px 12px; border-radius: 980px; font-size: 13px; background: #FFFFFF; color: #1D1D1F; margin: 0 6px 6px 0; border: 1px solid #D2D2D7; }
  .pill.warn { background: #FFF4E5; border-color: #FFF4E5; color: #8A3A00; font-weight: 600; }
  .muted { color: #6E6E73; font-size: 15px; }
  .split { display: flex; height: 10px; border-radius: 5px; overflow: hidden; gap: 2px; margin: 6px 0 2px; }
  /* Tabs as a chart switcher: a slash-separated list of words, the active one in blue */
  [data-testid="stTabs"] [role="tablist"] { gap: 0; padding: 0; background: transparent; flex-wrap: wrap;
    width: auto; overflow: visible; border: 0 !important; box-shadow: none !important; margin: 4px 0 16px; }
  [data-testid="stTabs"] [role="tablist"]::before, [data-testid="stTabs"] [role="tablist"]::after { display: none !important; }
  [data-testid="stTab"] { padding: 2px 0; min-height: 36px; border: 0 !important; background: transparent !important; box-shadow: none !important; }
  [data-testid="stTab"] + [data-testid="stTab"]::before { content: "/"; margin: 0 8px; font-size: 17px; font-weight: 600; color: #D2D2D7; }
  [data-testid="stTab"] > div[data-rac] { display: none !important; }
  [data-testid="stTab"] p { font-size: 17px; font-weight: 600; letter-spacing: -0.01em; color: #86868B !important; transition: color .15s; }
  [data-testid="stTab"]:hover p { color: #1D1D1F !important; }
  [data-testid="stTab"][aria-selected="true"] p { color: #0071E3 !important; }
  [data-testid="stTabs"] [data-baseweb="tab-highlight"], [data-testid="stTabs"] [data-baseweb="tab-border"] { display: none !important; }
  /* Chat: the user's messages as blue bubbles on the right, answers on grey */
  div[data-testid="stChatMessage"] { background: #F5F5F7; border-radius: 28px; padding: 22px 26px; }
  div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
    background: #0071E3; color: #FFFFFF; margin-left: auto; max-width: 75%; width: fit-content;
    border-radius: 22px 22px 6px 22px; padding: 10px 18px; }
  div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) p { color: #FFFFFF; font-size: 17px; }
  div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stChatMessageAvatarUser"] { display: none; }
  [data-testid="stChatInput"] { background: #FFFFFF !important; border-radius: 980px !important; border: 1px solid #D2D2D7 !important;
    box-shadow: 0 8px 30px rgba(0,0,0,0.08); }
  [data-testid="stBottomBlockContainer"], [data-testid="stBottom"] > div { background: transparent !important; }
  div[data-testid="stExpander"] details { border: 0; background: #F5F5F7; border-radius: 18px; }
  div[data-testid="stAlert"] { border-radius: 18px; }
  /* Phones: tighter spacing, stat badges become grey tiles two per row, a labelled menu button */
  @media (max-width: 640px) {
    .block-container { padding-top: 3rem; padding-left: 1rem; padding-right: 1rem; padding-bottom: 6rem; }
    .hero .eyebrow { font-size: 15px; margin-bottom: 4px; }
    .hero h1 { font-size: 36px; }
    .hero .sub { font-size: 17px; margin: 12px 0 20px; }
    [class*="st-key-card"], .st-key-tour_plan, .st-key-tour_funding, .st-key-tour_tabs, .st-key-copilot_settings {
      padding: 18px; border-radius: 22px; }
    .card-title { font-size: 22px !important; }
    .verdict { padding: 22px 20px; border-radius: 22px; gap: 20px; }
    .verdict .num { font-size: 44px; }
    .verdict .sub { font-size: 15px; }
    .rings { width: 100%; gap: 16px; }
    .rings svg { width: 120px; height: 120px; }
    .rings li b { font-size: 19px; }
    /* Only the innermost row of tiles, not page columns that contain one further down */
    [data-testid="stHorizontalBlock"]:has(.kpi):not(:has([data-testid="stHorizontalBlock"])) {
      flex-wrap: wrap !important; gap: 10px !important; }
    [data-testid="stHorizontalBlock"]:has(.kpi):not(:has([data-testid="stHorizontalBlock"])) > [data-testid="stColumn"] {
      flex: 1 1 calc(50% - 5px) !important; min-width: calc(50% - 5px) !important; width: calc(50% - 5px) !important; }
    .kpi, [data-testid="stColumn"]:first-child .kpi { background: #F5F5F7; border: 0; border-radius: 20px; padding: 16px; }
    .kpi .value { font-size: 26px; white-space: normal; }
    .kpi .hint { font-size: 12px; }
    [data-testid="stTab"] p, [data-testid="stTab"] + [data-testid="stTab"]::before { font-size: 17px; }
    [data-testid="stTab"] + [data-testid="stTab"]::before { margin: 0 8px; }
    div[data-testid="stChatMessage"] { padding: 14px 16px; border-radius: 20px; }
    div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) { max-width: 88%; }
    div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) p { font-size: 16px; }
    [data-testid="stExpandSidebarButton"] { width: auto !important; gap: 4px; padding: 4px 12px 4px 6px !important;
      border-radius: 980px; background: #F5F5F7; }
    [data-testid="stExpandSidebarButton"]::after { content: "Pages"; font-size: 15px; font-weight: 600; color: #1D1D1F; }
    /* Copilot's suggested questions: show the whole question instead of cutting it off */
    [class*="st-key-sug_"] button { height: auto; min-height: 44px; padding: 8px 14px; justify-content: flex-start; }
    [class*="st-key-sug_"] button * { white-space: normal !important; overflow: visible !important;
      text-overflow: clip !important; text-align: left; }
    /* Page links in that menu: finger-sized */
    [data-testid="stSidebarNavLink"] { min-height: 44px; padding: 0 14px; }
    [data-testid="stSidebarNavLink"] span { font-size: 17px; }
  }
</style>
"""


def setup_page(title: str) -> None:
    st.markdown(CSS, unsafe_allow_html=True)


_PHONE_UA = re.compile(r"Mobi|Android|iPhone|iPod", re.IGNORECASE)


def is_mobile() -> bool:
    """True when the visitor's browser says it is a phone (tablets get the laptop layout)."""
    try:
        ua = st.context.headers.get("User-Agent", "") or ""
    except Exception:  # no browser request, e.g. in tests
        return False
    return bool(_PHONE_UA.search(ua))


def chart(fig: go.Figure) -> None:
    """Show a Plotly chart. On phones it is adapted so it reads well and scrolls with the page."""
    config = {"displaylogo": False}
    if is_mobile():
        _fit_phone(fig)
        config.update(displayModeBar=False, scrollZoom=False)
    st.plotly_chart(fig, width="stretch", theme=None, config=config)


def _fit_phone(fig: go.Figure) -> None:
    # A drag on a phone should scroll the page, not zoom the chart. Taps still show values.
    fig.update_layout(dragmode=False, font_size=11)
    if fig.layout.showlegend is not False:
        # Legend above the plot, starting at the left edge; Plotly makes room for it.
        fig.update_layout(
            legend=dict(
                orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, font_size=11
            )
        )
    fig.update_xaxes(tickfont_size=11, title_font_size=11)
    fig.update_yaxes(tickfont_size=11, title_font_size=11)
    for ax in (fig.layout.xaxis, fig.layout.yaxis):
        if ax.tickprefix == "SGD ":  # "SGD 25,000" ticks crowd a narrow chart: show 25k
            ax.tickprefix, ax.tickformat = "", "~s"
            if not ax.title.text:
                ax.title.text = "SGD"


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


def promo_rings(b, banana_share: float) -> list[tuple[float, str, str, str]]:
    """The three rings beside the verdict: (fraction filled, colour, big text, caption).

    Outer: how much of Banana's spend the new margin pays back (100% is break-even).
    Middle: how many of the extra units are truly new. Inner: Banana's share of the discount.
    """
    new_margin = b.net_incremental_margin + b.halo_margin
    cost = b.total_cost_banana
    if cost > 0:
        cover = max(new_margin, 0.0) / cost
        cover_txt, cover_cap = f"{cover:.0%}", "of Banana's cost paid back by new margin"
    else:
        cover, cover_txt, cover_cap = 1.0, "Free", "no cost to Banana"
    gross = b.gross_incremental_units
    new_share = max(b.net_incremental_units, 0.0) / gross if gross > 0 else 0.0
    return [
        (cover, "#FF2D55", cover_txt, cover_cap),
        (new_share, "#30D158", f"{new_share:.0%}", "of the extra units are truly new"),
        (banana_share, "#0A84FF", f"{banana_share:.0%}", "of the discount paid by Banana"),
    ]


def rings_html(rings: list[tuple[float, str, str, str]], size: int = 168) -> str:
    """Concentric progress rings with a legend. Rings cap at one full turn."""
    stroke, gap = 16, 5
    circles = []
    for i, (frac, color, _, _) in enumerate(rings):
        r = size / 2 - stroke / 2 - i * (stroke + gap)
        c = 2 * 3.141592653589793 * r
        f = min(max(frac, 0.0), 1.0)
        circles.append(
            f'<circle cx="{size / 2}" cy="{size / 2}" r="{r:.1f}" stroke="{color}" stroke-opacity=".18"/>'
            + (
                f'<circle cx="{size / 2}" cy="{size / 2}" r="{r:.1f}" stroke="{color}" '
                f'stroke-dasharray="{c * f:.1f} {c:.1f}"/>'
                if f > 0.005
                else ""
            )
        )
    label = "; ".join(f"{t} {cap}" for _, _, t, cap in rings)
    legend = "".join(
        f'<li><i style="background:{color}"></i><b>{t}</b><span>{cap}</span></li>'
        for _, color, t, cap in rings
    )
    return (
        f'<div class="rings"><svg width="{size}" height="{size}" viewBox="0 0 {size} {size}" role="img" '
        f'aria-label="{label}"><g transform="rotate(-90 {size / 2} {size / 2})" fill="none" '
        f'stroke-width="{stroke}" stroke-linecap="round">{"".join(circles)}</g></svg><ul>{legend}</ul></div>'
    )


def verdict(
    profit: float,
    roi: float | None,
    extra_units: float,
    volume_pct: float,
    banana_share: float = 1.0,
    baseline_units: float = 0.0,
    discount: float = 0.0,
    rings: list[tuple[float, str, str, str]] | None = None,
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
        f'<div class="verdict {"good" if good else "bad"}"><div class="vtext">'
        f'<div class="tag">{_ICON_GOOD if good else _ICON_BAD}{tag}</div>'
        f'<div class="num">{sgd(profit)}</div><div class="sub"><b>Expected profit to Banana.</b> {sub}</div></div>'
        + (rings_html(rings) if rings else "")
        + "</div>",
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


def waterfall(b, horizontal: bool | None = None) -> go.Figure:
    """Profit bridge with thin capsule bars: blue adds margin, orange costs it, grey totals.

    No value axis on laptops: each bar carries its own number in the bar's colour.

    Horizontal on phones (the default there): eight upright bars do not fit a narrow screen,
    but eight rows read well, with each label on one line.
    """
    if horizontal is None:
        horizontal = is_mobile()
    steps = [
        ("No<br>promo", b.baseline_margin, "total"),
        ("Extra<br>units", b.gross_incremental_margin, "step"),
        ("Channels &<br>substitutes", -b.cannibalisation_margin, "step"),
        ("Early<br>buying", -b.pull_forward_margin, "step"),
        ("Accessories", b.halo_margin, "step"),
        ("Discount<br>(Banana)", -b.discount_cost_banana, "step"),
        ("Fixed cost<br>(Banana)", -b.fixed_cost_banana, "step"),
        ("With<br>promo", b.margin_with_promo, "total"),
    ]
    run, bases, heights, colors, texts, inks = 0.0, [], [], [], [], []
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
        inks.append(INK if kind == "total" else ("#0066CC" if v >= 0 else "#B64400"))
    hover = [sgd(v, sign=k == "step") for _, v, k in steps]
    if horizontal:
        fig = go.Figure(
            go.Bar(
                y=[s[0].replace("<br>", " ") for s in steps],
                x=heights,
                base=bases,
                orientation="h",
                marker=dict(color=colors, cornerradius=6),
                width=0.45,
                text=texts,
                textposition="outside",
                cliponaxis=False,
                constraintext="none",
                textfont=dict(size=13, color=inks, weight=600),
                customdata=hover,
                hovertemplate="%{y}<br>%{customdata}<extra></extra>",
            )
        )
        fig.add_vline(x=b.baseline_margin, line_dash="dot", line_color=GREY, line_width=1)
        fig.update_layout(
            height=60 + 40 * len(steps), margin=dict(l=8, r=44, t=8, b=8), showlegend=False
        )
        fig.update_yaxes(autorange="reversed", tickfont=dict(size=12, color=INK))
        fig.update_xaxes(
            tickformat="~s", showgrid=True, gridcolor=HAIRLINE, rangemode="tozero", title_text="SGD"
        )
        return fig
    fig = go.Figure(
        go.Bar(
            x=[s[0] for s in steps],
            y=heights,
            base=bases,
            marker=dict(color=colors, cornerradius=10),
            width=0.22,
            text=texts,
            textposition="outside",
            cliponaxis=False,
            constraintext="none",
            textfont=dict(size=17, color=inks, weight=600),
            customdata=hover,
            hovertemplate="%{x}<br>%{customdata}<extra></extra>",
        )
    )
    fig.add_hline(y=b.baseline_margin, line_dash="dot", line_color="#C7C7CC", line_width=1)
    fig.add_hline(y=0, line_color="#D2D2D7", line_width=1)
    fig = _layout(fig, 420)
    fig.update_yaxes(
        tickprefix="SGD ",
        separatethousands=True,
        rangemode="tozero",
        showgrid=False,
        showticklabels=False,
    )
    fig.update_xaxes(tickfont=dict(size=12, color=MUTED), tickangle=0)
    return fig


def profit_curve(curve: pd.DataFrame, chosen: float, break_even: float | None) -> go.Figure:
    x = curve["discount"] * 100
    y = curve["promo_profit"]
    yc = float(
        pd.Series(y.values, index=curve["discount"].round(2)).get(round(chosen, 2), y.iloc[0])
    )
    line = BLUE if yc >= 0 else ORANGE
    fill = "rgba(0,113,227,0.08)" if yc >= 0 else "rgba(245,99,0,0.08)"
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=x,
            y=y,
            mode="lines",
            line=dict(color=line, width=2.5, shape="spline", smoothing=0.6),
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
            # Phones: a short label that cannot run off the edge of a narrow chart.
            text=[
                f"Your plan · {chosen:.0%}"
                if is_mobile()
                else f"Your plan · {chosen:.0%} · {sgd(yc)}"
            ],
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
    fig.add_hline(y=0, line_color="#D2D2D7", line_width=1)
    fig = _layout(fig, 340)
    fig.update_xaxes(ticksuffix="%", range=[0, 30])
    fig.update_yaxes(tickprefix="SGD ", separatethousands=True)
    return fig
