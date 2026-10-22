"""The six reference employees, read straight from the challenge workbook
(sheets ``עובדים לדוגמה`` and ``חישובים``) and run through the same
``compute`` bridge every screen uses - catalogue lookup, eligibility
selection, family-track detection and explanation text included. The
hand-copied fixtures in ``tests/fixtures/sample_employees.py`` pin the
engine; this pins the whole path to the supplied file itself, column by
column, so a copying slip in either place cannot hide a mismatch.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import openpyxl
import pytest

from app.api.compute import compute
from app.api.state_schemas import (
    AlternativeChoice,
    ConversationState,
    CurrentCatalogueCar,
    CurrentWaiver,
    ProfileState,
)
from app.app_data import AppData
from app.domain.money import to_display
from app.settings import settings

EMPLOYEES_SHEET = "עובדים לדוגמה"
CALCULATIONS_SHEET = "חישובים"
WAIVER_PREFIX = "ויתור"


@dataclass(frozen=True)
class WorkbookCase:
    employee: dict[str, Any]
    calculation: dict[str, Any]


def _sheet_rows(sheet_name: str) -> list[dict[str, Any]]:
    workbook = openpyxl.load_workbook(settings.challenge_xlsx_path, data_only=True, read_only=True)
    rows = list(workbook[sheet_name].iter_rows(values_only=True))
    header = [str(h).strip() for h in rows[0]]
    return [dict(zip(header, row, strict=False)) for row in rows[1:] if row[0] is not None]


def _cases() -> list[WorkbookCase]:
    employees = {row["מזהה"]: row for row in _sheet_rows(EMPLOYEES_SHEET)}
    calculations = {row["מזהה"]: row for row in _sheet_rows(CALCULATIONS_SHEET)}
    assert employees.keys() == calculations.keys()
    assert len(employees) == 6
    return [WorkbookCase(employees[key], calculations[key]) for key in sorted(employees)]


CASES = _cases()


def _shekels(text: str) -> Decimal:
    match = re.search(r"\d[\d,]*", text)
    assert match is not None, text
    return Decimal(match.group().replace(",", ""))


def _car_id(label: str, app_data: AppData) -> str:
    model_name = label.split(" (")[0]
    matches = [car.id for car in app_data.catalogue if car.model_name == model_name]
    assert len(matches) == 1, label
    return matches[0]


def _state(case: WorkbookCase, app_data: AppData) -> ConversationState:
    employee, calculation = case.employee, case.calculation
    profile = ProfileState(
        group=employee["קבוצה"],
        occupation=employee["עיסוק"],
        base_salary=Decimal(employee["שכר בסיס"]),
        commissions=Decimal(employee["עמלות"]),
        bonus=Decimal(employee["בונוס"]),
        pension_rate_percent=Decimal(str(employee["פנסיה עובד %"])),
        study_fund_rate_percent=Decimal(str(employee["קרן השתלמות עובד %"])),
        credit_points=Decimal(str(employee["נקודות זיכוי"])),
        children_up_to_max_age=int(employee["ילדים עד 23"]),
    )
    today_label: str = calculation["היום"]
    current: CurrentCatalogueCar | CurrentWaiver
    if today_label.startswith(WAIVER_PREFIX):
        current = CurrentWaiver(maintenance=_shekels(today_label))
    else:
        car_id = _car_id(today_label, app_data)
        car = next(c for c in app_data.catalogue if c.id == car_id)
        current = CurrentCatalogueCar(
            car_id=car_id,
            confirmed_reg_year=car.reg_year,
            participation=Decimal(employee["השתתפות היום"]),
        )
    alternative_label: str = calculation["החלופה"]
    choice = (
        "waiver"
        if alternative_label.startswith(WAIVER_PREFIX)
        else _car_id(alternative_label, app_data)
    )
    return ConversationState(
        profile=profile, current=current, alternatives=[AlternativeChoice(choice=choice)]
    )


def _without_commas(text: str) -> str:
    return text.replace(",", "")


def test_workbook_employee_columns_are_the_ones_read_here() -> None:
    employee_keys = set(CASES[0].employee)
    assert {
        "מזהה", "עיסוק", "קבוצה", "שכר בסיס", "עמלות", "בונוס", "פנסיה עובד %",
        "קרן השתלמות עובד %", "נקודות זיכוי", "ילדים עד 23", "השתתפות היום",
    } <= employee_keys  # fmt: skip


@pytest.mark.parametrize("case", CASES, ids=lambda c: str(c.employee["מזהה"]))
def test_reference_row_reproduced_through_compute(case: WorkbookCase, app_data: AppData) -> None:
    expected = case.calculation
    result = compute(_state(case, app_data), app_data)

    assert result.missing == []
    assert result.comparison is not None and result.today_facts is not None
    (alternative,) = result.alternatives
    assert alternative.breakdown is not None and alternative.facts is not None
    today = result.comparison.today_breakdown
    alt = alternative.breakdown

    assert _without_commas(result.today_facts.label) == _without_commas(expected["היום"])
    assert _without_commas(alternative.facts.label) == _without_commas(expected["החלופה"])
    assert (alternative.status, alternative.eligible) == ("ok", expected["זכאות"] == "כן")
    assert alternative.reason == expected["סיבה"]
    assert result.today_net_display == expected["נטו היום"]
    assert alternative.net_display == expected["נטו בחלופה"]
    assert alternative.diff_display == expected["הפרש"]
    assert to_display(today.income_tax) == expected["מס היום"]
    assert to_display(alt.income_tax) == expected["מס בחלופה"]
    assert to_display(today.national_insurance + today.health) == (
        expected["ביטוח לאומי+בריאות היום"]
    )
    assert to_display(alt.national_insurance + alt.health) == (
        expected["ביטוח לאומי+בריאות בחלופה"]
    )
    assert to_display(alt.electric_gross) == expected["החזר חשמל ברוטו"]
    assert to_display(alt.family_share) == expected["חלק העובד במסלול המשפחתי"]
    assert alternative.explanation == expected["למה"]


@pytest.mark.parametrize("case", CASES, ids=lambda c: str(c.employee["מזהה"]))
def test_waiver_amounts_in_the_reference_match_the_occupation_table(
    case: WorkbookCase, app_data: AppData
) -> None:
    """A waiver's maintenance comes from the occupation table (BR-08); the
    reference sheet's own waiver amounts must agree with it."""
    occupation = next(o for o in app_data.occupations if o.name == case.employee["עיסוק"])
    for column in ("היום", "החלופה"):
        label: str = case.calculation[column]
        if label.startswith(WAIVER_PREFIX):
            assert occupation.maintenance_amount == _shekels(label)
