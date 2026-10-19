"""DATA-11, DATA-12: current-car identification on the real CSV (PLAN.md §4.1, Phase 2 tests)."""

from __future__ import annotations

from app.data.catalogue import CatalogueCar
from app.data.vehicle_resolution import (
    AmbiguousVehicle,
    EquivalentCandidates,
    ResolvedVehicle,
    VehicleNotFoundResult,
    narrow_candidates,
    resolve_candidates,
    resolve_from_catalogue,
    search_vehicles,
)
from app.data.vou_csv import VouCsvIndex

TAX_YEAR = "2026"
VEHICLE_TYPE_CODE = "1"


def test_catalogue_pick_resolves_when_reg_year_matches(
    catalogue: list[CatalogueCar], vou_index: VouCsvIndex
) -> None:
    result = resolve_from_catalogue(
        "CAR-13",
        "2025",
        catalogue=catalogue,
        vou_index=vou_index,
        vehicle_type_code=VEHICLE_TYPE_CODE,
        tax_year=TAX_YEAR,
    )
    assert isinstance(result, ResolvedVehicle)
    assert result.key == (TAX_YEAR, "2025", VEHICLE_TYPE_CODE, "00588", "00446")
    assert result.row.value_of_use == 4570


def test_catalogue_pick_declines_when_reg_year_does_not_match(
    catalogue: list[CatalogueCar], vou_index: VouCsvIndex
) -> None:
    """CAR-09 is a 2025 catalogue car; a 2024 registration is not a catalogue match."""
    result = resolve_from_catalogue(
        "CAR-09",
        "2024",
        catalogue=catalogue,
        vou_index=vou_index,
        vehicle_type_code=VEHICLE_TYPE_CODE,
        tax_year=TAX_YEAR,
    )
    assert result is None


def test_mazda3_2025_search_is_ambiguous_then_narrows_by_price(vou_index: VouCsvIndex) -> None:
    candidates = search_vehicles(vou_index, commercial_name="MAZDA 3", reg_year="2025")
    assert len(candidates) == 6

    resolution = resolve_candidates(candidates)
    assert isinstance(resolution, AmbiguousVehicle)
    assert "listPrice" in resolution.distinguishing_attributes

    narrowed = narrow_candidates(candidates, list_price=179900)
    resolution = resolve_candidates(narrowed)
    assert isinstance(resolution, ResolvedVehicle)
    assert resolution.row.model_code == "00446"


def test_mazda3_2025_narrows_by_payslip_value_of_use(vou_index: VouCsvIndex) -> None:
    """Q5(ii): the payslip's value of use only ever filters real CSV rows."""
    candidates = search_vehicles(vou_index, commercial_name="MAZDA 3", reg_year="2025")
    narrowed = narrow_candidates(candidates, value_of_use=4570)

    resolution = resolve_candidates(narrowed)
    assert isinstance(resolution, ResolvedVehicle)
    assert resolution.row.model_code == "00446"


def test_corolla_cross_2025_price_narrowing_is_equivalent_candidates(
    vou_index: VouCsvIndex,
) -> None:
    """Three rows remain, all with the same value of use and drive code (Q5(i))."""
    candidates = search_vehicles(vou_index, commercial_name="COROLLA CROSS", reg_year="2025")
    narrowed = narrow_candidates(candidates, list_price=182990)

    resolution = resolve_candidates(narrowed)
    assert isinstance(resolution, EquivalentCandidates)
    assert resolution.value_of_use == 4070
    assert resolution.drive_code == "1"
    assert {c.model_code for c in resolution.candidates} == {"00296", "00575", "00646"}


def test_byd_dolphin_2024_price_narrowing_is_equivalent_candidates(vou_index: VouCsvIndex) -> None:
    candidates = search_vehicles(vou_index, commercial_name="BYD DOLPHIN", reg_year="2024")
    narrowed = narrow_candidates(candidates, list_price=149990)

    resolution = resolve_candidates(narrowed)
    assert isinstance(resolution, EquivalentCandidates)
    assert resolution.value_of_use == 2560
    assert resolution.drive_code == "3"
    assert {c.model_code for c in resolution.candidates} == {"00009", "00012", "00017"}


def test_unknown_name_is_not_found(vou_index: VouCsvIndex) -> None:
    candidates = search_vehicles(vou_index, commercial_name="NOTREALCAR12345")
    resolution = resolve_candidates(candidates)
    assert isinstance(resolution, VehicleNotFoundResult)
