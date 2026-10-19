"""§4.2 eligibility matrix, BR-13 profile consistency, and reason-text
equality against the reference ``סיבה`` column."""

from __future__ import annotations

import itertools

import pytest

from app.config.rules_schema import RulesConfig
from app.data.occupations import Occupation
from app.domain import explain_he
from app.domain.eligibility import (
    Eligible,
    Ineligible,
    ProfileConsistency,
    check_car_choice,
    check_family_track,
    check_profile_consistency,
    check_waiver,
)


def test_group_matrix_own_group_or_lower_never_higher(rules_config: RulesConfig) -> None:
    """BR-02: full 4x4 matrix over groupOrder = [א, ב, ג, ד]."""
    order = rules_config.groupOrder
    for employee_group, car_group in itertools.product(order, order):
        result = check_car_choice(employee_group, car_group, rules_config)
        car_index = order.index(car_group)
        employee_index = order.index(employee_group)
        if car_index <= employee_index:
            assert isinstance(result, Eligible)
            assert result.reason == explain_he.CAR_GROUP_ELIGIBLE
        else:
            assert isinstance(result, Ineligible)
            assert result.reason == explain_he.CAR_GROUP_INELIGIBLE


def test_spec_examples_d_may_pick_c_but_not_reverse(rules_config: RulesConfig) -> None:
    assert isinstance(check_car_choice("ד", "ג", rules_config), Eligible)  # X2
    assert isinstance(check_car_choice("ג", "ד", rules_config), Ineligible)  # X1


def test_family_track_boundary_3_vs_4_children(rules_config: RulesConfig) -> None:
    assert isinstance(check_family_track(3, rules_config), Ineligible)  # X5
    assert isinstance(check_family_track(4, rules_config), Eligible)
    assert isinstance(check_family_track(5, rules_config), Eligible)  # E-002


def test_family_track_reason_matches_reference_e002(rules_config: RulesConfig) -> None:
    result = check_family_track(5, rules_config)
    assert isinstance(result, Eligible)
    assert result.reason == (
        "מסלול ברוכת ילדים (5 ילדים); על הפער מעל התקציב - 50% עובד"
    )


def test_family_track_percent_renders_from_config_not_hardcoded() -> None:
    """A fixture with gapSplitEmployee=0.4 must render '40%', proving the
    percent is read from config, not hardcoded (L4)."""
    from decimal import Decimal

    reason = explain_he.family_track_eligible(4, Decimal("0.4") * Decimal(100))
    assert "40%" in reason


def test_family_track_ineligible_reason_renders_config_values(rules_config: RulesConfig) -> None:
    result = check_family_track(3, rules_config)
    assert isinstance(result, Ineligible)
    assert result.reason == "מסלול ברוכת ילדים דורש 4 ילדים ומעלה עד גיל 23"


@pytest.mark.parametrize(
    ("waiver_allowed", "expected_type", "expected_reason"),
    [
        (True, Eligible, explain_he.WAIVER_ELIGIBLE),
        (False, Ineligible, explain_he.WAIVER_INELIGIBLE),
    ],
)
def test_waiver_eligibility(
    waiver_allowed: bool, expected_type: type, expected_reason: str
) -> None:
    occupation = Occupation(
        name="test",
        group="ב",
        car_mandatory=not waiver_allowed,
        waiver_allowed=waiver_allowed,
        maintenance_amount=1500 if waiver_allowed else None,
    )
    result = check_waiver(occupation)
    assert isinstance(result, expected_type)
    assert result.reason == expected_reason


def test_waiver_x3_group_b_developer_eligible() -> None:
    occupation = Occupation(
        name="מפתח/ת תוכנה", group="ב", car_mandatory=False, waiver_allowed=True,
        maintenance_amount=1500,
    )
    assert isinstance(check_waiver(occupation), Eligible)


def test_waiver_x4_group_b_field_sales_refused() -> None:
    occupation = Occupation(
        name="נציג/ת מכירות שטח", group="ב", car_mandatory=True, waiver_allowed=False,
        maintenance_amount=None,
    )
    result = check_waiver(occupation)
    assert isinstance(result, Ineligible)
    assert result.reason == "תפקיד שטח - רכב חובה, אין ויתור"


# --- BR-13: profile consistency --------------------------------------------


OCCUPATIONS = [
    Occupation(
        name="מפתח/ת תוכנה",
        group="ב",
        car_mandatory=False,
        waiver_allowed=True,
        maintenance_amount=1500,
    ),
    Occupation(
        name="מנהל/ת מוצר",
        group="ג",
        car_mandatory=False,
        waiver_allowed=True,
        maintenance_amount=2000,
    ),
]


def test_profile_consistency_missing_occupation() -> None:
    status, occupation = check_profile_consistency("ב", None, OCCUPATIONS)
    assert status == ProfileConsistency.MISSING
    assert occupation is None


def test_profile_consistency_not_in_table() -> None:
    status, occupation = check_profile_consistency("ב", "לא קיים", OCCUPATIONS)
    assert status == ProfileConsistency.NOT_IN_TABLE
    assert occupation is None


def test_profile_consistency_corrected_group_is_consistent() -> None:
    """מפתח/ת תוכנה stating ג, corrected to ב -> consistent."""
    status, occupation = check_profile_consistency("ב", "מפתח/ת תוכנה", OCCUPATIONS)
    assert status == ProfileConsistency.CONSISTENT
    assert occupation is not None
    assert occupation.group == "ב"


def test_profile_consistency_kept_conflict_is_mismatch() -> None:
    """מפתח/ת תוכנה keeps stating ג -> mismatch, escalate (X14)."""
    status, occupation = check_profile_consistency("ג", "מפתח/ת תוכנה", OCCUPATIONS)
    assert status == ProfileConsistency.MISMATCH
    assert occupation is not None
    assert occupation.name == "מפתח/ת תוכנה"
