"""Eligibility rules (§4.2): car-group choice (BR-02), the family track
(BR-03/04), waiver (BR-08), and the group/occupation consistency check
(BR-13). Reason text always comes from ``explain_he``.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from app.config.rules_schema import RulesConfig
from app.data.occupations import Occupation
from app.domain import explain_he


@dataclass(frozen=True, slots=True)
class Eligible:
    reason: str


@dataclass(frozen=True, slots=True)
class Ineligible:
    reason: str


EligibilityResult = Eligible | Ineligible


def check_car_choice(
    employee_group: str,
    car_group: str,
    rules: RulesConfig,
    *,
    company_cost: int | None = None,
) -> EligibilityResult:
    """BR-02: only the employee's own group or lower, never higher. A14: a
    regular car costing more than its own group's budget is not offered -
    the rules do not say who pays that gap, so it is not guessed."""
    order = rules.groupOrder
    if order.index(car_group) > order.index(employee_group):
        return Ineligible(reason=explain_he.CAR_GROUP_INELIGIBLE)
    if company_cost is not None and company_cost > rules.budgets[car_group]:
        return Ineligible(reason=explain_he.CAR_OVER_BUDGET)
    return Eligible(reason=explain_he.CAR_GROUP_ELIGIBLE)


def check_family_track(children_up_to_max_age: int, rules: RulesConfig) -> EligibilityResult:
    """BR-03/BR-04: 4+ children up to the configured max age."""
    track = rules.familyTrack
    if children_up_to_max_age >= track.minChildren:
        employee_share_percent = Decimal(str(track.gapSplitEmployee)) * Decimal(100)
        return Eligible(
            reason=explain_he.family_track_eligible(children_up_to_max_age, employee_share_percent)
        )
    return Ineligible(
        reason=explain_he.family_track_ineligible(track.minChildren, track.childMaxAge)
    )


def check_waiver(occupation: Occupation) -> EligibilityResult:
    """BR-08: only occupations that allow a waiver."""
    if occupation.waiver_allowed:
        return Eligible(reason=explain_he.WAIVER_ELIGIBLE)
    return Ineligible(reason=explain_he.WAIVER_INELIGIBLE)


class ProfileConsistency(str, Enum):
    """BR-13."""

    CONSISTENT = "consistent"
    MISSING = "missing"
    NOT_IN_TABLE = "not_in_table"
    MISMATCH = "mismatch"


def check_profile_consistency(
    stated_group: str | None,
    stated_occupation_name: str | None,
    occupations: list[Occupation],
    *,
    confirmed_by_rep: bool = False,
) -> tuple[ProfileConsistency, Occupation | None]:
    """BR-13: the stated group must match the occupation table's group. An
    occupation not present in the table is distinct from one not yet stated.
    ``confirmed_by_rep``: the representative answered the conflict with this
    exact group/occupation pair, so it is resolved even where it differs from
    the table - the rep, not the table, has the final word (X14)."""
    if stated_occupation_name is None:
        return ProfileConsistency.MISSING, None

    occupation = next((o for o in occupations if o.name == stated_occupation_name), None)
    if occupation is None:
        return ProfileConsistency.NOT_IN_TABLE, None

    if stated_group is None:
        return ProfileConsistency.MISMATCH, occupation
    if occupation.group != stated_group and not confirmed_by_rep:
        return ProfileConsistency.MISMATCH, occupation

    return ProfileConsistency.CONSISTENT, occupation
