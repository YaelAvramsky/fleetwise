"""Exact electric-bonus gross-up (BR-06, §4.4).

``net(taxable + G) - net(taxable)`` must equal the configured net bonus
exactly (within the Decimal context's own precision - comfortably inside the
plan's 1e-9 tolerance). Net pay is piecewise-linear and strictly increasing
in taxable income, so this walks the known breakpoints (tax-bracket
thresholds, the NI/health threshold and ceiling, and the point where income
tax stops being floored at zero) and solves linearly within the single
segment where the full bonus is reached - never by search or rounding.
"""

from __future__ import annotations

from decimal import Decimal

from app.config.rules_schema import NetMethodConfig
from app.domain.tax_tables import (
    find_tax_zero_crossover,
    tax_marginal_rate,
    two_tier_marginal_rate,
)


def _net_slope(
    point: Decimal, net_method: NetMethodConfig, tax_floor_crossover: Decimal
) -> Decimal:
    """How much of the next shekel of taxable income reaches net pay."""
    tax_rate = (
        tax_marginal_rate(point, net_method) if point > tax_floor_crossover else Decimal(0)
    )
    ni_rate = two_tier_marginal_rate(point, net_method.nationalInsurance)
    health_rate = two_tier_marginal_rate(point, net_method.health)
    return Decimal(1) - tax_rate - ni_rate - health_rate


def solve_gross_up(
    taxable_before_bonus: Decimal,
    net_bonus: Decimal,
    net_method: NetMethodConfig,
    credits: Decimal,
) -> Decimal:
    """Returns G such that adding G to the taxable base and to cash pay raises
    net pay by exactly ``net_bonus``. ``credits`` is the employee's income-tax
    credit total (points plus pension credit) - constant across the bonus,
    since it does not depend on the gross-up itself."""
    tax_floor_crossover = find_tax_zero_crossover(credits, net_method)

    bracket_thresholds = (
        Decimal(str(threshold)) for threshold, _ in net_method.brackets if threshold is not None
    )
    breakpoints = sorted(
        {
            *bracket_thresholds,
            Decimal(str(net_method.nationalInsurance.threshold)),
            Decimal(str(net_method.nationalInsurance.ceiling)),
            Decimal(str(net_method.health.threshold)),
            Decimal(str(net_method.health.ceiling)),
            tax_floor_crossover,
        }
    )
    relevant = [bp for bp in breakpoints if bp > taxable_before_bonus]

    remaining = net_bonus
    lower = taxable_before_bonus
    for breakpoint in relevant:
        midpoint = lower + (breakpoint - lower) * Decimal("0.5")
        slope = _net_slope(midpoint, net_method, tax_floor_crossover)
        segment_gain = slope * (breakpoint - lower)
        if remaining <= segment_gain:
            return lower + remaining / slope - taxable_before_bonus
        remaining -= segment_gain
        lower = breakpoint

    final_slope = _net_slope(lower + Decimal(1), net_method, tax_floor_crossover)
    return lower + remaining / final_slope - taxable_before_bonus
