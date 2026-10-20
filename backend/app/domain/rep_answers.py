"""Typed representative answers per question kind (UIR-02). Each model
validates its own shape (a 422 at the API layer is just a ``ValidationError``
here); ``apply_rep_answer`` maps a validated answer onto the engine input it
targets. Vehicle and occupation lookups are passed in, so this module stays
pure - no I/O.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.data.occupations import Occupation
from app.data.vou_csv import VouCsvIndex, VouRow
from app.domain.money import to_display

# UIR-02's own sanity bound on a representative-entered amount - not a
# configurable business figure, so it is not read from rules.json.
_MAX_PARTICIPATION_AMOUNT = Decimal("99999")


class ParticipationAmountAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["participation_amount"] = "participation_amount"
    amount: Decimal = Field(ge=0, le=_MAX_PARTICIPATION_AMOUNT)


class VehicleIdentificationAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["vehicle_identification"] = "vehicle_identification"
    regYear: str
    vehicleTypeCode: str
    manufacturerCode: str
    modelCode: str


class ProfileConsistencyAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["profile_consistency"] = "profile_consistency"
    group: str
    occupation: str | None = None


class FreeTextAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["free_text"] = "free_text"
    note: str = Field(min_length=1)


RepAnswer = (
    ParticipationAmountAnswer
    | VehicleIdentificationAnswer
    | ProfileConsistencyAnswer
    | FreeTextAnswer
)


class UnknownGroupError(Exception):
    """Raised when a profile_consistency answer names a group outside groupOrder."""


class UnknownOccupationError(Exception):
    """Raised when a profile_consistency answer names an occupation outside the table."""


@dataclass(frozen=True, slots=True)
class ParticipationResolved:
    amount: Decimal
    source: Literal["rep_answer"] = "rep_answer"


@dataclass(frozen=True, slots=True)
class VehicleResolved:
    row: VouRow
    source: Literal["rep_answer"] = "rep_answer"


@dataclass(frozen=True, slots=True)
class ProfileResolved:
    group: str
    occupation: Occupation | None
    source: Literal["rep_answer"] = "rep_answer"


@dataclass(frozen=True, slots=True)
class NoteOnly:
    """free_text: never changes an engine input (UIR-02) - the note is shown
    to the employee verbatim, nothing else."""

    note: str


ApplyResult = ParticipationResolved | VehicleResolved | ProfileResolved | NoteOnly


def apply_rep_answer(
    answer: RepAnswer,
    *,
    tax_year: str,
    vou_index: VouCsvIndex | None = None,
    group_order: list[str] | None = None,
    occupations: list[Occupation] | None = None,
) -> ApplyResult:
    if isinstance(answer, ParticipationAmountAnswer):
        return ParticipationResolved(amount=answer.amount)

    if isinstance(answer, VehicleIdentificationAnswer):
        if vou_index is None:
            raise ValueError("vehicle_identification answers need the CSV index")
        row = vou_index.get(
            tax_year,
            answer.regYear,
            answer.vehicleTypeCode,
            answer.manufacturerCode,
            answer.modelCode,
        )
        return VehicleResolved(row=row)

    if isinstance(answer, ProfileConsistencyAnswer):
        if group_order is None or occupations is None:
            raise ValueError("profile_consistency answers need group_order and occupations")
        if answer.group not in group_order:
            raise UnknownGroupError(answer.group)
        occupation: Occupation | None = None
        if answer.occupation is not None:
            occupation = next((o for o in occupations if o.name == answer.occupation), None)
            if occupation is None:
                raise UnknownOccupationError(answer.occupation)
        return ProfileResolved(group=answer.group, occupation=occupation)

    if isinstance(answer, FreeTextAnswer):
        return NoteOnly(note=answer.note)

    raise TypeError(f"Unknown rep answer type: {answer!r}")


def describe_rep_answer(resolved: ApplyResult, note: str | None = None) -> str:
    """The employee-facing Hebrew line for a rep answer (§5.5 step 3: shown
    verbatim, marked as the rep's). Built only from the validated answer and
    the CSV row it resolved to - never from free LLM text."""
    if isinstance(resolved, NoteOnly):
        return resolved.note
    if isinstance(resolved, ParticipationResolved):
        text = f"סכום ההשתתפות: {to_display(resolved.amount):,} ₪"
    elif isinstance(resolved, VehicleResolved):
        row = resolved.row
        name = " ".join(part for part in (row.commercial_name, row.model_description) if part)
        text = f"הרכב זוהה במאגר רשות המסים: {name} ({row.reg_year})"
    else:
        text = f"קבוצת הזכאות: {resolved.group}"
        if resolved.occupation is not None:
            text += f" · עיסוק: {resolved.occupation.name}"
    if note and note.strip():
        text += f" · הערה: {note.strip()}"
    return text
