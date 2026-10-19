"""The only source of eligibility-reason and comparison-explanation text
(§4.2). Every number in a text is rendered from config or engine output,
never hardcoded (L4).
"""

from __future__ import annotations

from decimal import Decimal

from app.domain.models import CarScenario, NetBreakdown, Scenario, WaiverScenario
from app.domain.money import to_display

CAR_GROUP_ELIGIBLE = "הרכב מהקבוצה שלך או נמוכה ממנה"
CAR_GROUP_INELIGIBLE = "הרכב מקבוצה גבוהה מקבוצת הזכאות שלך"
WAIVER_ELIGIBLE = "העיסוק מאפשר ויתור"
WAIVER_INELIGIBLE = "תפקיד שטח - רכב חובה, אין ויתור"
NON_CATALOGUE_ALTERNATIVE = "אפשר לבחור חלופה רק מתוך הקטלוג או ויתור"


def _format_percent(value: Decimal) -> str:
    rounded = value.to_integral_value()
    return str(rounded) if value == rounded else str(value)


def family_track_eligible(children: int, employee_share_percent: Decimal) -> str:
    return (
        f"מסלול ברוכת ילדים ({children} ילדים); "
        f"על הפער מעל התקציב - {_format_percent(employee_share_percent)}% עובד"
    )


def family_track_ineligible(min_children: int, child_max_age: int) -> str:
    return f"מסלול ברוכת ילדים דורש {min_children} ילדים ומעלה עד גיל {child_max_age}"


def _format_amount(amount: Decimal) -> str:
    return f"{to_display(amount):,}"


def _value_of_use_change(before: Decimal, after: Decimal) -> str:
    return f"שווי שימוש {_format_amount(before)} → {_format_amount(after)} ₪"


def _car_added_from_waiver(new_value_of_use: Decimal, old_maintenance: Decimal) -> str:
    return (
        f"נוסף שווי שימוש {_format_amount(new_value_of_use)} ₪ "
        f"ובוטלה אחזקה {_format_amount(old_maintenance)} ₪"
    )


def _car_removed_for_waiver(old_value_of_use: Decimal, new_maintenance: Decimal) -> str:
    return (
        f"בוטל שווי שימוש {_format_amount(old_value_of_use)} ₪, "
        f"נוספה אחזקה {_format_amount(new_maintenance)} ₪ (חייבת במס)"
    )


def _electric_bonus_clause(net_bonus: int) -> str:
    return f"+{net_bonus} ₪ נטו החזר חשמל (מגולם)"


def _participation_change(before: Decimal, after: Decimal) -> str:
    return f"השתתפות {_format_amount(before)} → {_format_amount(after)} ₪"


def _family_share_clause(amount: Decimal) -> str:
    return f"חלק העובד בפער המסלול המשפחתי {_format_amount(amount)} ₪"


def build_two_line_explanation(
    today: Scenario,
    today_breakdown: NetBreakdown,
    alternative: Scenario,
    alt_breakdown: NetBreakdown,
    electric_net_bonus: int,
) -> str:
    """Models the ``חישובים.למה`` column: a short, driver-ordered summary of
    what changed between today and this alternative (UIE-03)."""
    clauses: list[str] = []

    if isinstance(today, CarScenario) and isinstance(alternative, CarScenario):
        if today_breakdown.value_of_use != alt_breakdown.value_of_use:
            clauses.append(
                _value_of_use_change(today_breakdown.value_of_use, alt_breakdown.value_of_use)
            )
    elif isinstance(today, WaiverScenario) and isinstance(alternative, CarScenario):
        clauses.append(_car_added_from_waiver(alt_breakdown.value_of_use, today.maintenance))
    elif isinstance(today, CarScenario) and isinstance(alternative, WaiverScenario):
        clauses.append(
            _car_removed_for_waiver(today_breakdown.value_of_use, alternative.maintenance)
        )

    if alt_breakdown.electric_gross > Decimal(0):
        clauses.append(_electric_bonus_clause(electric_net_bonus))

    if today_breakdown.participation != alt_breakdown.participation:
        clauses.append(
            _participation_change(today_breakdown.participation, alt_breakdown.participation)
        )

    if alt_breakdown.family_share > Decimal(0):
        clauses.append(_family_share_clause(alt_breakdown.family_share))

    return " · ".join(clauses)
