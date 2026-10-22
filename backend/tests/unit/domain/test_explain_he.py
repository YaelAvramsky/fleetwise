"""The two-line explanation reproduces the ``חישובים.למה`` column (UIE-03)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.config.rules_schema import RulesConfig
from app.domain.comparison import compare
from app.domain.eligibility import Eligible
from app.domain.explain_he import build_two_line_explanation
from app.domain.models import CarScenario, NoCarScenario, Scenario, WaiverScenario
from app.domain.net_calc import scenario_net
from tests.fixtures.sample_employees import GOLDEN_CASES, GoldenCase

EXPECTED_EXPLANATIONS = {
    "E-001": "שווי שימוש 4,070 → 3,130 ₪ · +250 ₪ נטו החזר חשמל (מגולם)",
    "E-002": (
        "שווי שימוש 2,950 → 8,120 ₪ · השתתפות 250 → 500 ₪ · "
        "חלק העובד בפער המסלול המשפחתי 1,150 ₪"
    ),
    "E-003": (
        "נוסף שווי שימוש 2,430 ₪ ובוטלה אחזקה 1,500 ₪ · "
        "+250 ₪ נטו החזר חשמל (מגולם) · השתתפות 0 → 250 ₪"
    ),
    "E-004": (
        "שווי שימוש 4,790 → 2,930 ₪ · +250 ₪ נטו החזר חשמל (מגולם) · "
        "השתתפות 400 → 300 ₪"
    ),
    "E-005": "בוטל שווי שימוש 4,570 ₪, נוספה אחזקה 2,000 ₪ (חייבת במס) · השתתפות 350 → 0 ₪",
    "E-006": "שווי שימוש 5,150 → 4,150 ₪ · +250 ₪ נטו החזר חשמל (מגולם)",
}


@pytest.mark.parametrize("case", GOLDEN_CASES, ids=lambda c: c.id)
def test_explanation_matches_reference_lamah_column_exactly(
    case: GoldenCase, rules_config: RulesConfig
) -> None:
    today_breakdown = scenario_net(case.profile, case.today, rules_config)
    alt_breakdown = scenario_net(case.profile, case.alternative, rules_config)
    explanation = build_two_line_explanation(
        case.today,
        today_breakdown,
        case.alternative,
        alt_breakdown,
        rules_config.electric.netBonus,
    )
    assert explanation == EXPECTED_EXPLANATIONS[case.id]


def test_simple_gross_bonus_is_never_described_as_an_exact_net_amount(
    rules_config: RulesConfig,
) -> None:
    """BR-07: under ``method: gross`` the bonus is taxable gross pay, so the
    explanation must not promise "+250 net, grossed up"."""
    gross_rules = rules_config.model_copy(
        update={"electric": rules_config.electric.model_copy(update={"method": "gross"})}
    )
    case = next(c for c in GOLDEN_CASES if c.id == "E-001")
    today_breakdown = scenario_net(case.profile, case.today, gross_rules)
    alt_breakdown = scenario_net(case.profile, case.alternative, gross_rules)
    explanation = build_two_line_explanation(
        case.today,
        today_breakdown,
        case.alternative,
        alt_breakdown,
        gross_rules.electric.netBonus,
        electric_grossed_up=False,
    )
    assert explanation == "שווי שימוש 4,070 → 3,130 ₪ · +250 ₪ ברוטו החזר חשמל (חייב במס)"

    # compare() picks the wording from the configured method.
    (result,) = compare(
        case.profile, case.today, [(case.alternative, Eligible(reason="x"))], gross_rules
    ).alternatives
    assert result.explanation == explanation
    (default,) = compare(
        case.profile, case.today, [(case.alternative, Eligible(reason="x"))], rules_config
    ).alternatives
    assert default.explanation == EXPECTED_EXPLANATIONS["E-001"]


# --- Transitions the six references do not cover ---------------------------


def _e001() -> GoldenCase:
    return next(c for c in GOLDEN_CASES if c.id == "E-001")


def _car(label: str, vou: int, drive: str, participation: int) -> CarScenario:
    return CarScenario(
        label=label,
        value_of_use=Decimal(vou),
        drive_code=drive,
        participation=Decimal(participation),
        participation_source="catalogue_default",
    )


def _explain(
    rules: RulesConfig, today: Scenario, alternative: Scenario, *, taxable: bool = True
) -> str:
    profile = _e001().profile
    return build_two_line_explanation(
        today,
        scenario_net(profile, today, rules),
        alternative,
        scenario_net(profile, alternative, rules),
        rules.electric.netBonus,
        maintenance_taxable=taxable,
    )


def test_an_electric_bonus_kept_from_today_is_not_a_gain_x15(rules_config: RulesConfig) -> None:
    kona, mg4 = _car("KONA EV", 2960, "3", 250), _car("MG4", 2430, "3", 250)
    assert _explain(rules_config, kona, mg4) == "שווי שימוש 2,960 → 2,430 ₪"


def test_leaving_an_electric_car_names_the_lost_bonus(rules_config: RulesConfig) -> None:
    atto, tucson = _car("ATTO 3", 3130, "3", 300), _car("TUCSON", 4790, "0", 400)
    assert _explain(rules_config, atto, tucson) == (
        "שווי שימוש 3,130 → 4,790 ₪ · בוטל החזר חשמל 250 ₪ נטו · השתתפות 300 → 400 ₪"
    )
    waiver = WaiverScenario(label="ויתור", maintenance=Decimal(2000))
    assert _explain(rules_config, atto, waiver) == (
        "בוטל שווי שימוש 3,130 ₪, נוספה אחזקה 2,000 ₪ (חייבת במס) · "
        "בוטל החזר חשמל 250 ₪ נטו · השתתפות 300 → 0 ₪"
    )


def test_no_car_today_names_what_is_added(rules_config: RulesConfig) -> None:
    atto = _car("ATTO 3", 3130, "3", 300)
    assert _explain(rules_config, NoCarScenario(), atto) == (
        "נוסף שווי שימוש 3,130 ₪ · +250 ₪ נטו החזר חשמל (מגולם) · השתתפות 0 → 300 ₪"
    )
    waiver = WaiverScenario(label="ויתור", maintenance=Decimal(2000))
    assert _explain(rules_config, NoCarScenario(), waiver) == "נוספה אחזקה 2,000 ₪ (חייבת במס)"


def test_a_different_maintenance_amount_is_named(rules_config: RulesConfig) -> None:
    today = WaiverScenario(label="ויתור", maintenance=Decimal(1400))
    alternative = WaiverScenario(label="ויתור", maintenance=Decimal(1500))
    assert _explain(rules_config, today, alternative) == "אחזקה 1,400 → 1,500 ₪"


def test_maintenance_tax_wording_follows_the_rules(rules_config: RulesConfig) -> None:
    mazda = _car("MAZDA 3", 4570, "0", 350)
    waiver = WaiverScenario(label="ויתור", maintenance=Decimal(2000))
    assert "(פטורה ממס)" in _explain(rules_config, mazda, waiver, taxable=False)
