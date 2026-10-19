"""BR-12/AGENT-02/AGENT-11: ask only for what is missing."""

from __future__ import annotations

from app.domain.missing import EmployeeProfileDraft, missing_fields


def test_occupation_always_required() -> None:
    draft = EmployeeProfileDraft()
    assert "occupation" in missing_fields(draft, family_track_in_scope=False)


def test_children_not_required_without_family_track() -> None:
    draft = EmployeeProfileDraft(occupation="מנהל/ת מוצר")
    assert missing_fields(draft, family_track_in_scope=False) == []


def test_children_required_when_family_track_in_scope() -> None:
    draft = EmployeeProfileDraft(occupation="מנהל/ת מוצר")
    missing = missing_fields(draft, family_track_in_scope=True)
    assert "children_up_to_max_age" in missing


def test_nothing_missing_once_both_are_provided() -> None:
    draft = EmployeeProfileDraft(occupation="מנהל/ת מוצר", children_up_to_max_age=5)
    assert missing_fields(draft, family_track_in_scope=True) == []


def test_occupation_asked_once_no_duplicate() -> None:
    """Once the occupation is given, it never reappears in missing_fields."""
    draft = EmployeeProfileDraft(occupation="מנהל/ת מוצר")
    assert missing_fields(draft, family_track_in_scope=True).count("occupation") == 0
