import pytest

from app.metrics import HaloLine, PromoEconomics, break_even_discount, profit_breakdown


def test_profit_hand_calculated():
    # 100 baseline units, 130 promo units, list 100, margin 30/unit, 10% discount, Banana pays 50%.
    e = PromoEconomics(
        list_price=100,
        unit_margin=30,
        discount=0.10,
        banana_share=0.5,
        fixed_cost=200,
        baseline_units=100,
        promo_units=130,
        cannibalised_channel_units=5,
        cannibalised_substitute_units=3,
        substitute_unit_margin=20,
        pull_forward_units=2,
        halo=[HaloLine("ACC", 10, 5)],
    )
    b = profit_breakdown(e)
    assert b.gross_incremental_units == 30
    assert b.net_incremental_units == 20  # 30 - 5 - 3 - 2
    assert b.gross_incremental_margin == 900  # 30 x 30
    assert b.cannibalisation_margin == 5 * 30 + 3 * 20  # 210
    assert b.pull_forward_margin == 60
    assert b.halo_margin == 50
    assert b.discount_cost_banana == pytest.approx(130 * 100 * 0.10 * 0.5)  # 650, all units
    assert b.fixed_cost_banana == 100
    # 900 - 210 - 60 + 50 - 650 - 100 = -70
    assert b.promo_profit == pytest.approx(-70)
    assert b.roi == pytest.approx(-70 / 750)
    assert b.margin_with_promo == pytest.approx(3000 - 70)


def test_vendor_funded_promo_costs_banana_nothing():
    e = PromoEconomics(
        list_price=50,
        unit_margin=10,
        discount=0.2,
        banana_share=0.0,
        fixed_cost=1000,
        baseline_units=10,
        promo_units=20,
    )
    b = profit_breakdown(e)
    assert b.discount_cost_banana == 0 and b.fixed_cost_banana == 0
    assert b.promo_profit == 100
    assert b.roi is None


def test_break_even_linear():
    # profit = 100 - 1000 d  -> zero at d = 0.1
    assert break_even_discount(lambda d: 100 - 1000 * d) == pytest.approx(0.1, abs=1e-6)
    assert break_even_discount(lambda d: 5.0) is None
