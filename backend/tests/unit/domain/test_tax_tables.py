"""Direct unit tests for the low-level tax/NI/health table functions,
covering edge cases that golden/property tests don't happen to exercise."""

from __future__ import annotations

from decimal import Decimal

from app.config.rules_schema import RulesConfig
from app.domain.tax_tables import find_tax_zero_crossover, tax_raw, two_tier_total


def test_tax_raw_zero_taxable_is_zero(rules_config: RulesConfig) -> None:
    assert tax_raw(Decimal(0), rules_config.netMethod) == Decimal(0)


def test_find_tax_zero_crossover_with_no_credits_is_zero(rules_config: RulesConfig) -> None:
    assert find_tax_zero_crossover(Decimal(0), rules_config.netMethod) == Decimal(0)


def test_two_tier_total_below_threshold_uses_low_rate_only(rules_config: RulesConfig) -> None:
    tier = rules_config.netMethod.nationalInsurance
    base = Decimal(str(tier.threshold)) - Decimal(1)
    expected = base * Decimal(str(tier.lowRate))
    assert two_tier_total(base, tier) == expected
