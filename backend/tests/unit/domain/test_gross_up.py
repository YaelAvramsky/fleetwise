"""§4.4: the electric gross-up is exact, including across a bracket boundary."""

from __future__ import annotations

from decimal import Decimal

from app.config.rules_schema import RulesConfig
from app.domain.gross_up import solve_gross_up
from app.domain.models import CarScenario, EmployeeProfile
from app.domain.net_calc import scenario_net
from tests.fixtures.sample_employees import GOLDEN_CASES


def _net_bonus(rules_config: RulesConfig) -> Decimal:
    return Decimal(str(rules_config.electric.netBonus))


def test_gross_up_matches_reference_31_percent_bracket(rules_config: RulesConfig) -> None:
    case = next(c for c in GOLDEN_CASES if c.id == "E-001")
    assert isinstance(case.alternative, CarScenario)
    credits_breakdown = scenario_net(case.profile, case.today, rules_config)
    taxable_before_bonus = case.profile.gross + case.alternative.value_of_use
    g = solve_gross_up(
        taxable_before_bonus,
        _net_bonus(rules_config),
        rules_config.netMethod,
        credits_breakdown.credits,
    )
    assert abs(g - Decimal("439.9085")) < Decimal("0.0001")


def test_gross_up_matches_reference_35_percent_bracket(rules_config: RulesConfig) -> None:
    case = next(c for c in GOLDEN_CASES if c.id == "E-003")
    assert isinstance(case.alternative, CarScenario)
    credits_breakdown = scenario_net(case.profile, case.alternative, rules_config)
    taxable_before_bonus = case.profile.gross + case.alternative.value_of_use
    g = solve_gross_up(
        taxable_before_bonus,
        _net_bonus(rules_config),
        rules_config.netMethod,
        credits_breakdown.credits,
    )
    assert abs(g - Decimal("473.2160")) < Decimal("0.0001")


def test_gross_up_exact_net_gain_for_every_golden_electric_alternative(
    rules_config: RulesConfig,
) -> None:
    """The plan's own tolerance: |net(G) - net(0) - netBonus| < 1e-9."""
    for case in GOLDEN_CASES:
        if case.electric_gross_display == 0:
            continue
        assert isinstance(case.alternative, CarScenario)
        alt_breakdown = scenario_net(case.profile, case.alternative, rules_config)
        baseline = CarScenario(
            label=case.alternative.label,
            value_of_use=case.alternative.value_of_use,
            drive_code="0",
            participation=case.alternative.participation,
            participation_source=case.alternative.participation_source,
        )
        baseline_breakdown = scenario_net(case.profile, baseline, rules_config)
        gain = alt_breakdown.net - baseline_breakdown.net
        assert abs(gain - Decimal(str(rules_config.electric.netBonus))) < Decimal("1e-9")


def test_gross_up_crosses_a_bracket_boundary(rules_config: RulesConfig) -> None:
    """A taxable base placed right at a bracket threshold, with a bonus large
    enough to cross it, must still land on exactly +netBonus net."""
    profile = EmployeeProfile(
        group="ג",
        occupation="מנהל/ת פיתוח",
        base_salary=Decimal(16100),
        commissions=Decimal(0),
        bonus=Decimal(0),
        pension_rate=Decimal("0.06"),
        study_fund_rate=Decimal("0.025"),
        credit_points=Decimal("2.75"),
        children_up_to_max_age=0,
    )
    # taxable_before_bonus = 16100 + 50 = 16150, exactly the (16150, 0.31] boundary.
    scenario = CarScenario(
        label="test",
        value_of_use=Decimal(50),
        drive_code="3",
        participation=Decimal(0),
        participation_source="employee",
    )
    baseline = CarScenario(
        label="test",
        value_of_use=Decimal(50),
        drive_code="0",
        participation=Decimal(0),
        participation_source="employee",
    )
    alt_breakdown = scenario_net(profile, scenario, rules_config)
    baseline_breakdown = scenario_net(profile, baseline, rules_config)
    gain = alt_breakdown.net - baseline_breakdown.net
    assert abs(gain - Decimal(str(rules_config.electric.netBonus))) < Decimal("1e-9")
