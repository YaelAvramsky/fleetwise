"""GET /api/occupations: the 14-row table (AGENT-11 offers it as a picker)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_app_data
from app.api.schemas import OccupationResponse
from app.app_data import AppData

router = APIRouter(prefix="/api/occupations", tags=["occupations"])


@router.get("", response_model=list[OccupationResponse])
def list_occupations(app_data: AppData = Depends(get_app_data)) -> list[OccupationResponse]:
    return [
        OccupationResponse(
            name=o.name,
            group=o.group,
            carMandatory=o.car_mandatory,
            waiverAllowed=o.waiver_allowed,
            maintenanceAmount=o.maintenance_amount,
        )
        for o in app_data.occupations
    ]
