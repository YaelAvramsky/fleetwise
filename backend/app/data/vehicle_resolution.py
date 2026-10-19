"""Current-car identification steps (DATA-11, DATA-12, PLAN.md §4.1).

Four deterministic steps run in order and stop at the first that resolves the
car. A name is only ever used to find candidates, never to choose one:

1. ``resolve_from_catalogue`` - the employee picks a CAR-ID, accepted only if
   the registration year matches.
2. ``search_vehicles`` - a text/year search over the CSV.
3. ``narrow_candidates`` - an exact-match filter over the rows step 2 found,
   using attributes the employee can know (trim/model description, list
   price, payslip value of use).
4. ``resolve_candidates`` - decides identity vs. calculation resolution from
   whatever candidates remain.

If none of this resolves the car, the caller (a later phase) asks the
employee for the next distinguishing attribute or escalates to the
representative. This module never guesses (DATA-12): a non-match is
``VehicleNotFoundResult``, never a default value.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.data.catalogue import CatalogueCar
from app.data.vou_csv import VouCsvIndex, VouKey, VouRow


@dataclass(frozen=True, slots=True)
class ResolvedVehicle:
    """Exactly one CSV row remains: identity and calculation inputs are both known."""

    key: VouKey
    row: VouRow


@dataclass(frozen=True, slots=True)
class EquivalentCandidates:
    """Several CSV rows remain, but they all agree on every field the engine uses
    (value of use and drive code) - Q5(i). Shown as several matching vehicles with
    one identical calculation, never collapsed into a single confirmed identity."""

    candidates: list[VouRow]
    value_of_use: int
    drive_code: str


@dataclass(frozen=True, slots=True)
class AmbiguousVehicle:
    """Several CSV rows remain and they disagree on a calculation-relevant field."""

    candidates: list[VouRow]
    distinguishing_attributes: list[str]


@dataclass(frozen=True, slots=True)
class VehicleNotFoundResult:
    """No CSV row matches the search."""


VehicleResolution = (
    ResolvedVehicle | EquivalentCandidates | AmbiguousVehicle | VehicleNotFoundResult
)

_DISTINGUISHING_FIELDS: tuple[tuple[str, str], ...] = (
    ("model_description", "modelDescription"),
    ("list_price", "listPrice"),
    ("value_of_use", "valueOfUse"),
    ("drive_code", "driveCode"),
)


def resolve_from_catalogue(
    car_id: str,
    confirmed_reg_year: str,
    *,
    catalogue: list[CatalogueCar],
    vou_index: VouCsvIndex,
    vehicle_type_code: str,
    tax_year: str,
) -> ResolvedVehicle | None:
    """§4.1 step 1. Returns None (not a VehicleResolution) when the pick doesn't
    apply, so the caller falls through to search_vehicles()."""
    car = next((c for c in catalogue if c.id == car_id), None)
    if car is None or car.reg_year != confirmed_reg_year:
        return None
    row = vou_index.get(
        tax_year, confirmed_reg_year, vehicle_type_code, car.manufacturer_code, car.model_code
    )
    return ResolvedVehicle(key=row.key, row=row)


def search_vehicles(
    vou_index: VouCsvIndex,
    *,
    manufacturer_text: str | None = None,
    commercial_name: str | None = None,
    reg_year: str | None = None,
    type_code: str | None = None,
) -> list[VouRow]:
    """§4.1 step 2."""
    return vou_index.search(
        manufacturer_text=manufacturer_text,
        commercial_name=commercial_name,
        reg_year=reg_year,
        type_code=type_code,
    )


def narrow_candidates(
    candidates: list[VouRow],
    *,
    model_description: str | None = None,
    list_price: int | None = None,
    value_of_use: int | None = None,
) -> list[VouRow]:
    """§4.1 step 3: an exact-match filter over rows already found. The payslip's
    value of use is only ever used here to narrow real CSV rows - never as a
    substitute for the CSV value (Q5(ii))."""
    result = candidates
    if model_description is not None:
        result = [r for r in result if r.model_description == model_description]
    if list_price is not None:
        result = [r for r in result if r.list_price == list_price]
    if value_of_use is not None:
        result = [r for r in result if r.value_of_use == value_of_use]
    return result


def resolve_candidates(candidates: list[VouRow]) -> VehicleResolution:
    """§4.1 step 4."""
    if not candidates:
        return VehicleNotFoundResult()

    if len(candidates) == 1:
        row = candidates[0]
        return ResolvedVehicle(key=row.key, row=row)

    value_of_use_values = {row.value_of_use for row in candidates}
    drive_codes = {row.drive_code for row in candidates}
    if len(value_of_use_values) == 1 and len(drive_codes) == 1:
        return EquivalentCandidates(
            candidates=candidates,
            value_of_use=value_of_use_values.pop(),
            drive_code=drive_codes.pop(),
        )

    distinguishing = [
        label
        for attr, label in _DISTINGUISHING_FIELDS
        if len({getattr(row, attr) for row in candidates}) > 1
    ]
    return AmbiguousVehicle(candidates=candidates, distinguishing_attributes=distinguishing)
