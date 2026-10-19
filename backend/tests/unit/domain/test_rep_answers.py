"""UIR-02: typed representative answers per kind, and apply_rep_answer()."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.data.occupations import Occupation
from app.data.vou_csv import VehicleNotFound, VouCsvIndex
from app.domain.rep_answers import (
    FreeTextAnswer,
    NoteOnly,
    ParticipationAmountAnswer,
    ParticipationResolved,
    ProfileConsistencyAnswer,
    ProfileResolved,
    UnknownGroupError,
    UnknownOccupationError,
    VehicleIdentificationAnswer,
    VehicleResolved,
    apply_rep_answer,
)

OCCUPATIONS = [
    Occupation(
        name="מפתח/ת תוכנה",
        group="ב",
        car_mandatory=False,
        waiver_allowed=True,
        maintenance_amount=1500,
    ),
]
GROUP_ORDER = ["א", "ב", "ג", "ד"]


def test_participation_amount_valid() -> None:
    answer = ParticipationAmountAnswer(amount=Decimal(350))
    result = apply_rep_answer(answer, tax_year="2026")
    assert isinstance(result, ParticipationResolved)
    assert result.amount == Decimal(350)
    assert result.source == "rep_answer"


def test_participation_amount_negative_rejected() -> None:
    with pytest.raises(ValidationError):
        ParticipationAmountAnswer(amount=Decimal(-1))


def test_participation_amount_too_large_rejected() -> None:
    with pytest.raises(ValidationError):
        ParticipationAmountAnswer(amount=Decimal(100000))


def test_vehicle_identification_valid(vou_index: VouCsvIndex) -> None:
    answer = VehicleIdentificationAnswer(
        regYear="2025", vehicleTypeCode="1", manufacturerCode="01014", modelCode="00003"
    )
    result = apply_rep_answer(answer, tax_year="2026", vou_index=vou_index)
    assert isinstance(result, VehicleResolved)
    assert result.row.commercial_name == "ATTO 3"
    assert result.source == "rep_answer"


def test_vehicle_identification_unknown_key_raises(vou_index: VouCsvIndex) -> None:
    """X11: an unknown key never produces a guessed number."""
    answer = VehicleIdentificationAnswer(
        regYear="1999", vehicleTypeCode="1", manufacturerCode="99999", modelCode="99999"
    )
    with pytest.raises(VehicleNotFound):
        apply_rep_answer(answer, tax_year="2026", vou_index=vou_index)


def test_profile_consistency_valid() -> None:
    answer = ProfileConsistencyAnswer(group="ב", occupation="מפתח/ת תוכנה")
    result = apply_rep_answer(
        answer, tax_year="2026", group_order=GROUP_ORDER, occupations=OCCUPATIONS
    )
    assert isinstance(result, ProfileResolved)
    assert result.group == "ב"
    assert result.occupation is not None
    assert result.occupation.name == "מפתח/ת תוכנה"


def test_profile_consistency_unknown_group_raises() -> None:
    answer = ProfileConsistencyAnswer(group="ה")
    with pytest.raises(UnknownGroupError):
        apply_rep_answer(answer, tax_year="2026", group_order=GROUP_ORDER, occupations=OCCUPATIONS)


def test_profile_consistency_unknown_occupation_raises() -> None:
    answer = ProfileConsistencyAnswer(group="ב", occupation="לא קיים")
    with pytest.raises(UnknownOccupationError):
        apply_rep_answer(answer, tax_year="2026", group_order=GROUP_ORDER, occupations=OCCUPATIONS)


def test_free_text_never_changes_engine_input() -> None:
    answer = FreeTextAnswer(note="בתוקף מ-1/1")
    result = apply_rep_answer(answer, tax_year="2026")
    assert isinstance(result, NoteOnly)
    assert result.note == "בתוקף מ-1/1"


def test_free_text_empty_note_rejected() -> None:
    with pytest.raises(ValidationError):
        FreeTextAnswer(note="")


def test_vehicle_identification_without_index_raises() -> None:
    answer = VehicleIdentificationAnswer(
        regYear="2025", vehicleTypeCode="1", manufacturerCode="01014", modelCode="00003"
    )
    with pytest.raises(ValueError, match="CSV index"):
        apply_rep_answer(answer, tax_year="2026")


def test_profile_consistency_without_lookups_raises() -> None:
    answer = ProfileConsistencyAnswer(group="ב")
    with pytest.raises(ValueError, match="group_order and occupations"):
        apply_rep_answer(answer, tax_year="2026")


def test_profile_consistency_without_occupation_name_resolves_with_none() -> None:
    answer = ProfileConsistencyAnswer(group="ב")
    result = apply_rep_answer(
        answer, tax_year="2026", group_order=GROUP_ORDER, occupations=OCCUPATIONS
    )
    assert isinstance(result, ProfileResolved)
    assert result.occupation is None


def test_wrong_kind_payload_rejected() -> None:
    """A payload for the wrong kind: extra='forbid' means a stray field (here,
    a vehicle field on a participation answer) is a validation error (422)."""
    with pytest.raises(ValidationError):
        ParticipationAmountAnswer.model_validate(
            {"amount": 100, "regYear": "2025"}
        )
