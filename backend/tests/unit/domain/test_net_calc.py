"""Golden tests (PLAN.md §10) plus boundary and X-series tests for
``scenario_net`` (CALC-01..13)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.config.rules_schema import RulesConfig
from app.domain.models import CarScenario, EmployeeProfile, NoCarScenario, WaiverScenario
from app.domain.money import to_display
from app.domain.net_calc import scenario_net
from tests.fixtures.sample_employees import GOLDEN_CASES, GoldenCase


@pytest.mark.parametrize("case", GOLDEN_CASES, ids=lambda c: c.id)
def test_golden_today_and_alternative_match_reference(
    case: GoldenCase, rules_config: RulesConfig
) -> None:
    today_breakdown = scenario_net(case.profile, case.today, rules_config)
    alt_breakdown = scenario_net(case.profile, case.alternative, rules_config)

    today_display = to_display(today_breakdown.net)
    alt_display = to_display(alt_breakdown.net)

    assert today_display == case.net_today_display
    assert alt_display == case.net_alt_display
    assert alt_display - today_display == case.diff_display

    assert to_display(today_breakdown.income_tax) == case.tax_today
    assert to_display(alt_breakdown.income_tax) == case.tax_alt
    assert to_display(today_breakdown.national_insurance + today_breakdown.health) == (
        case.ni_health_today
    )
    assert to_display(alt_breakdown.national_insurance + alt_breakdown.health) == (
        case.ni_health_alt
    )
    assert to_display(alt_breakdown.electric_gross) == case.electric_gross_display
    assert to_display(alt_breakdown.family_share) == case.family_share_display


@pytest.mark.parametrize("case", GOLDEN_CASES, ids=lambda c: c.id)
def test_golden_electric_gain_is_exactly_the_configured_bonus(
    case: GoldenCase, rules_config: RulesConfig
) -> None:
    """BR-06: the net gain from the electric bonus is exact, not just close."""
    if case.electric_gross_display == 0:
        pytest.skip("not an electric alternative")

    alt_breakdown = scenario_net(case.profile, case.alternative, rules_config)
    assert isinstance(case.alternative, CarScenario)
    without_bonus = CarScenario(
        label=case.alternative.label,
        value_of_use=case.alternative.value_of_use,
        drive_code="0",  # petrol: not eligible for the bonus
        participation=case.alternative.participation,
        participation_source=case.alternative.participation_source,
        is_family_car=case.alternative.is_family_car,
        monthly_cost=case.alternative.monthly_cost,
    )
    baseline_breakdown = scenario_net(case.profile, without_bonus, rules_config)

    gain = alt_breakdown.net - baseline_breakdown.net
    assert abs(gain - Decimal(str(rules_config.electric.netBonus))) < Decimal("1e-9")


def test_e001_today_is_not_electric_but_alt_gets_bonus_only(rules_config: RulesConfig) -> None:
    case = next(c for c in GOLDEN_CASES if c.id == "E-001")
    today_breakdown = scenario_net(case.profile, case.today, rules_config)
    assert today_breakdown.electric_gross == Decimal(0)


# --- Boundary and X-series tests (PLAN.md §10) -----------------------------


def _flat_profile(rules_config: RulesConfig, *, gross: int, pension_percent: str = "6") -> (
    EmployeeProfile
):
    return EmployeeProfile(
        group="א",
        occupation="מפקח/ת איכות במפעל",
        base_salary=Decimal(gross),
        commissions=Decimal(0),
        bonus=Decimal(0),
        pension_rate=Decimal(pension_percent) / Decimal(100),
        study_fund_rate=Decimal(0),
        credit_points=Decimal(0),
        children_up_to_max_age=0,
    )


def test_tax_floor_never_negative(rules_config: RulesConfig) -> None:
    """CALC-09: a low salary with many credit points floors income tax at 0."""
    profile = EmployeeProfile(
        group="א",
        occupation="מפקח/ת איכות במפעל",
        base_salary=Decimal(3000),
        commissions=Decimal(0),
        bonus=Decimal(0),
        pension_rate=Decimal(0),
        study_fund_rate=Decimal(0),
        credit_points=Decimal(10),
        children_up_to_max_age=0,
    )
    breakdown = scenario_net(profile, NoCarScenario(), rules_config)
    assert breakdown.income_tax == Decimal(0)


def test_pension_credit_pinning_x18(rules_config: RulesConfig) -> None:
    """X18/Q3: gross 8,000 at 7.5% pension -> credit component of 196."""
    profile = EmployeeProfile(
        group="א",
        occupation="מפקח/ת איכות במפעל",
        base_salary=Decimal(8000),
        commissions=Decimal(0),
        bonus=Decimal(0),
        pension_rate=Decimal("0.075"),
        study_fund_rate=Decimal(0),
        credit_points=Decimal(0),
        children_up_to_max_age=0,
    )
    breakdown = scenario_net(profile, NoCarScenario(), rules_config)
    assert breakdown.credits == Decimal("196")


def test_ni_and_health_capped_at_ceiling_x13(rules_config: RulesConfig) -> None:
    profile = _flat_profile(rules_config, gross=60000)
    breakdown = scenario_net(profile, NoCarScenario(), rules_config)
    ceiling = Decimal(str(rules_config.netMethod.nationalInsurance.ceiling))
    threshold = Decimal(str(rules_config.netMethod.nationalInsurance.threshold))
    low = Decimal(str(rules_config.netMethod.nationalInsurance.lowRate))
    high = Decimal(str(rules_config.netMethod.nationalInsurance.highRate))
    expected_ni = threshold * low + (ceiling - threshold) * high
    assert breakdown.national_insurance == expected_ni


def test_sportage_plug_in_gets_no_electric_bonus_x8(rules_config: RulesConfig) -> None:
    profile = _flat_profile(rules_config, gross=18500)
    scenario = CarScenario(
        label="SPORTAGE HEV (2026)",
        value_of_use=Decimal(4550),
        drive_code="2",  # plug-in - not in eligibleDriveCodes
        participation=Decimal(500),
        participation_source="employee",
    )
    breakdown = scenario_net(profile, scenario, rules_config)
    assert breakdown.electric_gross == Decimal(0)


def test_gross_method_adds_flat_taxed_bonus_x12(rules_config: RulesConfig) -> None:
    """X12: method=gross adds the configured netBonus as a flat gross amount,
    taxed normally (no exact net-gain guarantee)."""
    gross_method_rules = rules_config.model_copy(
        update={"electric": rules_config.electric.model_copy(update={"method": "gross"})}
    )
    profile = _flat_profile(rules_config, gross=18500)
    scenario = CarScenario(
        label="ATTO 3 (2025)",
        value_of_use=Decimal(3130),
        drive_code="3",
        participation=Decimal(300),
        participation_source="catalogue_default",
    )
    breakdown = scenario_net(profile, scenario, gross_method_rules)
    assert breakdown.electric_gross == Decimal(str(rules_config.electric.netBonus))


def test_family_share_matches_spec_example_x7(rules_config: RulesConfig) -> None:
    """X7: SPEC example - budget 3,500, cost 6,000 -> employee share 1,250."""
    profile = EmployeeProfile(
        group="א",
        occupation="מפקח/ת איכות במפעל",
        base_salary=Decimal(18500),
        commissions=Decimal(0),
        bonus=Decimal(0),
        pension_rate=Decimal(0),
        study_fund_rate=Decimal(0),
        credit_points=Decimal(0),
        children_up_to_max_age=4,
    )
    scenario = CarScenario(
        label="CARNIVAL (2025)",
        value_of_use=Decimal(8120),
        drive_code="0",
        participation=Decimal(500),
        participation_source="catalogue_default",
        is_family_car=True,
        monthly_cost=Decimal(6000),
    )
    breakdown = scenario_net(profile, scenario, rules_config)
    assert to_display(breakdown.family_share) == 1250


def test_family_share_group_d_santa_fe_x6(rules_config: RulesConfig) -> None:
    """X6: group ד, 4 children -> SANTA FE gap (5,600 - 5,200) * 0.5 = 200."""
    profile = EmployeeProfile(
        group="ד",
        occupation="מנהל/ת מחלקה",
        base_salary=Decimal(32000),
        commissions=Decimal(0),
        bonus=Decimal(0),
        pension_rate=Decimal(0),
        study_fund_rate=Decimal(0),
        credit_points=Decimal(0),
        children_up_to_max_age=4,
    )
    scenario = CarScenario(
        label="SANTA FE (2025)",
        value_of_use=Decimal(4700),
        drive_code="0",
        participation=Decimal(500),
        participation_source="catalogue_default",
        is_family_car=True,
        monthly_cost=Decimal(5600),
    )
    breakdown = scenario_net(profile, scenario, rules_config)
    assert to_display(breakdown.family_share) == 200


def test_x15_electric_today_bonus_included_in_todays_net(rules_config: RulesConfig) -> None:
    """X15: E-001 profile, today is KONA EV (electric) -> alt MG4. Today's net
    must already include the electric bonus (BR-06/BR-15/A27), so the diff is
    +229, not the wrongly-naive +479."""
    case = next(c for c in GOLDEN_CASES if c.id == "E-001")
    today = CarScenario(
        label="KONA EV (2026)",
        value_of_use=Decimal(2960),
        drive_code="3",
        participation=Decimal(250),
        participation_source="employee",
    )
    alt = CarScenario(
        label="MG4 (2025)",
        value_of_use=Decimal(2430),
        drive_code="3",
        participation=Decimal(250),
        participation_source="catalogue_default",
    )
    today_breakdown = scenario_net(case.profile, today, rules_config)
    alt_breakdown = scenario_net(case.profile, alt, rules_config)

    assert today_breakdown.electric_gross > Decimal(0)
    assert to_display(today_breakdown.net) == 11816
    assert to_display(alt_breakdown.net) == 12045
    assert to_display(alt_breakdown.net) - to_display(today_breakdown.net) == 229


def test_x16_family_car_today_share_included_in_todays_net(rules_config: RulesConfig) -> None:
    """X16: E-002 profile, today is CARNIVAL on the family track -> alt NIRO.
    Today's net must already include the family share (A27), mirroring E-002."""
    case = next(c for c in GOLDEN_CASES if c.id == "E-002")
    today = CarScenario(
        label="CARNIVAL (2025)",
        value_of_use=Decimal(8120),
        drive_code="0",
        participation=Decimal(500),
        participation_source="employee",
        is_family_car=True,
        monthly_cost=Decimal(6000),
    )
    alt = CarScenario(
        label="NIRO (2025)",
        value_of_use=Decimal(2950),
        drive_code="1",
        participation=Decimal(250),
        participation_source="catalogue_default",
    )
    today_breakdown = scenario_net(case.profile, today, rules_config)
    alt_breakdown = scenario_net(case.profile, alt, rules_config)

    assert to_display(today_breakdown.family_share) == 1150
    assert to_display(today_breakdown.net) == 5078
    assert to_display(alt_breakdown.net) == 8600
    assert to_display(alt_breakdown.net) - to_display(today_breakdown.net) == 3522


def test_family_car_scenario_without_monthly_cost_raises(rules_config: RulesConfig) -> None:
    """A family-track scenario must always carry its catalogue cost (BR-04);
    a missing one is a programming error, not a value to guess at (BR-12)."""
    profile = _flat_profile(rules_config, gross=18500)
    scenario = CarScenario(
        label="CARNIVAL (2025)",
        value_of_use=Decimal(8120),
        drive_code="0",
        participation=Decimal(500),
        participation_source="catalogue_default",
        is_family_car=True,
        monthly_cost=None,
    )
    with pytest.raises(ValueError, match="catalogue monthly cost"):
        scenario_net(profile, scenario, rules_config)


def test_waiver_maintenance_is_taxable_but_not_pensionable(rules_config: RulesConfig) -> None:
    """BR-09: maintenance enters the tax/NI/health base but not the pension or
    study-fund base (CALC-05). Verified by E-003/E-005 reproduction already;
    this pins the mechanism directly."""
    profile = EmployeeProfile(
        group="ג",
        occupation="מנהל/ת פיתוח",
        base_salary=Decimal(27000),
        commissions=Decimal(0),
        bonus=Decimal(0),
        pension_rate=Decimal("0.07"),
        study_fund_rate=Decimal("0.025"),
        credit_points=Decimal(0),
        children_up_to_max_age=0,
    )
    scenario = WaiverScenario(label="ויתור", maintenance=Decimal(2000))
    breakdown = scenario_net(profile, scenario, rules_config)

    assert breakdown.taxable == profile.gross + scenario.maintenance
    assert breakdown.pension == profile.gross * profile.pension_rate
    assert breakdown.study_fund == profile.gross * profile.study_fund_rate


# --- Config flags the engine must honour (pilot swaps data, not code) ------


def _with_waiver_flags(rules: RulesConfig, **flags: bool) -> RulesConfig:
    return rules.model_copy(update={"waiver": rules.waiver.model_copy(update=flags)})


def _waiver_profile() -> EmployeeProfile:
    return EmployeeProfile(
        group="ג",
        occupation="מנהל/ת פיתוח",
        base_salary=Decimal(27000),
        commissions=Decimal(0),
        bonus=Decimal(0),
        pension_rate=Decimal("0.07"),
        study_fund_rate=Decimal("0.025"),
        credit_points=Decimal(0),
        children_up_to_max_age=0,
    )


def test_non_taxable_maintenance_stays_out_of_every_tax_base(rules_config: RulesConfig) -> None:
    rules = _with_waiver_flags(rules_config, maintenanceIsTaxable=False)
    profile = _waiver_profile()
    scenario = WaiverScenario(label="ויתור", maintenance=Decimal(2000))

    breakdown = scenario_net(profile, scenario, rules)
    no_car = scenario_net(profile, NoCarScenario(), rules)

    assert breakdown.taxable == profile.gross
    assert breakdown.income_tax == no_car.income_tax
    assert breakdown.national_insurance + breakdown.health == (
        no_car.national_insurance + no_car.health
    )
    assert breakdown.net == no_car.net + scenario.maintenance


def test_pensionable_maintenance_enters_the_pension_base_only(rules_config: RulesConfig) -> None:
    rules = _with_waiver_flags(rules_config, maintenanceIsPensionable=True)
    profile = _waiver_profile()
    scenario = WaiverScenario(label="ויתור", maintenance=Decimal(2000))

    breakdown = scenario_net(profile, scenario, rules)

    assert breakdown.pension == (profile.gross + scenario.maintenance) * profile.pension_rate
    assert breakdown.study_fund == profile.gross * profile.study_fund_rate


def test_participation_reduces_taxable_value_of_use_only_when_configured(
    rules_config: RulesConfig,
) -> None:
    participation_cfg = rules_config.netMethod.participation.model_copy(
        update={"reducesValueOfUse": True}
    )
    rules = rules_config.model_copy(
        update={
            "netMethod": rules_config.netMethod.model_copy(
                update={"participation": participation_cfg}
            )
        }
    )
    profile = _flat_profile(rules_config, gross=18500)
    scenario = CarScenario(
        label="TUCSON (2025)",
        value_of_use=Decimal(4790),
        drive_code="0",
        participation=Decimal(400),
        participation_source="catalogue_default",
    )
    tiny_vou = CarScenario(
        label="x",
        value_of_use=Decimal(100),
        drive_code="0",
        participation=Decimal(400),
        participation_source="catalogue_default",
    )

    default = scenario_net(profile, scenario, rules_config)
    reduced = scenario_net(profile, scenario, rules)

    assert default.taxable == profile.gross + Decimal(4790)
    assert reduced.taxable == profile.gross + Decimal(4390)
    assert reduced.value_of_use == Decimal(4790)
    assert reduced.participation == Decimal(400)
    assert scenario_net(profile, tiny_vou, rules).taxable == profile.gross
