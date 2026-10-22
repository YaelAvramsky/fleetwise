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
CAR_OVER_BUDGET = "עלות הרכב גבוהה מתקציב הקבוצה שלו, והכללים לא קובעים מי משלם את הפער"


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


def _maintenance_tax_note(taxable: bool) -> str:
    return "חייבת במס" if taxable else "פטורה ממס"


def _car_removed_for_waiver(
    old_value_of_use: Decimal, new_maintenance: Decimal, maintenance_taxable: bool
) -> str:
    return (
        f"בוטל שווי שימוש {_format_amount(old_value_of_use)} ₪, "
        f"נוספה אחזקה {_format_amount(new_maintenance)} ₪ "
        f"({_maintenance_tax_note(maintenance_taxable)})"
    )


def _value_of_use_added(value_of_use: Decimal) -> str:
    return f"נוסף שווי שימוש {_format_amount(value_of_use)} ₪"


def _maintenance_added(maintenance: Decimal, maintenance_taxable: bool) -> str:
    return (
        f"נוספה אחזקה {_format_amount(maintenance)} ₪ "
        f"({_maintenance_tax_note(maintenance_taxable)})"
    )


def _maintenance_change(before: Decimal, after: Decimal) -> str:
    return f"אחזקה {_format_amount(before)} → {_format_amount(after)} ₪"


def _electric_bonus_clause(bonus: int, grossed_up: bool) -> str:
    # BR-07: only the gross-up guarantees the exact net amount; the simple
    # option adds the amount as taxable gross pay.
    if grossed_up:
        return f"+{bonus} ₪ נטו החזר חשמל (מגולם)"
    return f"+{bonus} ₪ ברוטו החזר חשמל (חייב במס)"


def _electric_bonus_removed(bonus: int, grossed_up: bool) -> str:
    return f"בוטל החזר חשמל {bonus} ₪ {'נטו' if grossed_up else 'ברוטו'}"


def _participation_change(before: Decimal, after: Decimal) -> str:
    return f"השתתפות {_format_amount(before)} → {_format_amount(after)} ₪"


def _family_share_clause(amount: Decimal) -> str:
    return f"חלק העובד בפער המסלול המשפחתי {_format_amount(amount)} ₪"


def _family_share_change(before: Decimal, after: Decimal) -> str:
    return f"חלק העובד בפער המסלול המשפחתי {_format_amount(before)} → {_format_amount(after)} ₪"


def _change_in_kind(
    today: Scenario,
    today_breakdown: NetBreakdown,
    alternative: Scenario,
    alt_breakdown: NetBreakdown,
    maintenance_taxable: bool,
) -> str | None:
    """What replaced what: value of use and/or maintenance, by the kind of
    today's situation and of the alternative (car, waiver, no car)."""
    if isinstance(alternative, CarScenario):
        if isinstance(today, CarScenario):
            if today_breakdown.value_of_use == alt_breakdown.value_of_use:
                return None
            return _value_of_use_change(today_breakdown.value_of_use, alt_breakdown.value_of_use)
        if isinstance(today, WaiverScenario):
            return _car_added_from_waiver(alt_breakdown.value_of_use, today.maintenance)
        return _value_of_use_added(alt_breakdown.value_of_use)
    if isinstance(alternative, WaiverScenario):
        if isinstance(today, CarScenario):
            return _car_removed_for_waiver(
                today_breakdown.value_of_use, alternative.maintenance, maintenance_taxable
            )
        if isinstance(today, WaiverScenario):
            if today.maintenance == alternative.maintenance:
                return None
            return _maintenance_change(today.maintenance, alternative.maintenance)
        return _maintenance_added(alternative.maintenance, maintenance_taxable)
    return None


def build_two_line_explanation(
    today: Scenario,
    today_breakdown: NetBreakdown,
    alternative: Scenario,
    alt_breakdown: NetBreakdown,
    electric_bonus: int,
    *,
    electric_grossed_up: bool = True,
    maintenance_taxable: bool = True,
) -> str:
    """Models the ``חישובים.למה`` column: a short, driver-ordered summary of
    what changed between today and this alternative (UIE-03). Only what
    differs is named - an electric bonus or a family-gap share that today's
    car already has is not presented as a gain."""
    clauses: list[str] = []

    kind_change = _change_in_kind(
        today, today_breakdown, alternative, alt_breakdown, maintenance_taxable
    )
    if kind_change is not None:
        clauses.append(kind_change)

    today_electric = today_breakdown.electric_gross > Decimal(0)
    alt_electric = alt_breakdown.electric_gross > Decimal(0)
    if alt_electric and not today_electric:
        clauses.append(_electric_bonus_clause(electric_bonus, electric_grossed_up))
    elif today_electric and not alt_electric:
        clauses.append(_electric_bonus_removed(electric_bonus, electric_grossed_up))

    if today_breakdown.participation != alt_breakdown.participation:
        clauses.append(
            _participation_change(today_breakdown.participation, alt_breakdown.participation)
        )

    if today_breakdown.family_share != alt_breakdown.family_share:
        if today_breakdown.family_share == Decimal(0):
            clauses.append(_family_share_clause(alt_breakdown.family_share))
        else:
            clauses.append(
                _family_share_change(today_breakdown.family_share, alt_breakdown.family_share)
            )

    return " · ".join(clauses)
