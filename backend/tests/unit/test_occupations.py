"""DATA-08: the 14-occupation table loads from the challenge Excel workbook."""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pytest

from app.data.occupations import (
    EXPECTED_HEADER,
    OCCUPATIONS_SHEET_NAME,
    Occupation,
    OccupationsLoadError,
    load_occupations,
    match_occupation_name,
    occupation_name_forms,
)


def test_loads_14_occupations(occupations: list[Occupation]) -> None:
    assert len(occupations) == 14


def test_field_roles_have_no_waiver(occupations: list[Occupation]) -> None:
    field_roles = [o for o in occupations if o.car_mandatory]
    assert len(field_roles) == 4
    for role in field_roles:
        assert role.waiver_allowed is False
        assert role.maintenance_amount is None  # "not applicable", not ₪0


def test_maintenance_amounts(occupations: list[Occupation]) -> None:
    amounts = sorted(
        {o.maintenance_amount for o in occupations if o.maintenance_amount is not None}
    )
    assert amounts == [1200, 1500, 2000, 2600, 3000]


def test_software_developer_is_group_b_waiver_allowed(occupations: list[Occupation]) -> None:
    developer = next(o for o in occupations if o.name == "מפתח/ת תוכנה")
    assert developer.group == "ב"
    assert developer.waiver_allowed is True
    assert developer.maintenance_amount == 1500


def test_missing_file_fails_fast(tmp_path: Path) -> None:
    with pytest.raises(OccupationsLoadError):
        load_occupations(tmp_path / "does-not-exist.xlsx")


@pytest.mark.parametrize(
    ("typed", "table_name"),
    [
        ("מנהלת מוצר", "מנהל/ת מוצר"),  # found in a live Gemini conversation
        ("מנהל מוצר", "מנהל/ת מוצר"),
        ("מנהל/ת מוצר", "מנהל/ת מוצר"),
        ("  מנהלת   מוצר ", "מנהל/ת מוצר"),
        ("אנליסטית נתונים", "אנליסט/ית נתונים"),
        ("נציגת מכירות שטח", "נציג/ת מכירות שטח"),
        ("טכנאי שירות", "טכנאי/ת שירות"),
    ],
)
def test_a_gender_form_matches_its_table_name(
    occupations: list[Occupation], typed: str, table_name: str
) -> None:
    assert match_occupation_name(typed, occupations) == table_name


@pytest.mark.parametrize("typed", ["מנהלת", "מנהלת מוצרים", "מנהלת שיווק", "", "מוצר"])
def test_anything_but_an_exact_form_stays_unknown(
    occupations: list[Occupation], typed: str
) -> None:
    assert match_occupation_name(typed, occupations) is None


def test_every_form_belongs_to_exactly_one_occupation(occupations: list[Occupation]) -> None:
    for occupation in occupations:
        for form in occupation_name_forms(occupation.name):
            assert match_occupation_name(form, occupations) == occupation.name


@pytest.mark.parametrize("amount", [None, 0])
def test_waiver_without_a_maintenance_amount_fails_fast(
    tmp_path: Path, amount: int | None
) -> None:
    """DATA-08: a waiver-allowed row must state its amount - never a silent ₪0."""
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = OCCUPATIONS_SHEET_NAME
    sheet.append(list(EXPECTED_HEADER))
    sheet.append(["מפתח/ת תוכנה", "ב", "לא", "כן", amount])
    path = tmp_path / "occupations.xlsx"
    workbook.save(path)
    with pytest.raises(OccupationsLoadError, match="maintenance"):
        load_occupations(path)
