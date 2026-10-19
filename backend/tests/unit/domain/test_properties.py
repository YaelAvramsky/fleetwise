"""Property tests (CALC-11): determinism and monotonicity, plus the electric
gain property, over randomised but realistic inputs (hypothesis)."""

from __future__ import annotations

import json
from dataclasses import asdict
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from app.config.rules_schema import RulesConfig
from app.domain.models import CarScenario, EmployeeProfile, NoCarScenario
from app.domain.net_calc import scenario_net

profiles = st.builds(
    EmployeeProfile,
    group=st.just("ג"),
    occupation=st.just("מנהל/ת מוצר"),
    base_salary=st.integers(min_value=5000, max_value=60000).map(Decimal),
    commissions=st.integers(min_value=0, max_value=5000).map(Decimal),
    bonus=st.integers(min_value=0, max_value=5000).map(Decimal),
    pension_rate=st.sampled_from(["0.05", "0.06", "0.065", "0.07", "0.075"]).map(Decimal),
    study_fund_rate=st.sampled_from(["0", "0.02", "0.025"]).map(Decimal),
    credit_points=st.sampled_from(["0", "1", "2.25", "2.75", "4"]).map(Decimal),
    children_up_to_max_age=st.integers(min_value=0, max_value=6),
)


@given(profile=profiles)
@settings(max_examples=50)
def test_determinism_same_inputs_same_outputs(
    profile: EmployeeProfile, rules_config: RulesConfig
) -> None:
    """CALC-11: pure functions - running it twice gives byte-identical output."""
    scenario = NoCarScenario()
    first = scenario_net(profile, scenario, rules_config)
    second = scenario_net(profile, scenario, rules_config)
    assert json.dumps(asdict(first), default=str) == json.dumps(asdict(second), default=str)


@given(profile=profiles, value_of_use=st.integers(min_value=0, max_value=10000))
@settings(max_examples=50)
def test_net_is_monotone_non_increasing_in_value_of_use(
    profile: EmployeeProfile, value_of_use: int, rules_config: RulesConfig
) -> None:
    """Net pay never increases when value of use (a taxable, non-cash amount)
    increases, all else equal."""
    low = CarScenario(
        label="a",
        value_of_use=Decimal(value_of_use),
        drive_code="0",
        participation=Decimal(0),
        participation_source="employee",
    )
    high = CarScenario(
        label="b",
        value_of_use=Decimal(value_of_use) + Decimal(500),
        drive_code="0",
        participation=Decimal(0),
        participation_source="employee",
    )
    low_net = scenario_net(profile, low, rules_config).net
    high_net = scenario_net(profile, high, rules_config).net
    assert high_net <= low_net


@given(profile=profiles, value_of_use=st.integers(min_value=0, max_value=10000))
@settings(max_examples=50)
def test_electric_gain_is_always_exactly_the_configured_bonus(
    profile: EmployeeProfile, value_of_use: int, rules_config: RulesConfig
) -> None:
    electric = CarScenario(
        label="electric",
        value_of_use=Decimal(value_of_use),
        drive_code="3",
        participation=Decimal(0),
        participation_source="employee",
    )
    petrol = CarScenario(
        label="petrol",
        value_of_use=Decimal(value_of_use),
        drive_code="0",
        participation=Decimal(0),
        participation_source="employee",
    )
    gain = scenario_net(profile, electric, rules_config).net - scenario_net(
        profile, petrol, rules_config
    ).net
    assert abs(gain - Decimal(str(rules_config.electric.netBonus))) < Decimal("1e-9")
