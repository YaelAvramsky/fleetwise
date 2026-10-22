"""Startup cross-validation of the loaded data (DATA-07, A14).

Runs once at app startup (see app/main.py lifespan). Hard failures (the
catalogue disagreeing with the CSV, or referencing a group/car that does not
exist) raise and stop startup, naming the offending car. A soft condition
(A14: a regular car whose cost exceeds its group budget - not covered by the
supplied data, but not guessed either) is returned as a warning so
GET /api/health can report it instead.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.config.rules_schema import RulesConfig
from app.data.catalogue import CatalogueCar
from app.data.occupations import Occupation
from app.data.vou_csv import VehicleNotFound, VouCsvIndex


class StartupValidationError(Exception):
    """Raised on a hard startup-validation failure."""


@dataclass(frozen=True, slots=True)
class DataWarning:
    code: str
    message: str


def validate_catalogue_against_csv(
    catalogue: list[CatalogueCar],
    vou_index: VouCsvIndex,
    *,
    tax_year: str,
    vehicle_type_code: str,
) -> None:
    """DATA-07: the CSV is authoritative for value of use."""
    mismatches: list[str] = []
    for car in catalogue:
        try:
            row = vou_index.get(
                tax_year, car.reg_year, vehicle_type_code, car.manufacturer_code, car.model_code
            )
        except VehicleNotFound as exc:
            mismatches.append(f"{car.id}: not found in the CSV (key {exc.key!r})")
            continue
        if row.value_of_use != car.value_of_use:
            mismatches.append(
                f"{car.id}: catalogue value of use {car.value_of_use} != "
                f"CSV value of use {row.value_of_use}"
            )
    if mismatches:
        raise StartupValidationError(
            "Catalogue/CSV value-of-use mismatch:\n" + "\n".join(mismatches)
        )


def validate_group_budgets(catalogue: list[CatalogueCar], rules: RulesConfig) -> None:
    """Every non-family catalogue group must have a configured budget."""
    groups = {car.group for car in catalogue if not car.is_family_car}
    missing = sorted(groups - set(rules.budgets))
    if missing:
        raise StartupValidationError(f"Catalogue group(s) with no budget in rules.json: {missing}")


def validate_family_cars_present(catalogue: list[CatalogueCar], rules: RulesConfig) -> None:
    """The family track is identified two ways - ``familyTrack.cars`` in the
    rules and the catalogue's family group - so they must name the same cars,
    or a car would get the family-gap share in one place and not another."""
    catalogue_ids = {car.id for car in catalogue}
    missing = [car_id for car_id in rules.familyTrack.cars if car_id not in catalogue_ids]
    if missing:
        raise StartupValidationError(f"familyTrack.cars not found in the catalogue: {missing}")
    family_group_ids = {car.id for car in catalogue if car.is_family_car}
    if family_group_ids != set(rules.familyTrack.cars):
        raise StartupValidationError(
            f"familyTrack.cars {sorted(rules.familyTrack.cars)} != the catalogue's family-group "
            f"cars {sorted(family_group_ids)}"
        )


def validate_occupation_groups(occupations: list[Occupation], rules: RulesConfig) -> None:
    """BR-13 compares a stated group with the occupation's group, so every
    occupation group must be one the rules give a budget to."""
    unknown = sorted({o.group for o in occupations} - set(rules.groupOrder))
    if unknown:
        raise StartupValidationError(f"Occupation group(s) not in groupOrder: {unknown}")


def find_cars_over_budget(catalogue: list[CatalogueCar], rules: RulesConfig) -> list[DataWarning]:
    """A14: flagged, not guessed. Such a car is also refused as an alternative
    (``eligibility.check_car_choice``) and left out of catalogue listings."""
    warnings: list[DataWarning] = []
    for car in catalogue:
        if car.is_family_car:
            continue
        budget = rules.budgets.get(car.group)
        if budget is not None and car.company_cost > budget:
            warnings.append(
                DataWarning(
                    code="CAR_OVER_BUDGET",
                    message=(
                        f"{car.id} ({car.group}): company cost {car.company_cost} "
                        f"exceeds budget {budget}"
                    ),
                )
            )
    return warnings


def run_startup_validation(
    catalogue: list[CatalogueCar],
    vou_index: VouCsvIndex,
    rules: RulesConfig,
    occupations: list[Occupation],
) -> list[DataWarning]:
    validate_catalogue_against_csv(
        catalogue,
        vou_index,
        tax_year=str(rules.valueOfUse.taxYear),
        vehicle_type_code=rules.catalogue.vehicleTypeCode,
    )
    validate_group_budgets(catalogue, rules)
    validate_family_cars_present(catalogue, rules)
    validate_occupation_groups(occupations, rules)
    return find_cars_over_budget(catalogue, rules)
