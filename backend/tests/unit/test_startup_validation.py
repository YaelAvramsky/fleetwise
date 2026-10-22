"""DATA-07, A14: startup cross-validation of the loaded data."""

from __future__ import annotations

import pytest

from app.config.rules_schema import RulesConfig
from app.data.catalogue import FAMILY_GROUP, CatalogueCar
from app.data.occupations import Occupation
from app.data.startup_validation import (
    StartupValidationError,
    find_cars_over_budget,
    run_startup_validation,
    validate_catalogue_against_csv,
    validate_family_cars_present,
    validate_occupation_groups,
)
from app.data.vou_csv import VouCsvIndex, VouRow

TAX_YEAR = "2026"
VEHICLE_TYPE_CODE = "1"


def _make_car(**overrides: object) -> CatalogueCar:
    defaults: dict[str, object] = dict(
        id="CAR-X",
        group="א",
        manufacturer_name="מ",
        manufacturer_code="00001",
        model_name="M",
        model_code="00001",
        model_description="D",
        reg_year="2025",
        drive="בנזין",
        list_price=100000,
        value_of_use=2000,
        company_cost=2000,
        employee_participation_default=100,
    )
    defaults.update(overrides)
    return CatalogueCar(**defaults)  # type: ignore[arg-type]


def _make_row(**overrides: object) -> VouRow:
    defaults: dict[str, object] = dict(
        tax_year=TAX_YEAR,
        reg_year="2025",
        vehicle_type_code=VEHICLE_TYPE_CODE,
        manufacturer_code="00001",
        manufacturer_name="מ",
        model_code="00001",
        model_description="D",
        fuel_type="1",
        commercial_name="M",
        automatic="0",
        drive_code="0",
        green_score="0",
        pollution_grade="0",
        engine_volume="0",
        weight="0",
        effective_date="01/01/2025",
        list_price=100000,
        adjusted_price=100000,
        value_of_use=2000,
    )
    defaults.update(overrides)
    return VouRow(**defaults)  # type: ignore[arg-type]


def test_real_catalogue_matches_csv(catalogue: list[CatalogueCar], vou_index: VouCsvIndex) -> None:
    validate_catalogue_against_csv(
        catalogue, vou_index, tax_year=TAX_YEAR, vehicle_type_code=VEHICLE_TYPE_CODE
    )  # must not raise


def test_mismatched_value_of_use_stops_startup_naming_the_car() -> None:
    car = _make_car(id="CAR-MISMATCH", value_of_use=2000)
    row = _make_row(value_of_use=9999)
    index = VouCsvIndex([row])

    with pytest.raises(StartupValidationError, match="CAR-MISMATCH"):
        validate_catalogue_against_csv(
            [car], index, tax_year=TAX_YEAR, vehicle_type_code=VEHICLE_TYPE_CODE
        )


def test_catalogue_car_missing_from_csv_stops_startup_naming_the_car() -> None:
    car = _make_car(id="CAR-GHOST", manufacturer_code="99999", model_code="99999")
    index = VouCsvIndex([_make_row()])

    with pytest.raises(StartupValidationError, match="CAR-GHOST"):
        validate_catalogue_against_csv(
            [car], index, tax_year=TAX_YEAR, vehicle_type_code=VEHICLE_TYPE_CODE
        )


def test_car_over_budget_is_a_warning_not_a_hard_failure(rules_config: RulesConfig) -> None:
    over_budget_car = _make_car(id="CAR-OVER", group="א", company_cost=99999)
    warnings = find_cars_over_budget([over_budget_car], rules_config)
    assert len(warnings) == 1
    assert warnings[0].code == "CAR_OVER_BUDGET"
    assert "CAR-OVER" in warnings[0].message


def test_real_data_has_no_cars_over_budget(
    catalogue: list[CatalogueCar], rules_config: RulesConfig
) -> None:
    assert find_cars_over_budget(catalogue, rules_config) == []


def test_real_data_passes_full_startup_validation(
    catalogue: list[CatalogueCar],
    vou_index: VouCsvIndex,
    rules_config: RulesConfig,
    occupations: list[Occupation],
) -> None:
    warnings = run_startup_validation(catalogue, vou_index, rules_config, occupations)
    assert warnings == []


def test_family_track_cars_must_match_the_catalogue_family_group(
    catalogue: list[CatalogueCar], rules_config: RulesConfig
) -> None:
    validate_family_cars_present(catalogue, rules_config)
    only_carnival = rules_config.model_copy(
        update={"familyTrack": rules_config.familyTrack.model_copy(update={"cars": ["CAR-19"]})}
    )
    with pytest.raises(StartupValidationError, match="family-group"):
        validate_family_cars_present(catalogue, only_carnival)
    regular_car_as_family = rules_config.model_copy(
        update={
            "familyTrack": rules_config.familyTrack.model_copy(
                update={"cars": ["CAR-19", "CAR-20", "CAR-01"]}
            )
        }
    )
    with pytest.raises(StartupValidationError, match="family-group"):
        validate_family_cars_present(catalogue, regular_car_as_family)
    assert {c.id for c in catalogue if c.group == FAMILY_GROUP} == {"CAR-19", "CAR-20"}


def test_occupation_group_outside_group_order_fails_fast(
    occupations: list[Occupation], rules_config: RulesConfig
) -> None:
    validate_occupation_groups(occupations, rules_config)
    stray = Occupation(
        name="x", group="ה", car_mandatory=False, waiver_allowed=True, maintenance_amount=1000
    )
    with pytest.raises(StartupValidationError, match="ה"):
        validate_occupation_groups([*occupations, stray], rules_config)
