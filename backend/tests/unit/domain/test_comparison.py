"""comparison.compare(): today plus N alternatives, ineligible alternatives
carry a reason and no guessed numbers (BR-12), and the diff uses the display
rule (CALC-10: displayed alt minus displayed today)."""

from __future__ import annotations

from decimal import Decimal

from app.config.rules_schema import RulesConfig
from app.domain.comparison import compare
from app.domain.eligibility import Eligible, Ineligible, check_car_choice
from app.domain.models import CarScenario
from tests.fixtures.sample_employees import GOLDEN_CASES


def test_compare_reproduces_e001_reference(rules_config: RulesConfig) -> None:
    case = next(c for c in GOLDEN_CASES if c.id == "E-001")
    eligibility = check_car_choice(case.profile.group, "ג", rules_config)
    result = compare(case.profile, case.today, [(case.alternative, eligibility)], rules_config)

    assert result.today_net_display == case.net_today_display
    alt_result = result.alternatives[0]
    assert alt_result.net_display == case.net_alt_display
    assert alt_result.diff_display == case.diff_display
    assert alt_result.explanation == (
        "שווי שימוש 4,070 → 3,130 ₪ · +250 ₪ נטו החזר חשמל (מגולם)"
    )


def test_compare_marks_ineligible_alternative_with_no_numbers(rules_config: RulesConfig) -> None:
    case = next(c for c in GOLDEN_CASES if c.id == "E-001")  # group ג
    ineligible_scenario = CarScenario(
        label="SEAL (2025)",  # group ד car
        value_of_use=Decimal(4970),
        drive_code="3",
        participation=Decimal(500),
        participation_source="catalogue_default",
    )
    eligibility = check_car_choice(case.profile.group, "ד", rules_config)
    result = compare(
        case.profile, case.today, [(ineligible_scenario, eligibility)], rules_config
    )

    alt_result = result.alternatives[0]
    assert isinstance(alt_result.eligibility, Ineligible)
    assert alt_result.breakdown is None
    assert alt_result.net_display is None
    assert alt_result.diff_display is None
    assert alt_result.explanation is None


def test_compare_handles_multiple_alternatives_independently(rules_config: RulesConfig) -> None:
    case = next(c for c in GOLDEN_CASES if c.id == "E-004")
    eligible = Eligible(reason="test")
    result = compare(
        case.profile,
        case.today,
        [(case.alternative, eligible), (case.today, eligible)],
        rules_config,
    )
    assert len(result.alternatives) == 2
    assert result.alternatives[0].net_display == case.net_alt_display
    # comparing today against itself: zero diff
    assert result.alternatives[1].diff_display == 0
