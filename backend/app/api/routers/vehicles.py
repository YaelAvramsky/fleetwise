"""Value-of-use lookup and current-car search/narrowing (DATA-01..12, §4.1)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_app_data
from app.api.errors import not_found
from app.api.schemas import VehicleRowResponse, VehicleSearchResponse
from app.api.state_schemas import MAX_SEARCH_CANDIDATES
from app.app_data import AppData
from app.data.vehicle_resolution import (
    AmbiguousVehicle,
    EquivalentCandidates,
    ResolvedVehicle,
    VehicleNotFoundResult,
    narrow_candidates,
    resolve_candidates,
    search_vehicles,
)
from app.data.vou_csv import VehicleNotFound, VouRow

router = APIRouter(prefix="/api/vehicles", tags=["vehicles"])

# SEC-05 input sanity bounds (not business rules).
_MAX_CODE = 16
_MAX_TEXT = 100
_MAX_LIST_PRICE = 10_000_000
_MAX_VALUE_OF_USE = 100_000


def _row_response(row: VouRow) -> VehicleRowResponse:
    return VehicleRowResponse(
        regYear=row.reg_year,
        vehicleTypeCode=row.vehicle_type_code,
        manufacturerCode=row.manufacturer_code,
        manufacturerName=row.manufacturer_name,
        modelCode=row.model_code,
        modelDescription=row.model_description,
        commercialName=row.commercial_name,
        driveCode=row.drive_code,
        listPrice=row.list_price,
        valueOfUse=row.value_of_use,
    )


@router.get("/value-of-use", response_model=VehicleRowResponse)
def get_value_of_use(
    regYear: str = Query(..., max_length=_MAX_CODE),
    typeCode: str = Query(..., max_length=_MAX_CODE),
    manufacturerCode: str = Query(..., max_length=_MAX_CODE),
    modelCode: str = Query(..., max_length=_MAX_CODE),
    app_data: AppData = Depends(get_app_data),
) -> VehicleRowResponse:
    try:
        row = app_data.vou_index.get(
            str(app_data.rules.valueOfUse.taxYear), regYear, typeCode, manufacturerCode, modelCode
        )
    except VehicleNotFound as exc:
        raise not_found(
            "VEHICLE_NOT_FOUND", "לא נמצא רכב במאגר רשות המסים עבור המפתח שסופק", key=list(exc.key)
        ) from exc
    return _row_response(row)


@router.get("/search", response_model=VehicleSearchResponse)
def search(
    q: str | None = Query(default=None, max_length=_MAX_TEXT),
    regYear: str | None = Query(default=None, max_length=_MAX_CODE),
    typeCode: str | None = Query(default=None, max_length=_MAX_CODE),
    modelDescription: str | None = Query(default=None, max_length=_MAX_TEXT),
    listPrice: int | None = Query(default=None, ge=0, le=_MAX_LIST_PRICE),
    valueOfUse: int | None = Query(default=None, ge=0, le=_MAX_VALUE_OF_USE),
    app_data: AppData = Depends(get_app_data),
) -> VehicleSearchResponse:
    index = app_data.vou_index
    if q:
        by_name = index.search(commercial_name=q, reg_year=regYear, type_code=typeCode)
        by_manufacturer = index.search(manufacturer_text=q, reg_year=regYear, type_code=typeCode)
        seen = {row.key for row in by_name}
        candidates = by_name + [row for row in by_manufacturer if row.key not in seen]
    else:
        candidates = search_vehicles(index, reg_year=regYear, type_code=typeCode)

    candidates = narrow_candidates(
        candidates,
        model_description=modelDescription,
        list_price=listPrice,
        value_of_use=valueOfUse,
    )
    resolution = resolve_candidates(candidates)
    # SEC-05: a broad search (or none at all) matches tens of thousands of
    # rows; the verdict above already covers all of them, the list does not.
    listed = [_row_response(r) for r in candidates[:MAX_SEARCH_CANDIDATES]]

    if isinstance(resolution, ResolvedVehicle):
        return VehicleSearchResponse(
            status="resolved",
            candidates=[_row_response(resolution.row)],
            candidateCount=1,
            distinguishingAttributes=[],
        )
    if isinstance(resolution, EquivalentCandidates):
        return VehicleSearchResponse(
            status="equivalent_candidates",
            candidates=listed,
            candidateCount=len(candidates),
            distinguishingAttributes=[],
        )
    if isinstance(resolution, AmbiguousVehicle):
        return VehicleSearchResponse(
            status="ambiguous",
            candidates=listed,
            candidateCount=len(candidates),
            distinguishingAttributes=resolution.distinguishing_attributes,
        )
    assert isinstance(resolution, VehicleNotFoundResult)
    return VehicleSearchResponse(
        status="not_found", candidates=[], candidateCount=0, distinguishingAttributes=[]
    )
