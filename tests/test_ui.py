"""Phone adaptations of the charts."""

from types import SimpleNamespace

import plotly.graph_objects as go

from app import ui


def _bridge():
    return SimpleNamespace(
        baseline_margin=17_500.0,
        gross_incremental_margin=9_100.0,
        cannibalisation_margin=4_300.0,
        pull_forward_margin=1_100.0,
        halo_margin=147.0,
        discount_cost_banana=15_200.0,
        fixed_cost_banana=3_000.0,
        margin_with_promo=3_147.0,
    )


def test_waterfall_is_upright_on_laptops_and_horizontal_on_phones():
    upright = ui.waterfall(_bridge(), horizontal=False)
    rows = ui.waterfall(_bridge(), horizontal=True)
    assert upright.data[0].orientation in (None, "v")
    assert rows.data[0].orientation == "h"
    assert all("<br>" not in label for label in rows.data[0].y)  # one-line labels
    assert list(rows.data[0].text) == list(upright.data[0].text)  # same numbers


def test_fit_phone_lets_the_page_scroll_and_shortens_money_ticks():
    fig = go.Figure(go.Scatter(x=[0, 1], y=[0, 25_000]))
    fig.update_yaxes(tickprefix="SGD ")
    ui._fit_phone(fig)
    assert fig.layout.dragmode is False
    assert fig.layout.yaxis.tickprefix == ""
    assert fig.layout.yaxis.tickformat == "~s"
    assert fig.layout.legend.orientation == "h"


def test_is_mobile_is_false_outside_a_browser_request():
    assert ui.is_mobile() is False


def _breakdown(**kw):
    base = dict(
        net_incremental_margin=3_650.0,
        halo_margin=147.0,
        total_cost_banana=18_189.0,
        gross_incremental_units=118.0,
        net_incremental_units=59.0,
    )
    return SimpleNamespace(**{**base, **kw})


def test_rings_show_cost_paid_back_new_units_and_banana_share():
    rings = ui.promo_rings(_breakdown(), banana_share=1.0)
    assert [r[2] for r in rings] == ["21%", "50%", "100%"]
    html = ui.rings_html(rings)
    assert 'role="img"' in html and "21% of Banana" in html


def test_rings_handle_no_cost_and_losses_without_errors():
    free = ui.promo_rings(_breakdown(total_cost_banana=0.0), banana_share=0.0)
    assert free[0][2] == "Free"
    worse = ui.promo_rings(
        _breakdown(net_incremental_margin=-900.0, net_incremental_units=-5.0), 1.0
    )
    assert worse[0][0] == 0 and worse[1][0] == 0
    assert "<circle" in ui.rings_html(worse)
