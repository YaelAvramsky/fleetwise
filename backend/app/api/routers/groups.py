"""GET /api/groups: the eligibility groups in ``rules.groupOrder`` with their
budgets, so a screen offers exactly the groups the engine (and the
``profile_consistency`` answer validation) accepts."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_app_data
from app.api.schemas import GroupResponse
from app.app_data import AppData

router = APIRouter(prefix="/api/groups", tags=["groups"])


@router.get("", response_model=list[GroupResponse])
def list_groups(app_data: AppData = Depends(get_app_data)) -> list[GroupResponse]:
    rules = app_data.rules
    return [GroupResponse(name=g, budget=rules.budgets[g]) for g in rules.groupOrder]
