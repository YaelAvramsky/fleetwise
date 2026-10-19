"""GET /api/catalogue (UIE-07): the full catalogue, or only the cars a given
group is allowed to choose from (BR-02/04)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_app_data
from app.api.schemas import CatalogueCarResponse
from app.app_data import AppData
from app.data.catalogue import CatalogueCar

router = APIRouter(prefix="/api/catalogue", tags=["catalogue"])


def _to_response(car: CatalogueCar) -> CatalogueCarResponse:
    return CatalogueCarResponse(
        id=car.id,
        group=car.group,
        manufacturerName=car.manufacturer_name,
        modelName=car.model_name,
        modelDescription=car.model_description,
        regYear=car.reg_year,
        drive=car.drive,
        listPrice=car.list_price,
        valueOfUse=car.value_of_use,
        companyCost=car.company_cost,
        employeeParticipationDefault=car.employee_participation_default,
        isFamilyCar=car.is_family_car,
    )


@router.get("", response_model=list[CatalogueCarResponse])
def list_catalogue(
    group: str | None = Query(default=None),
    familyEligible: bool = Query(default=False),
    app_data: AppData = Depends(get_app_data),
) -> list[CatalogueCarResponse]:
    cars = app_data.catalogue
    if group is not None:
        order = app_data.rules.groupOrder
        allowed_index = order.index(group) if group in order else -1
        cars = [
            c
            for c in cars
            if (not c.is_family_car and c.group in order and order.index(c.group) <= allowed_index)
            or (c.is_family_car and familyEligible)
        ]
    return [_to_response(c) for c in cars]
