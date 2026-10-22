"""Combines eligibility and net calculation into one comparison result:
today (always shown) against N alternatives. Eligibility for each
alternative is computed by the caller (``eligibility.py``) - this module
never guesses at it - so that comparing a car against a family or a regular
track, or a waiver, stays the caller's explicit choice (BR-16).
"""

from __future__ import annotations

from dataclasses import dataclass

from app.config.rules_schema import RulesConfig
from app.domain.eligibility import EligibilityResult, Ineligible
from app.domain.explain_he import build_two_line_explanation
from app.domain.models import EmployeeProfile, NetBreakdown, Scenario
from app.domain.money import to_display
from app.domain.net_calc import scenario_net


@dataclass(frozen=True, slots=True)
class AlternativeResult:
    label: str
    eligibility: EligibilityResult
    breakdown: NetBreakdown | None
    net_display: int | None
    diff_display: int | None
    explanation: str | None


@dataclass(frozen=True, slots=True)
class ComparisonResult:
    today_breakdown: NetBreakdown
    today_net_display: int
    alternatives: list[AlternativeResult]


def compare(
    profile: EmployeeProfile,
    today: Scenario,
    alternatives: list[tuple[Scenario, EligibilityResult]],
    rules: RulesConfig,
) -> ComparisonResult:
    """CALC-12/UIE-02: today's breakdown plus one result per alternative. An
    ineligible alternative carries its reason and no computed numbers - BR-12
    never guesses a net for a choice the employee cannot make."""
    today_breakdown = scenario_net(profile, today, rules)
    today_display = to_display(today_breakdown.net)

    results: list[AlternativeResult] = []
    for scenario, eligibility in alternatives:
        if isinstance(eligibility, Ineligible):
            results.append(
                AlternativeResult(
                    label=scenario.label,
                    eligibility=eligibility,
                    breakdown=None,
                    net_display=None,
                    diff_display=None,
                    explanation=None,
                )
            )
            continue

        alt_breakdown = scenario_net(profile, scenario, rules)
        alt_display = to_display(alt_breakdown.net)
        explanation = build_two_line_explanation(
            today,
            today_breakdown,
            scenario,
            alt_breakdown,
            rules.electric.netBonus,
            electric_grossed_up=rules.electric.method == "gross_up",
            maintenance_taxable=rules.waiver.maintenanceIsTaxable,
        )
        results.append(
            AlternativeResult(
                label=scenario.label,
                eligibility=eligibility,
                breakdown=alt_breakdown,
                net_display=alt_display,
                diff_display=alt_display - today_display,
                explanation=explanation,
            )
        )

    return ComparisonResult(
        today_breakdown=today_breakdown,
        today_net_display=today_display,
        alternatives=results,
    )
