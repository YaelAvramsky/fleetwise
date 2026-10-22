"""One function computes today and every alternative (BR-15, §4.3). The
electric bonus (BR-06) and the family-track gap (BR-05) apply to any
``CarScenario`` - today's car included - because both rules are tied to the
car, not to the fact that it changed.
"""

from __future__ import annotations

from decimal import Decimal

from app.config.rules_schema import RulesConfig
from app.domain.gross_up import solve_gross_up
from app.domain.models import (
    CarScenario,
    EmployeeProfile,
    NetBreakdown,
    NoCarScenario,
    Scenario,
    WaiverScenario,
)
from app.domain.tax_tables import tax_raw, two_tier_total


def _pension_credit(pensionable: Decimal, pension: Decimal, rules: RulesConfig) -> Decimal:
    """CALC-03: 35% of the employee's pension contribution, capped at 7% of a
    qualifying-income ceiling (Q3: a ceiling on the employee's own income)."""
    credit_cfg = rules.netMethod.pensionCredit
    rate = Decimal(str(credit_cfg.rate))
    max_contribution_rate = Decimal(str(credit_cfg.maxContributionRate))
    income_ceiling = Decimal(str(credit_cfg.incomeCeiling))
    qualifying_income = min(pensionable, income_ceiling)
    return rate * min(pension, max_contribution_rate * qualifying_income)


def _credits(
    profile: EmployeeProfile, pensionable: Decimal, pension: Decimal, rules: RulesConfig
) -> Decimal:
    """CALC-02/03: credit points plus the pension credit."""
    point_value = Decimal(str(rules.netMethod.creditPointValue))
    return profile.credit_points * point_value + _pension_credit(pensionable, pension, rules)


def _taxable_value_of_use(
    value_of_use: Decimal, participation: Decimal, rules: RulesConfig
) -> Decimal:
    """``participation.reducesValueOfUse``: the supplied rules keep it false
    (participation is a net-only deduction); when true, the employee's
    participation is offset against the taxable value of use, never below 0."""
    if not rules.netMethod.participation.reducesValueOfUse:
        return value_of_use
    return max(Decimal(0), value_of_use - participation)


def _electric_gross(
    scenario: CarScenario, taxable_before_bonus: Decimal, credits: Decimal, rules: RulesConfig
) -> Decimal:
    """BR-06/BR-07: a gross-up (exact +netBonus) or a flat gross amount,
    for drive codes configured as electric only."""
    electric = rules.electric
    if scenario.drive_code not in electric.eligibleDriveCodes:
        return Decimal(0)
    net_bonus = Decimal(str(electric.netBonus))
    if electric.method == "gross":
        return net_bonus
    return solve_gross_up(taxable_before_bonus, net_bonus, rules.netMethod, credits)


def _family_share(scenario: CarScenario, profile: EmployeeProfile, rules: RulesConfig) -> Decimal:
    """BR-05: the employee's half of the gap between the family car's
    catalogue cost and the employee's own group budget."""
    if not scenario.is_family_car:
        return Decimal(0)
    if scenario.monthly_cost is None:
        raise ValueError("a family-track car scenario must carry its catalogue monthly cost")
    budget = Decimal(str(rules.budgets[profile.group]))
    gap = max(Decimal(0), scenario.monthly_cost - budget)
    return gap * Decimal(str(rules.familyTrack.gapSplitEmployee))


def scenario_net(profile: EmployeeProfile, scenario: Scenario, rules: RulesConfig) -> NetBreakdown:
    """§4.3: today and every alternative go through this one formula. The
    waiver flags (``maintenanceIsTaxable``/``maintenanceIsPensionable``) and
    ``participation.reducesValueOfUse`` are read from the rules, so a pilot
    changes them in data, not code."""
    gross = profile.gross

    value_of_use: Decimal
    maintenance: Decimal
    participation: Decimal
    family_share: Decimal

    if isinstance(scenario, CarScenario):
        value_of_use = scenario.value_of_use
        maintenance = Decimal(0)
        participation = scenario.participation
        family_share = _family_share(scenario, profile, rules)
    elif isinstance(scenario, WaiverScenario):
        value_of_use = Decimal(0)
        maintenance = scenario.maintenance
        participation = Decimal(0)
        family_share = Decimal(0)
    elif isinstance(scenario, NoCarScenario):
        value_of_use = Decimal(0)
        maintenance = Decimal(0)
        participation = Decimal(0)
        family_share = Decimal(0)
    else:
        raise TypeError(f"Unknown scenario type: {scenario!r}")

    waiver = rules.waiver
    pensionable = gross + (maintenance if waiver.maintenanceIsPensionable else Decimal(0))
    pension = pensionable * profile.pension_rate
    study_fund = gross * profile.study_fund_rate
    credits = _credits(profile, pensionable, pension, rules)

    taxable_before_bonus = (
        gross
        + _taxable_value_of_use(value_of_use, participation, rules)
        + (maintenance if waiver.maintenanceIsTaxable else Decimal(0))
    )
    electric_gross = (
        _electric_gross(scenario, taxable_before_bonus, credits, rules)
        if isinstance(scenario, CarScenario)
        else Decimal(0)
    )

    taxable = taxable_before_bonus + electric_gross
    raw_tax = tax_raw(taxable, rules.netMethod)
    income_tax = max(Decimal(0), raw_tax - credits)
    national_insurance = two_tier_total(taxable, rules.netMethod.nationalInsurance)
    health = two_tier_total(taxable, rules.netMethod.health)

    net = (
        gross
        + maintenance
        + electric_gross
        - income_tax
        - national_insurance
        - health
        - pension
        - study_fund
        - participation
        - family_share
    )

    return NetBreakdown(
        gross=gross,
        value_of_use=value_of_use,
        maintenance=maintenance,
        electric_gross=electric_gross,
        taxable=taxable,
        tax_raw=raw_tax,
        credits=credits,
        income_tax=income_tax,
        national_insurance=national_insurance,
        health=health,
        pension=pension,
        study_fund=study_fund,
        participation=participation,
        family_share=family_share,
        net=net,
    )
