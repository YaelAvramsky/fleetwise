"""The shape of ``conversations.state`` (PER-01): everything the agent (Phase
5) and these deterministic endpoints read and write. Pydantic validates it on
every load and save, so a malformed row can never silently reach the engine.

Only a single resolved vehicle key is persisted for the current car (DATA-11
step 4's ``ResolvedVehicle`` outcome). Surfacing ``equivalent_candidates`` or
an unresolved search to the employee as a live conversational step is the
agent/UI's job (Phases 5-6); this layer stores the outcome once the employee
(or the rep) has picked one, which is what a deterministic PATCH needs.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

CATALOGUE_CAR_ID_PATTERN = r"^CAR-\d{2}$"

# Every state model below is part of the public API contract (nested in
# ConversationResponse/ProfilePatchRequest), so it is camelCase on the wire
# like the rest of the API - even though it is also constructed internally
# with snake_case keyword arguments (compute.py, api/routers/rep.py).
# `populate_by_name=True` accepts both spellings on input; FastAPI's default
# `response_model_by_alias=True` renders the camelCase alias on output.
_STATE_MODEL_CONFIG = ConfigDict(extra="forbid", alias_generator=to_camel, populate_by_name=True)


class ProfileState(BaseModel):
    """UIE-05/AGENT-10: every field is optional while the agent/employee is
    still filling it in; ``missing_fields`` (domain) says what is still open."""

    model_config = _STATE_MODEL_CONFIG

    group: str | None = None
    occupation: str | None = None
    base_salary: Decimal | None = Field(default=None, ge=0)
    commissions: Decimal | None = Field(default=None, ge=0)
    bonus: Decimal | None = Field(default=None, ge=0)
    pension_rate_percent: Decimal | None = Field(default=None, ge=0, le=100)
    study_fund_rate_percent: Decimal | None = Field(default=None, ge=0, le=100)
    credit_points: Decimal | None = Field(default=None, ge=0)
    children_up_to_max_age: int | None = Field(default=None, ge=0)


class CurrentCatalogueCar(BaseModel):
    """DATA-11 step 1: a catalogue pick, accepted only once the registration
    year is confirmed against the catalogue row (checked in ``compute.py``)."""

    model_config = _STATE_MODEL_CONFIG

    kind: Literal["catalogue_car"] = "catalogue_car"
    car_id: str = Field(pattern=CATALOGUE_CAR_ID_PATTERN)
    confirmed_reg_year: str
    participation: Decimal | None = Field(default=None, ge=0)


class VehicleKey(BaseModel):
    model_config = _STATE_MODEL_CONFIG

    reg_year: str
    vehicle_type_code: str
    manufacturer_code: str
    model_code: str


class CurrentResolvedVehicle(BaseModel):
    """A non-catalogue current car, resolved by a prior ``/api/vehicles/search``
    + narrowing pass (DATA-11 step 4). The key fields name the CSV row the
    calculation reads. ``equivalent_keys`` is non-empty only for a
    calculation-resolved car (Q5(i)): the other CSV rows that remained, all
    agreeing on value of use and drive code - stored so the identity
    uncertainty stays visible instead of being collapsed into one key."""

    model_config = _STATE_MODEL_CONFIG

    kind: Literal["resolved_vehicle"] = "resolved_vehicle"
    reg_year: str
    vehicle_type_code: str
    manufacturer_code: str
    model_code: str
    participation: Decimal | None = Field(default=None, ge=0)
    equivalent_keys: list[VehicleKey] = Field(default_factory=list)


class CurrentWaiver(BaseModel):
    model_config = _STATE_MODEL_CONFIG

    kind: Literal["waiver"] = "waiver"
    maintenance: Decimal = Field(ge=0)


class CurrentNoCar(BaseModel):
    model_config = _STATE_MODEL_CONFIG

    kind: Literal["no_car"] = "no_car"


CurrentSituation = Annotated[
    CurrentCatalogueCar | CurrentResolvedVehicle | CurrentWaiver | CurrentNoCar,
    Field(discriminator="kind"),
]


class AlternativeChoice(BaseModel):
    """BR-16: an alternative is a catalogue car or a waiver, never a free-form
    vehicle. ``participation_override`` lets a disputed/rep-answered
    participation (BR-11) replace the catalogue default for one alternative."""

    model_config = _STATE_MODEL_CONFIG

    choice: str = Field(pattern=rf"{CATALOGUE_CAR_ID_PATTERN}|^waiver$")
    participation_override: Decimal | None = Field(default=None, ge=0)


class ConversationState(BaseModel):
    model_config = _STATE_MODEL_CONFIG

    profile: ProfileState = Field(default_factory=ProfileState)
    current: CurrentSituation | None = None
    alternatives: list[AlternativeChoice] = Field(default_factory=list)
