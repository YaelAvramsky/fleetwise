"""Required-field checks (BR-12, AGENT-02/11): ask only for what is missing.
The occupation is required for every scenario (it gates both the group check
and waiver eligibility); the children count is required only once a family
car is in scope for the conversation.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class EmployeeProfileDraft:
    """The optional-field mirror of ``EmployeeProfile`` used while the agent
    is still collecting data. ``None`` means not yet provided."""

    occupation: str | None = None
    children_up_to_max_age: int | None = None


def missing_fields(draft: EmployeeProfileDraft, *, family_track_in_scope: bool) -> list[str]:
    missing: list[str] = []
    if draft.occupation is None:
        missing.append("occupation")
    if family_track_in_scope and draft.children_up_to_max_age is None:
        missing.append("children_up_to_max_age")
    return missing
