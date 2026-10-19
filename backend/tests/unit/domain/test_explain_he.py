"""The two-line explanation reproduces the ``חישובים.למה`` column (UIE-03)."""

from __future__ import annotations

import pytest

from app.config.rules_schema import RulesConfig
from app.domain.explain_he import build_two_line_explanation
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
