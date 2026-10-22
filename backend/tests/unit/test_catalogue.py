"""DATA-06: the 20-car catalogue loads from the challenge Excel workbook."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from app.config.rules_schema import RulesConfig
from app.data.catalogue import (
    CatalogueCar,
    CatalogueLoadError,
    cars_named_in,
    filter_catalogue_by_group,
    load_catalogue,
)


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


def test_listing_leaves_out_a_regular_car_above_its_budget_a14(
    catalogue: list[CatalogueCar], rules_config: RulesConfig
) -> None:
    """X21: flagged at startup, and not offered as an alternative - but still
    listed for picking today's car, which is whatever the employee has."""
    over = [
        replace(car, company_cost=rules_config.budgets["ג"] + 1) if car.id == "CAR-11" else car
        for car in catalogue
    ]
    offered = filter_catalogue_by_group(
        over, rules_config.groupOrder, max_group="ד", include_family=False,
        budgets=rules_config.budgets,
    )  # fmt: skip
    assert "CAR-11" not in {c.id for c in offered}
    assert len(offered) == 17
    everything = filter_catalogue_by_group(
        over, rules_config.groupOrder, max_group=None, include_family=False,
        budgets=rules_config.budgets,
    )  # fmt: skip
    assert "CAR-11" in {c.id for c in everything}


@pytest.mark.parametrize(
    ("text", "models"),
    [
        ("היום יש לי COROLLA CROSS, שנת 2025", ["COROLLA CROSS"]),
        ("מעניין אותי atto3 ו-Ev3", ["ATTO 3", "EV3"]),
        ("אני שוקל לעבור לרכב חשמלי", []),
        ("KONA EV או MODEL 3 של טסלה", ["KONA EV", "MODEL 3"]),
        ("COROLLA וגם COROLLA CROSS", ["COROLLA CROSS", "COROLLA"]),
        ("RAV40 SEALED", []),
    ],
)
def test_cars_named_in_reads_model_names_only(
    catalogue: list[CatalogueCar], text: str, models: list[str]
) -> None:
    assert [car.model_name for car in cars_named_in(text, catalogue)] == models
