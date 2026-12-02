"""Business definitions for Banana Promo Lab.

Every page, the generator's ground truth and the Copilot use these functions,
so a number means the same thing everywhere.

Definitions (all money in SGD, all values for one promo):

- Baseline units: forecast units with no promo.
- Incremental units (gross): promo units - baseline units.
- Incremental units (net): gross incremental - cannibalised units (other channels
  and substitutes) - pull-forward units. Halo units are shown separately.
- Discount cost to Banana: all promo units x list price x discount x Banana's share.
  The discount applies to all units, including baseline units.
- Promo profit to Banana: net incremental margin + halo margin
  - discount cost to Banana - Banana's share of fixed cost.
- Total cost to Banana: discount cost to Banana + Banana's share of fixed cost.
- Promo ROI: promo profit / total cost to Banana.
- Break-even discount: the discount where promo profit = 0.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field

METRIC_DEFINITIONS = {
    "baseline_units": "Forecast units with no promo.",
    "gross_incremental_units": "Promo units minus baseline units.",
    "net_incremental_units": (
        "Gross incremental units minus units taken from other channels, "
        "minus units taken from substitute products, minus pull-forward units."
    ),
    "halo_units": "Extra accessory and BananaCare+ units that come with the net extra devices.",
    "discount_cost_banana": (
        "All promo units x list price x discount x Banana's funding share. "
        "The discount applies to baseline units too."
    ),
    "promo_profit": (
        "Net incremental margin + halo margin - discount cost to Banana "
        "- Banana's share of the fixed cost."
    ),
    "total_cost_banana": "Discount cost to Banana + Banana's share of the fixed cost.",
    "promo_roi": "Promo profit divided by total cost to Banana.",
    "break_even_discount": "The discount where promo profit is zero.",
}


def gross_incremental_units(promo_units: float, baseline_units: float) -> float:
    return promo_units - baseline_units


def net_incremental_units(
    gross_incremental: float,
    cannibalised_channel: float,
    cannibalised_substitute: float,
    pull_forward: float,
) -> float:
    return gross_incremental - cannibalised_channel - cannibalised_substitute - pull_forward


def discount_cost_banana(
    promo_units: float, list_price: float, discount: float, banana_share: float
) -> float:
    return promo_units * list_price * discount * banana_share


def promo_roi(promo_profit: float, total_cost: float) -> float | None:
    if total_cost <= 0:
        return None
    return promo_profit / total_cost


@dataclass
class HaloLine:
    sku: str
    units: float
    unit_margin: float

    @property
    def margin(self) -> float:
        return self.units * self.unit_margin


@dataclass
class PromoEconomics:
    """Unit counts and prices for one promo. Units are totals over the window."""

    list_price: float
    unit_margin: float  # SGD margin per unit at list price
    discount: float  # 0.15 means 15%
    banana_share: float  # 0..1
    fixed_cost: float  # total fixed cost (all funders)
    baseline_units: float
    promo_units: float
    cannibalised_channel_units: float = 0.0  # same SKU, other channels
    cannibalised_substitute_units: float = 0.0
    substitute_unit_margin: float = 0.0
    pull_forward_units: float = 0.0  # same SKU and channel, after the promo
    halo: list[HaloLine] = field(default_factory=list)
    fixed_cost_banana_share: float | None = None  # defaults to banana_share


@dataclass
class ProfitBreakdown:
    baseline_units: float
    promo_units: float
    gross_incremental_units: float
    cannibalised_channel_units: float
    cannibalised_substitute_units: float
    pull_forward_units: float
    net_incremental_units: float
    halo_units: float
    baseline_margin: float
    gross_incremental_margin: float
    cannibalisation_margin: float
    pull_forward_margin: float
    net_incremental_margin: float
    halo_margin: float
    discount_cost_banana: float
    fixed_cost_banana: float
    total_cost_banana: float
    promo_profit: float
    roi: float | None

    @property
    def margin_with_promo(self) -> float:
        return self.baseline_margin + self.promo_profit

    def to_dict(self) -> dict:
        d = asdict(self)
        d["margin_with_promo"] = self.margin_with_promo
        return d


def profit_breakdown(e: PromoEconomics) -> ProfitBreakdown:
    gross = gross_incremental_units(e.promo_units, e.baseline_units)
    net = net_incremental_units(
        gross, e.cannibalised_channel_units, e.cannibalised_substitute_units, e.pull_forward_units
    )
    gross_margin = gross * e.unit_margin
    cannib_margin = (
        e.cannibalised_channel_units * e.unit_margin
        + e.cannibalised_substitute_units * e.substitute_unit_margin
    )
    pf_margin = e.pull_forward_units * e.unit_margin
    net_margin = gross_margin - cannib_margin - pf_margin
    halo_units = sum(h.units for h in e.halo)
    halo_margin = sum(h.margin for h in e.halo)
    disc = discount_cost_banana(e.promo_units, e.list_price, e.discount, e.banana_share)
    fixed_share = e.banana_share if e.fixed_cost_banana_share is None else e.fixed_cost_banana_share
    fixed_banana = e.fixed_cost * fixed_share
    total_cost = disc + fixed_banana
    profit = net_margin + halo_margin - disc - fixed_banana
    return ProfitBreakdown(
        baseline_units=e.baseline_units,
        promo_units=e.promo_units,
        gross_incremental_units=gross,
        cannibalised_channel_units=e.cannibalised_channel_units,
        cannibalised_substitute_units=e.cannibalised_substitute_units,
        pull_forward_units=e.pull_forward_units,
        net_incremental_units=net,
        halo_units=halo_units,
        baseline_margin=e.baseline_units * e.unit_margin,
        gross_incremental_margin=gross_margin,
        cannibalisation_margin=cannib_margin,
        pull_forward_margin=pf_margin,
        net_incremental_margin=net_margin,
        halo_margin=halo_margin,
        discount_cost_banana=disc,
        fixed_cost_banana=fixed_banana,
        total_cost_banana=total_cost,
        promo_profit=profit,
        roi=promo_roi(profit, total_cost),
    )


def break_even_discount(
    profit_at: Callable[[float], float], lo: float = 0.0, hi: float = 0.5, steps: int = 200
) -> float | None:
    """Return the smallest discount in (lo, hi] where profit crosses zero, or None.

    `profit_at(d)` returns promo profit for discount d. We scan a grid and then
    bisect inside the first bracket where the sign changes.
    """
    grid = [lo + (hi - lo) * i / steps for i in range(1, steps + 1)]
    prev_d, prev_p = grid[0], profit_at(grid[0])
    if prev_p == 0:
        return prev_d
    for d in grid[1:]:
        p = profit_at(d)
        if p == 0:
            return d
        if (p > 0) != (prev_p > 0):
            a, b, pa = prev_d, d, prev_p
            for _ in range(50):
                m = (a + b) / 2
                pm = profit_at(m)
                if (pm > 0) == (pa > 0):
                    a, pa = m, pm
                else:
                    b = m
            return (a + b) / 2
        prev_d, prev_p = d, p
    return None
