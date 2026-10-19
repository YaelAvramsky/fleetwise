"""Pure functions over the tax/NI/health tables in RulesConfig.netMethod
(CALC-01, CALC-04). No rounding (CALC-10): every amount stays a Decimal.
"""

from __future__ import annotations

from decimal import Decimal

from app.config.rules_schema import NetMethodConfig, TwoTierRateConfig


def tax_raw(taxable: Decimal, net_method: NetMethodConfig) -> Decimal:
    """CALC-01: cumulative progressive tax before credits."""
    total = Decimal(0)
    lower = Decimal(0)
    for threshold, rate in net_method.brackets:
        rate_decimal = Decimal(str(rate))
        if threshold is None:
            if taxable > lower:
                total += (taxable - lower) * rate_decimal
            break
        upper = Decimal(str(threshold))
        if taxable <= lower:
            break
        total += (min(taxable, upper) - lower) * rate_decimal
        lower = upper
    return total


def tax_marginal_rate(taxable: Decimal, net_method: NetMethodConfig) -> Decimal:
    """The rate that applies to the next shekel of taxable income at this point."""
    for threshold, rate in net_method.brackets:
        if threshold is None:
            return Decimal(str(rate))
        upper = Decimal(str(threshold))
        if taxable <= upper:
            return Decimal(str(rate))
    raise AssertionError("unreachable: the config schema guarantees a final open-ended bracket")


def find_tax_zero_crossover(credits: Decimal, net_method: NetMethodConfig) -> Decimal:
    """CALC-09: income tax is floored at zero below this taxable-income point.
    Used only as a slope breakpoint for the electric gross-up solver (§4.4)."""
    if credits <= Decimal(0):
        return Decimal(0)

    lower = Decimal(0)
    cumulative = Decimal(0)
    for threshold, rate in net_method.brackets:
        rate_decimal = Decimal(str(rate))
        if threshold is None:
            remaining = credits - cumulative
            return lower + remaining / rate_decimal
        upper = Decimal(str(threshold))
        segment_tax = (upper - lower) * rate_decimal
        if cumulative + segment_tax >= credits:
            remaining = credits - cumulative
            return lower + remaining / rate_decimal
        cumulative += segment_tax
        lower = upper
    raise AssertionError("unreachable: the config schema guarantees a final open-ended bracket")


def two_tier_total(base: Decimal, tier: TwoTierRateConfig) -> Decimal:
    """CALC-04: NI and health each split at a threshold, capped at a ceiling."""
    threshold = Decimal(str(tier.threshold))
    ceiling = Decimal(str(tier.ceiling))
    low_rate = Decimal(str(tier.lowRate))
    high_rate = Decimal(str(tier.highRate))
    capped = min(base, ceiling)
    if capped <= threshold:
        return capped * low_rate
    return threshold * low_rate + (capped - threshold) * high_rate


def two_tier_marginal_rate(base: Decimal, tier: TwoTierRateConfig) -> Decimal:
    """The NI/health rate that applies to the next shekel of the base at this point."""
    ceiling = Decimal(str(tier.ceiling))
    threshold = Decimal(str(tier.threshold))
    if base >= ceiling:
        return Decimal(0)
    if base <= threshold:
        return Decimal(str(tier.lowRate))
    return Decimal(str(tier.highRate))
