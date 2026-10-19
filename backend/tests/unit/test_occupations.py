"""DATA-08: the 14-occupation table loads from the challenge Excel workbook."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.data.occupations import Occupation, OccupationsLoadError, load_occupations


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
