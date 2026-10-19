"""DATA-06: the 20-car catalogue loads from the challenge Excel workbook."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.data.catalogue import CatalogueCar, CatalogueLoadError, load_catalogue


def test_loads_20_cars_in_expected_groups(catalogue: list[CatalogueCar]) -> None:
    assert len(catalogue) == 20
    by_group: dict[str, int] = {}
    for car in catalogue:
        by_group[car.group] = by_group.get(car.group, 0) + 1
    assert by_group == {"א": 4, "ב": 4, "ג": 5, "ד": 5, "משפחתי": 2}


def test_every_field_is_typed(catalogue: list[CatalogueCar]) -> None:
    car13 = next(c for c in catalogue if c.id == "CAR-13")
    assert car13.group == "ג"
    assert car13.manufacturer_name == "מזדה יפן"
    assert car13.manufacturer_code == "00588"
    assert car13.model_name == "MAZDA 3"
    assert car13.model_code == "00446"
    assert car13.model_description == "BP"
    assert car13.reg_year == "2025"
    assert car13.drive == "בנזין"
    assert car13.list_price == 179900
    assert car13.value_of_use == 4570
    assert car13.company_cost == 4200
    assert car13.employee_participation_default == 350
    assert isinstance(car13.manufacturer_code, str)
    assert isinstance(car13.model_code, str)


def test_family_cars_flagged(catalogue: list[CatalogueCar]) -> None:
    family = [c for c in catalogue if c.is_family_car]
    assert {c.id for c in family} == {"CAR-19", "CAR-20"}


def test_missing_file_fails_fast(tmp_path: Path) -> None:
    with pytest.raises(CatalogueLoadError):
        load_catalogue(tmp_path / "does-not-exist.xlsx")
