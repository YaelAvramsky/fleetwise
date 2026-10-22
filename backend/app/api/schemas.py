"""Request and response bodies (API-01). Response models render every money
amount as ``{"value": "<exact Decimal>", "display": <rounded int>}`` (§5.3),
so the frontend never re-rounds a number the engine already rounded.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.compute import ScenarioFacts
from app.api.state_schemas import (
    AlternativeChoice,
    CurrentSituation,
    ProfileState,
)
from app.domain.models import NetBreakdown
from app.domain.money import to_display


class MoneyValue(BaseModel):
    value: str
    display: int

    @classmethod
    def of(cls, amount: Decimal) -> MoneyValue:
        from app.domain.money import to_display

        return cls(value=str(amount), display=to_display(amount))


class BreakdownResponse(BaseModel):
    gross: MoneyValue
    valueOfUse: MoneyValue
    maintenance: MoneyValue
    electricGross: MoneyValue
    taxable: MoneyValue
    taxRaw: MoneyValue
    credits: MoneyValue
    incomeTax: MoneyValue
    nationalInsurance: MoneyValue
    health: MoneyValue
    pension: MoneyValue
    studyFund: MoneyValue
    participation: MoneyValue
    familyShare: MoneyValue
    net: MoneyValue

    @classmethod
    def of(cls, b: NetBreakdown) -> BreakdownResponse:
        return cls(
            gross=MoneyValue.of(b.gross),
            valueOfUse=MoneyValue.of(b.value_of_use),
            maintenance=MoneyValue.of(b.maintenance),
            electricGross=MoneyValue.of(b.electric_gross),
            taxable=MoneyValue.of(b.taxable),
            taxRaw=MoneyValue.of(b.tax_raw),
            credits=MoneyValue.of(b.credits),
            incomeTax=MoneyValue.of(b.income_tax),
            nationalInsurance=MoneyValue.of(b.national_insurance),
            health=MoneyValue.of(b.health),
            pension=MoneyValue.of(b.pension),
            studyFund=MoneyValue.of(b.study_fund),
            participation=MoneyValue.of(b.participation),
            familyShare=MoneyValue.of(b.family_share),
            net=MoneyValue.of(b.net),
        )


class ScenarioFactsResponse(BaseModel):
    """UIE-02: what a scenario is (cost, participation and its source, value
    of use, maintenance), shown even when its net is withheld."""

    kind: Literal["car", "waiver", "no_car"]
    label: str
    monthlyCost: int | None
    valueOfUse: int
    maintenance: int
    participation: int
    participationSource: Literal["employee", "catalogue_default", "rep_answer"] | None
    isFamilyCar: bool
    isElectric: bool

    @classmethod
    def of(cls, facts: ScenarioFacts) -> ScenarioFactsResponse:
        return cls(
            kind=facts.kind,
            label=facts.label,
            monthlyCost=to_display(facts.monthly_cost) if facts.monthly_cost is not None else None,
            valueOfUse=to_display(facts.value_of_use),
            maintenance=to_display(facts.maintenance),
            participation=to_display(facts.participation),
            participationSource=facts.participation_source,  # type: ignore[arg-type]
            isFamilyCar=facts.is_family_car,
            isElectric=facts.is_electric,
        )


class TodayResponse(BaseModel):
    netDisplay: int
    breakdown: BreakdownResponse
    facts: ScenarioFactsResponse


class AlternativeResponse(BaseModel):
    choice: str
    label: str | None
    status: Literal["ok", "ineligible", "missing", "pending_rep"]
    eligible: bool | None
    reason: str | None
    netDisplay: int | None
    diffDisplay: int | None
    explanation: str | None
    facts: ScenarioFactsResponse | None
    breakdown: BreakdownResponse | None


class ProfileConsistencyResponse(BaseModel):
    status: Literal["consistent", "missing", "not_in_table", "mismatch"]
    tableGroup: str | None


class RepQuestionSummary(BaseModel):
    id: uuid.UUID
    kind: str
    questionText: str
    status: str
    createdAt: datetime
    # The target scenario ("today" / "alt:CAR-10"), so the UI can mark which
    # comparison column is waiting on the rep; null for free_text.
    scenario: str | None = None
    answeredAt: datetime | None = None


class MessageResponse(BaseModel):
    """One row of the conversation transcript (AGENT-07, UIE-01). ``content``
    is the same shape the agent persisted - a chat UI renders it by ``role``
    (``user``/``assistant`` show ``content.text``; ``tool`` and ``event`` rows
    are for debugging/audit, not meant to be shown verbatim to the employee)."""

    id: uuid.UUID
    role: str
    content: dict[str, object]
    createdAt: datetime
    continuationFor: uuid.UUID | None = None


class ConversationResponse(BaseModel):
    id: uuid.UUID
    status: str
    stateVersion: int
    busy: bool
    profile: ProfileState
    current: CurrentSituation | None
    alternatives: list[AlternativeChoice]
    missingFields: list[str]
    profileConsistency: ProfileConsistencyResponse
    groupBudget: int | None
    familyTrackEligible: bool | None
    # Q2: true only after the agent could not escalate for lack of an employee
    # number and none has been stored since. The number itself is never returned.
    repContactRequired: bool
    today: TodayResponse | None
    alternativeResults: list[AlternativeResponse]
    openQuestions: list[RepQuestionSummary]
    messages: list[MessageResponse] = Field(default_factory=list)


MAX_MESSAGE_LENGTH = 4000
MAX_ALTERNATIVES = 25
MAX_REP_NOTE_LENGTH = 2000


class PostMessageRequest(BaseModel):
    # Stripped first, so a whitespace-only message is rejected like an empty one.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)


class ProfilePatchRequest(BaseModel):
    """PATCH .../profile: a partial update, merged onto the stored profile and
    current situation (UIE-05). A field set to ``null`` explicitly clears it;
    an omitted field is left unchanged."""

    model_config = ConfigDict(extra="forbid")

    profile: ProfileState | None = None
    current: CurrentSituation | None = Field(default=None)
    clearCurrent: bool = False


class CompareRequest(BaseModel):
    """POST .../compare: replaces the alternative list wholesale (BR-16). Each
    choice may appear once. ``participationOverride`` is ignored on input: a
    stored rep answer stays with its choice (UIR-02)."""

    model_config = ConfigDict(extra="forbid")

    alternatives: list[AlternativeChoice] = Field(max_length=MAX_ALTERNATIVES)

    @field_validator("alternatives")
    @classmethod
    def _choices_are_unique(cls, alternatives: list[AlternativeChoice]) -> list[AlternativeChoice]:
        choices = [a.choice for a in alternatives]
        if len(choices) != len(set(choices)):
            raise ValueError("each alternative may be chosen once")
        return alternatives


class RepContactRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employeeNumber: str = Field(min_length=1, max_length=64)


class CatalogueCarResponse(BaseModel):
    id: str
    group: str
    manufacturerName: str
    modelName: str
    modelDescription: str
    regYear: str
    drive: str
    listPrice: int
    valueOfUse: int
    companyCost: int
    employeeParticipationDefault: int
    isFamilyCar: bool


class OccupationResponse(BaseModel):
    name: str
    group: str
    carMandatory: bool
    waiverAllowed: bool
    maintenanceAmount: int | None


class VehicleRowResponse(BaseModel):
    regYear: str
    vehicleTypeCode: str
    manufacturerCode: str
    manufacturerName: str
    modelCode: str
    modelDescription: str
    commercialName: str
    driveCode: str
    listPrice: int
    valueOfUse: int


class VehicleSearchResponse(BaseModel):
    """``status`` is decided over every matching row; ``candidates`` lists at
    most ``MAX_SEARCH_CANDIDATES`` of them and ``candidateCount`` says how
    many matched in all."""

    status: Literal["resolved", "equivalent_candidates", "ambiguous", "not_found"]
    candidates: list[VehicleRowResponse]
    candidateCount: int
    distinguishingAttributes: list[str]


class RepQuestionDetailResponse(BaseModel):
    id: uuid.UUID
    conversationId: uuid.UUID
    kind: str
    context: dict[str, object]
    questionText: str
    status: str
    createdAt: datetime
    answeredAt: datetime | None
    # UIR-05: only the two kinds that need identification ever carry this -
    # never participation_amount or free_text.
    repContact: dict[str, object] | None = None
    scenario: str | None = None
    # The rep's own validated answer and note, for the answered-state view.
    answer: dict[str, object] | None = None
    answerNote: str | None = None


class GroupResponse(BaseModel):
    name: str
    budget: int


class RepAnswerRequest(BaseModel):
    """POST /api/rep/questions/{id}/answer: the kind-specific answer plus an
    optional free-text note (UIR-02). ``kind`` must match the question's own
    kind - checked by the handler, not by this permissive envelope, so a
    wrong-kind payload still reports a precise 422."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal[
        "participation_amount", "vehicle_identification", "profile_consistency", "free_text"
    ]
    answer: dict[str, object] = Field(default_factory=dict)
    note: str | None = Field(default=None, max_length=MAX_REP_NOTE_LENGTH)
