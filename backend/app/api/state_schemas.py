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
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

CATALOGUE_CAR_ID_PATTERN = r"^CAR-\d{2}$"

# SEC-05 input sanity bounds - not business rules (those stay in
# config/rules.json). They reject typos and abuse such as a 10-digit salary,
# well above any real monthly figure. The participation/maintenance cap
# matches the rep answer's own bound (domain/rep_answers.py).
MAX_MONTHLY_INCOME = Decimal("1000000")
MAX_MONTHLY_CAR_AMOUNT = Decimal("99999")
MAX_CREDIT_POINTS = Decimal("50")
MAX_CHILDREN = 30
MAX_TEXT_FIELD_LENGTH = 100
MAX_CODE_LENGTH = 16
# One less than the vehicle search's candidate cap: a calculation-resolved
# car stores every other row the search listed.
MAX_SEARCH_CANDIDATES = 200
MAX_EQUIVALENT_KEYS = MAX_SEARCH_CANDIDATES - 1

# Every state model below is part of the public API contract (nested in
# ConversationResponse/ProfilePatchRequest), so it is camelCase on the wire
# like the rest of the API - even though it is also constructed internally
# with snake_case keyword arguments (compute.py, api/routers/rep.py).
# `populate_by_name=True` accepts both spellings on input; FastAPI's default
# `response_model_by_alias=True` renders the camelCase alias on output.
_STATE_MODEL_CONFIG = ConfigDict(extra="forbid", alias_generator=to_camel, populate_by_name=True)

# Who supplied a value (UIR-02: a rep answer is stored "with source rep_answer").
# Only the rep-answer endpoint ever sets "rep_answer"; every employee/agent
# write goes through ``carry_profile_source``/``carry_current_sources``, which
# ignore any client-sent source.
ValueSource = Literal["employee", "rep_answer"]


def _omit_schema_default(schema: dict[str, Any]) -> None:
    # openapi-typescript turns a property with a JSON-schema default into a
    # required one; a source is server-set (ignored on input), so clients must
    # be free to omit it.
    schema.pop("default", None)


def _source_field() -> Any:
    return Field(default="employee", json_schema_extra=_omit_schema_default)


class ProfileState(BaseModel):
    """UIE-05/AGENT-10: every field is optional while the agent/employee is
    still filling it in; ``missing_fields`` (domain) says what is still open.
    ``group_source`` covers the group/occupation pair a ``profile_consistency``
    answer confirms."""

    model_config = _STATE_MODEL_CONFIG

    group: str | None = Field(default=None, max_length=MAX_TEXT_FIELD_LENGTH)
    occupation: str | None = Field(default=None, max_length=MAX_TEXT_FIELD_LENGTH)
    group_source: ValueSource = _source_field()
    base_salary: Decimal | None = Field(default=None, ge=0, le=MAX_MONTHLY_INCOME)
    commissions: Decimal | None = Field(default=None, ge=0, le=MAX_MONTHLY_INCOME)
    bonus: Decimal | None = Field(default=None, ge=0, le=MAX_MONTHLY_INCOME)
    pension_rate_percent: Decimal | None = Field(default=None, ge=0, le=100)
    study_fund_rate_percent: Decimal | None = Field(default=None, ge=0, le=100)
    credit_points: Decimal | None = Field(default=None, ge=0, le=MAX_CREDIT_POINTS)
    children_up_to_max_age: int | None = Field(default=None, ge=0, le=MAX_CHILDREN)


class CurrentCatalogueCar(BaseModel):
    """DATA-11 step 1: a catalogue pick, accepted only once the registration
    year is confirmed against the catalogue row (checked in ``compute.py``)."""

    model_config = _STATE_MODEL_CONFIG

    kind: Literal["catalogue_car"] = "catalogue_car"
    car_id: str = Field(pattern=CATALOGUE_CAR_ID_PATTERN)
    confirmed_reg_year: str = Field(max_length=MAX_CODE_LENGTH)
    participation: Decimal | None = Field(default=None, ge=0, le=MAX_MONTHLY_CAR_AMOUNT)
    participation_source: ValueSource = _source_field()


class VehicleKey(BaseModel):
    model_config = _STATE_MODEL_CONFIG

    reg_year: str = Field(max_length=MAX_CODE_LENGTH)
    vehicle_type_code: str = Field(max_length=MAX_CODE_LENGTH)
    manufacturer_code: str = Field(max_length=MAX_CODE_LENGTH)
    model_code: str = Field(max_length=MAX_CODE_LENGTH)


class CurrentResolvedVehicle(BaseModel):
    """A non-catalogue current car, resolved by a prior ``/api/vehicles/search``
    + narrowing pass (DATA-11 step 4). The key fields name the CSV row the
    calculation reads. ``equivalent_keys`` is non-empty only for a
    calculation-resolved car (Q5(i)): the other CSV rows that remained, all
    agreeing on value of use and drive code - stored so the identity
    uncertainty stays visible instead of being collapsed into one key."""

    model_config = _STATE_MODEL_CONFIG

    kind: Literal["resolved_vehicle"] = "resolved_vehicle"
    reg_year: str = Field(max_length=MAX_CODE_LENGTH)
    vehicle_type_code: str = Field(max_length=MAX_CODE_LENGTH)
    manufacturer_code: str = Field(max_length=MAX_CODE_LENGTH)
    model_code: str = Field(max_length=MAX_CODE_LENGTH)
    participation: Decimal | None = Field(default=None, ge=0, le=MAX_MONTHLY_CAR_AMOUNT)
    participation_source: ValueSource = _source_field()
    equivalent_keys: list[VehicleKey] = Field(
        default_factory=list, max_length=MAX_EQUIVALENT_KEYS
    )
    identification_source: ValueSource = _source_field()


class CurrentWaiver(BaseModel):
    model_config = _STATE_MODEL_CONFIG

    kind: Literal["waiver"] = "waiver"
    maintenance: Decimal = Field(ge=0, le=MAX_MONTHLY_CAR_AMOUNT)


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
    participation_override: Decimal | None = Field(
        default=None, ge=0, le=MAX_MONTHLY_CAR_AMOUNT
    )


class ConversationState(BaseModel):
    model_config = _STATE_MODEL_CONFIG

    profile: ProfileState = Field(default_factory=ProfileState)
    current: CurrentSituation | None = None
    alternatives: list[AlternativeChoice] = Field(default_factory=list)


def carry_profile_source(old: ProfileState, new: ProfileState) -> ProfileState:
    """A rep confirmation stays only while the group/occupation it confirmed
    is unchanged; any other employee/agent write is the employee's."""
    unchanged = (old.group, old.occupation) == (new.group, new.occupation)
    return new.model_copy(update={"group_source": old.group_source if unchanged else "employee"})


def _vehicle_identity(current: CurrentSituation | None) -> tuple[str, ...] | None:
    if isinstance(current, CurrentCatalogueCar):
        return ("catalogue_car", current.car_id, current.confirmed_reg_year)
    if isinstance(current, CurrentResolvedVehicle):
        return (
            "resolved_vehicle",
            current.reg_year,
            current.vehicle_type_code,
            current.manufacturer_code,
            current.model_code,
        )
    return None


def carry_current_sources(
    old: CurrentSituation | None, new: CurrentSituation | None
) -> CurrentSituation | None:
    """Same rule for the current car: a rep-answered participation or vehicle
    key keeps its label only while the same car (and amount) is kept."""
    if not isinstance(new, CurrentCatalogueCar | CurrentResolvedVehicle):
        return new
    same_car = _vehicle_identity(old) == _vehicle_identity(new)
    update: dict[str, object] = {"participation_source": "employee"}
    if (
        same_car
        and isinstance(old, CurrentCatalogueCar | CurrentResolvedVehicle)
        and old.participation == new.participation
    ):
        update["participation_source"] = old.participation_source
    if isinstance(new, CurrentResolvedVehicle):
        update["identification_source"] = (
            old.identification_source
            if same_car and isinstance(old, CurrentResolvedVehicle)
            else "employee"
        )
    return new.model_copy(update=update)
