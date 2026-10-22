"""Bridges persisted ``ConversationState`` to the pure domain engine
(Phase 3). This is the only place in the API layer that calls
``domain.comparison.compare`` - everything the employee/rep screens display
comes from here, never from hand-built numbers (SEC-07/AGENT-04 in spirit,
even before the agent itself exists).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from app.api.errors import unprocessable
from app.api.state_schemas import (
    ConversationState,
    CurrentCatalogueCar,
    CurrentNoCar,
    CurrentResolvedVehicle,
    CurrentSituation,
    CurrentWaiver,
    ProfileState,
)
from app.app_data import AppData
from app.data.catalogue import CatalogueCar
from app.data.occupations import Occupation
from app.data.vehicle_resolution import resolve_from_catalogue
from app.data.vou_csv import VehicleNotFound, VouRow
from app.domain import eligibility as elig
from app.domain.comparison import AlternativeResult, ComparisonResult, compare
from app.domain.eligibility import EligibilityResult, Eligible, Ineligible, ProfileConsistency
from app.domain.missing import EmployeeProfileDraft, missing_fields
from app.domain.models import (
    CarScenario,
    EmployeeProfile,
    NetBreakdown,
    NoCarScenario,
    Scenario,
    WaiverScenario,
)
from app.domain.money import percent_to_decimal, to_display

PROFILE_INCONSISTENT_REASON = "הקבוצה שהוזנה אינה תואמת את טבלת העיסוקים - ממתין לאישור/תיקון"
WAIVER_NOT_APPLICABLE_LABEL = "ויתור על הרכב"

AlternativeStatus = Literal["ok", "ineligible", "missing", "pending_rep"]


@dataclass(frozen=True, slots=True)
class ScenarioFacts:
    """UIE-02: the scenario's own inputs (cost, participation, value of use,
    maintenance), known before any net is computed - so an ineligible or
    pending alternative can still show what it is, just not a net."""

    kind: Literal["car", "waiver", "no_car"]
    label: str
    monthly_cost: Decimal | None
    value_of_use: Decimal
    maintenance: Decimal
    participation: Decimal
    participation_source: str | None
    is_family_car: bool
    is_electric: bool


@dataclass(frozen=True, slots=True)
class AlternativeOutcome:
    choice: str
    label: str | None
    eligible: bool | None
    reason: str | None
    net_display: int | None
    diff_display: int | None
    explanation: str | None
    status: AlternativeStatus = "ok"
    facts: ScenarioFacts | None = None
    breakdown: NetBreakdown | None = None


@dataclass(frozen=True, slots=True)
class ComputeResult:
    missing: list[str]
    profile_consistency: ProfileConsistency
    profile_consistency_table_group: str | None
    today_net_display: int | None
    alternatives: list[AlternativeOutcome]
    comparison: ComparisonResult | None
    today_facts: ScenarioFacts | None = None
    group_budget: int | None = None
    family_track_eligible: bool | None = None


def _scenario_facts(scenario: Scenario, eligible_drive_codes: list[str]) -> ScenarioFacts:
    if isinstance(scenario, CarScenario):
        return ScenarioFacts(
            kind="car",
            label=scenario.label,
            monthly_cost=scenario.monthly_cost,
            value_of_use=scenario.value_of_use,
            maintenance=Decimal(0),
            participation=scenario.participation,
            participation_source=scenario.participation_source,
            is_family_car=scenario.is_family_car,
            is_electric=scenario.drive_code in eligible_drive_codes,
        )
    if isinstance(scenario, WaiverScenario):
        return ScenarioFacts(
            kind="waiver",
            label=scenario.label,
            monthly_cost=None,
            value_of_use=Decimal(0),
            maintenance=scenario.maintenance,
            participation=Decimal(0),
            participation_source=None,
            is_family_car=False,
            is_electric=False,
        )
    return ScenarioFacts(
        kind="no_car",
        label=scenario.label,
        monthly_cost=None,
        value_of_use=Decimal(0),
        maintenance=Decimal(0),
        participation=Decimal(0),
        participation_source=None,
        is_family_car=False,
        is_electric=False,
    )


def _occupation_by_name(name: str | None, occupations: list[Occupation]) -> Occupation | None:
    if name is None:
        return None
    return next((o for o in occupations if o.name == name), None)


def _catalogue_car(car_id: str, catalogue: list[CatalogueCar]) -> CatalogueCar | None:
    return next((c for c in catalogue if c.id == car_id), None)


def _resolved_catalogue_scenario(
    car: CatalogueCar,
    *,
    participation: Decimal,
    participation_source: str,
    app_data: AppData,
) -> CarScenario:
    rules = app_data.rules
    resolved = resolve_from_catalogue(
        car.id,
        car.reg_year,
        catalogue=app_data.catalogue,
        vou_index=app_data.vou_index,
        vehicle_type_code=rules.catalogue.vehicleTypeCode,
        tax_year=str(rules.valueOfUse.taxYear),
    )
    if resolved is None:
        # DATA-07 cross-validates every catalogue car against the CSV at
        # startup, so this should be unreachable in practice - defensive only.
        raise unprocessable(
            "CATALOGUE_CAR_NOT_IN_CSV",
            f"רכב {car.id} אינו ניתן לשליפה ממאגר רשות המסים",
            carId=car.id,
        )
    return CarScenario(
        label=f"{car.model_name} ({resolved.row.reg_year})",
        value_of_use=Decimal(resolved.row.value_of_use),
        drive_code=resolved.row.drive_code,
        participation=participation,
        participation_source=participation_source,  # type: ignore[arg-type]
        is_family_car=car.id in rules.familyTrack.cars,
        monthly_cost=Decimal(car.company_cost),
        car_id=car.id,
    )


def _lookup_vou_row(
    app_data: AppData,
    tax_year: str,
    reg_year: str,
    vehicle_type_code: str,
    manufacturer_code: str,
    model_code: str,
) -> VouRow:
    try:
        return app_data.vou_index.get(
            tax_year, reg_year, vehicle_type_code, manufacturer_code, model_code
        )
    except VehicleNotFound as exc:
        raise unprocessable(
            "VEHICLE_NOT_FOUND",
            "המפתח שסופק אינו קיים במאגר שווי השימוש של רשות המסים",
            key=list(exc.key),
        ) from exc


def _build_today_scenario(current: CurrentSituation, app_data: AppData) -> Scenario | None:
    """Returns ``None`` when the current-car participation is still missing
    (caller adds ``current_participation`` to the missing list)."""
    if isinstance(current, CurrentCatalogueCar):
        car = _catalogue_car(current.car_id, app_data.catalogue)
        if car is None:
            raise unprocessable(
                "UNKNOWN_CATALOGUE_CAR", f"רכב {current.car_id} אינו בקטלוג", carId=current.car_id
            )
        if car.reg_year != current.confirmed_reg_year:
            raise unprocessable(
                "REG_YEAR_MISMATCH",
                f"שנת הרישום שאושרה ({current.confirmed_reg_year}) "
                f"אינה תואמת לקטלוג ({car.reg_year})",
                carId=current.car_id,
            )
        if current.participation is None:
            return None
        return _resolved_catalogue_scenario(
            car,
            participation=current.participation,
            participation_source=current.participation_source,
            app_data=app_data,
        )

    if isinstance(current, CurrentResolvedVehicle):
        tax_year = str(app_data.rules.valueOfUse.taxYear)
        row = _lookup_vou_row(
            app_data,
            tax_year,
            current.reg_year,
            current.vehicle_type_code,
            current.manufacturer_code,
            current.model_code,
        )
        for key in current.equivalent_keys:
            other = _lookup_vou_row(
                app_data,
                tax_year,
                key.reg_year,
                key.vehicle_type_code,
                key.manufacturer_code,
                key.model_code,
            )
            if (other.value_of_use, other.drive_code) != (row.value_of_use, row.drive_code):
                # Q5(i): rows are interchangeable for the calculation only when
                # they agree on every field it reads; otherwise it is ambiguous.
                raise unprocessable(
                    "EQUIVALENT_KEYS_DIFFER",
                    "הרכבים התואמים אינם זהים בשווי השימוש או בסוג ההנעה - יש לזהות את הרכב במדויק",
                )
        if current.participation is None:
            return None
        return CarScenario(
            label=f"{row.commercial_name} ({row.reg_year})",
            value_of_use=Decimal(row.value_of_use),
            drive_code=row.drive_code,
            participation=current.participation,
            participation_source=current.participation_source,
            is_family_car=False,
            monthly_cost=None,
            car_id=None,
        )

    if isinstance(current, CurrentWaiver):
        return WaiverScenario(
            label=f"ויתור - אחזקת רכב {to_display(current.maintenance):,} ₪",
            maintenance=current.maintenance,
        )

    if isinstance(current, CurrentNoCar):
        return NoCarScenario()

    raise TypeError(f"Unknown current-situation kind: {current!r}")


def profile_consistency(
    profile: ProfileState, app_data: AppData
) -> tuple[ProfileConsistency, Occupation | None]:
    """BR-13 for a stored profile: a group/occupation pair the representative
    answered (``group_source == "rep_answer"``, kept only while that pair is
    unchanged) counts as resolved."""
    return elig.check_profile_consistency(
        profile.group,
        profile.occupation,
        app_data.occupations,
        confirmed_by_rep=profile.group_source == "rep_answer",
    )


def _family_track_in_scope(state: ConversationState, rules_family_cars: list[str]) -> bool:
    if isinstance(state.current, CurrentCatalogueCar) and state.current.car_id in rules_family_cars:
        return True
    return any(alt.choice in rules_family_cars for alt in state.alternatives)


def compute(
    state: ConversationState,
    app_data: AppData,
    *,
    pending_choices: frozenset[str] = frozenset(),
    profile_escalated: bool = False,
) -> ComputeResult:
    """``pending_choices`` are alternatives with an open blocking rep question
    (BR-11: their net is withheld until the representative answers);
    ``profile_escalated`` means a BR-13 conflict already went to the rep, so
    the withheld verdicts are ``pending_rep`` rather than ``missing``."""
    rules = app_data.rules
    missing: list[str] = []

    profile = state.profile
    for field_name in (
        "group",
        "base_salary",
        "commissions",
        "bonus",
        "pension_rate_percent",
        "study_fund_rate_percent",
        "credit_points",
    ):
        if getattr(profile, field_name) is None:
            missing.append(field_name)
    if profile.group is not None and profile.group not in rules.groupOrder:
        # Writes refuse an unknown group (UNKNOWN_GROUP); a stored one is
        # asked again rather than reaching a budget lookup.
        missing.append("group")

    occupation = _occupation_by_name(profile.occupation, app_data.occupations)
    consistency, table_occupation = profile_consistency(profile, app_data)
    table_group = table_occupation.group if table_occupation is not None else None
    group_budget = rules.budgets.get(profile.group) if profile.group is not None else None
    family_track_eligible = (
        isinstance(elig.check_family_track(profile.children_up_to_max_age, rules), Eligible)
        if profile.children_up_to_max_age is not None
        else None
    )
    family_in_scope = _family_track_in_scope(state, rules.familyTrack.cars)
    missing.extend(
        missing_fields(
            EmployeeProfileDraft(
                occupation=profile.occupation,
                children_up_to_max_age=profile.children_up_to_max_age,
            ),
            family_track_in_scope=family_in_scope,
        )
    )

    if state.current is None:
        missing.append("current_situation")
        today_scenario: Scenario | None = None
    else:
        today_scenario = _build_today_scenario(state.current, app_data)
        if today_scenario is None:
            missing.append("current_participation")

    if missing:
        return ComputeResult(
            missing=sorted(set(missing)),
            profile_consistency=consistency,
            profile_consistency_table_group=table_group,
            today_net_display=None,
            alternatives=[],
            comparison=None,
            group_budget=group_budget,
            family_track_eligible=family_track_eligible,
        )

    assert profile.group is not None  # narrowed by the missing-field check above
    employee_profile = EmployeeProfile(
        group=profile.group,
        occupation=profile.occupation or "",
        base_salary=profile.base_salary or Decimal(0),
        commissions=profile.commissions or Decimal(0),
        bonus=profile.bonus or Decimal(0),
        pension_rate=percent_to_decimal(profile.pension_rate_percent or Decimal(0)),
        study_fund_rate=percent_to_decimal(profile.study_fund_rate_percent or Decimal(0)),
        credit_points=profile.credit_points or Decimal(0),
        children_up_to_max_age=profile.children_up_to_max_age or 0,
    )

    assert today_scenario is not None

    blocked_by_consistency = consistency in (
        ProfileConsistency.MISMATCH,
        ProfileConsistency.NOT_IN_TABLE,
    )
    unresolved_status: AlternativeStatus = "pending_rep" if profile_escalated else "missing"
    eligible_drive_codes = rules.electric.eligibleDriveCodes

    if (
        blocked_by_consistency
        and isinstance(today_scenario, CarScenario)
        and today_scenario.is_family_car
    ):
        # BR-13: a family car's share today is a gap over the group budget, so
        # today's net depends on the very group that is still unconfirmed.
        return ComputeResult(
            missing=[],
            profile_consistency=consistency,
            profile_consistency_table_group=table_group,
            today_net_display=None,
            alternatives=[
                AlternativeOutcome(
                    choice=alt.choice,
                    label=None,
                    eligible=None,
                    reason=PROFILE_INCONSISTENT_REASON,
                    net_display=None,
                    diff_display=None,
                    explanation=None,
                    status=unresolved_status,
                )
                for alt in state.alternatives
            ],
            comparison=None,
            group_budget=group_budget,
            family_track_eligible=family_track_eligible,
        )

    alt_pairs: list[tuple[Scenario, EligibilityResult]] = []
    alt_meta: list[tuple[str, str | None]] = []  # (choice, error_code)
    for alt in state.alternatives:
        if alt.choice == "waiver":
            if occupation is None:
                # NOT_IN_TABLE: no occupation row at all, so not even a
                # best-effort scenario can be built (no maintenance amount).
                alt_meta.append((alt.choice, "PROFILE_INCONSISTENT"))
                continue
            amount = Decimal(occupation.maintenance_amount or 0)
            # DATA-08: no maintenance amount means "waiver not applicable", not ₪0.
            label = (
                f"ויתור - אחזקת רכב {to_display(amount):,} ₪"
                if occupation.maintenance_amount is not None
                else WAIVER_NOT_APPLICABLE_LABEL
            )
            scenario: Scenario = WaiverScenario(label=label, maintenance=amount)
            eligibility_result: EligibilityResult = (
                Ineligible(reason=PROFILE_INCONSISTENT_REASON)
                if blocked_by_consistency
                else elig.check_waiver(occupation)
            )
        else:
            car = _catalogue_car(alt.choice, app_data.catalogue)
            if car is None:
                raise unprocessable(
                    "UNKNOWN_CATALOGUE_CAR", f"רכב {alt.choice} אינו בקטלוג", carId=alt.choice
                )
            is_family = alt.choice in rules.familyTrack.cars
            if blocked_by_consistency:
                # BR-13: withhold every eligibility verdict (group-based or
                # not) while a stated group/occupation conflict is unresolved.
                eligibility_result = Ineligible(reason=PROFILE_INCONSISTENT_REASON)
            elif is_family:
                eligibility_result = elig.check_family_track(
                    employee_profile.children_up_to_max_age, rules
                )
            else:
                eligibility_result = elig.check_car_choice(
                    employee_profile.group, car.group, rules, company_cost=car.company_cost
                )

            participation = alt.participation_override
            source = "rep_answer" if participation is not None else "catalogue_default"
            if participation is None:
                participation = Decimal(car.employee_participation_default)
            scenario = _resolved_catalogue_scenario(
                car, participation=participation, participation_source=source, app_data=app_data
            )

        alt_meta.append((alt.choice, None))
        alt_pairs.append((scenario, eligibility_result))

    comparison_result = compare(employee_profile, today_scenario, alt_pairs, rules)

    alternatives: list[AlternativeOutcome] = []
    result_index = 0
    for choice, error_code in alt_meta:
        if error_code is not None:
            alternatives.append(
                AlternativeOutcome(
                    choice=choice,
                    label=None,
                    eligible=None,
                    reason=PROFILE_INCONSISTENT_REASON,
                    net_display=None,
                    diff_display=None,
                    explanation=None,
                    status=unresolved_status,
                )
            )
            continue
        alt_scenario = alt_pairs[result_index][0]
        alt_result: AlternativeResult = comparison_result.alternatives[result_index]
        result_index += 1
        facts = _scenario_facts(alt_scenario, eligible_drive_codes)
        eligible = isinstance(alt_result.eligibility, Eligible)
        withheld_status: AlternativeStatus | None = None
        if blocked_by_consistency:
            withheld_status = unresolved_status
        elif eligible and choice in pending_choices:
            withheld_status = "pending_rep"

        if withheld_status is not None:
            alternatives.append(
                AlternativeOutcome(
                    choice=choice,
                    label=alt_result.label,
                    eligible=None if blocked_by_consistency else eligible,
                    reason=alt_result.eligibility.reason,
                    net_display=None,
                    diff_display=None,
                    explanation=None,
                    status=withheld_status,
                    facts=facts,
                )
            )
            continue
        alternatives.append(
            AlternativeOutcome(
                choice=choice,
                label=alt_result.label,
                eligible=eligible,
                reason=alt_result.eligibility.reason,
                net_display=alt_result.net_display,
                diff_display=alt_result.diff_display,
                explanation=alt_result.explanation,
                status="ok" if eligible else "ineligible",
                facts=facts,
                breakdown=alt_result.breakdown,
            )
        )

    return ComputeResult(
        missing=[],
        profile_consistency=consistency,
        profile_consistency_table_group=table_group,
        today_net_display=comparison_result.today_net_display,
        alternatives=alternatives,
        comparison=comparison_result,
        today_facts=_scenario_facts(today_scenario, eligible_drive_codes),
        group_budget=group_budget,
        family_track_eligible=family_track_eligible,
    )
