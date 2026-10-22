"""GET /api/catalogue (UIE-07): the full catalogue, or only the cars a given
group is allowed to choose from (BR-02/04)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_app_data
from app.api.schemas import CatalogueCarResponse
from app.app_data import AppData
from app.data.catalogue import CatalogueCar, filter_catalogue_by_group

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
    group: str | None = Query(default=None, max_length=16),
    familyEligible: bool = Query(default=False),
    app_data: AppData = Depends(get_app_data),
) -> list[CatalogueCarResponse]:
    cars = filter_catalogue_by_group(
        app_data.catalogue,
        app_data.rules.groupOrder,
        max_group=group,
        include_family=familyEligible,
        budgets=app_data.rules.budgets,
    )
    return [_to_response(c) for c in cars]
