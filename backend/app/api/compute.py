"""Bridges persisted ``ConversationState`` to the pure domain engine
(Phase 3). This is the only place in the API layer that calls
``domain.comparison.compare`` - everything the employee/rep screens display
comes from here, never from hand-built numbers (SEC-07/AGENT-04 in spirit,
even before the agent itself exists).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.api.errors import unprocessable
from app.api.state_schemas import (
    ConversationState,
    CurrentCatalogueCar,
    CurrentNoCar,
    CurrentResolvedVehicle,
    CurrentSituation,
    CurrentWaiver,
)
from app.app_data import AppData
from app.data.catalogue import CatalogueCar
from app.data.occupations import Occupation
from app.data.vehicle_resolution import resolve_from_catalogue
from app.data.vou_csv import VehicleNotFound
from app.domain import eligibility as elig
from app.domain.comparison import AlternativeResult, ComparisonResult, compare
from app.domain.eligibility import EligibilityResult, Eligible, Ineligible, ProfileConsistency
from app.domain.missing import EmployeeProfileDraft, missing_fields
from app.domain.models import CarScenario, EmployeeProfile, NoCarScenario, Scenario, WaiverScenario
from app.domain.money import percent_to_decimal, to_display

PROFILE_INCONSISTENT_REASON = "הקבוצה שהוזנה אינה תואמת את טבלת העיסוקים - ממתין לאישור/תיקון"


@dataclass(frozen=True, slots=True)
class AlternativeOutcome:
    choice: str
    label: str | None
    eligible: bool | None
    reason: str | None
    net_display: int | None
    diff_display: int | None
    explanation: str | None


@dataclass(frozen=True, slots=True)
class ComputeResult:
    missing: list[str]
    profile_consistency: ProfileConsistency
    profile_consistency_table_group: str | None
    today_net_display: int | None
    alternatives: list[AlternativeOutcome]
    comparison: ComparisonResult | None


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
            participation_source="employee",
            app_data=app_data,
        )

    if isinstance(current, CurrentResolvedVehicle):
        rules = app_data.rules
        try:
            row = app_data.vou_index.get(
                str(rules.valueOfUse.taxYear),
                current.reg_year,
                current.vehicle_type_code,
                current.manufacturer_code,
                current.model_code,
            )
        except VehicleNotFound as exc:
            raise unprocessable(
                "VEHICLE_NOT_FOUND",
                "המפתח שסופק אינו קיים במאגר שווי השימוש של רשות המסים",
                key=list(exc.key),
            ) from exc
        if current.participation is None:
            return None
        return CarScenario(
            label=f"{row.commercial_name} ({row.reg_year})",
            value_of_use=Decimal(row.value_of_use),
            drive_code=row.drive_code,
            participation=current.participation,
            participation_source="employee",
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


def _family_track_in_scope(state: ConversationState, rules_family_cars: list[str]) -> bool:
    if isinstance(state.current, CurrentCatalogueCar) and state.current.car_id in rules_family_cars:
        return True
    return any(alt.choice in rules_family_cars for alt in state.alternatives)


def compute(state: ConversationState, app_data: AppData) -> ComputeResult:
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

    occupation = _occupation_by_name(profile.occupation, app_data.occupations)
    consistency, table_occupation = elig.check_profile_consistency(
        profile.group, profile.occupation, app_data.occupations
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
            profile_consistency_table_group=(
                table_occupation.group if table_occupation is not None else None
            ),
            today_net_display=None,
            alternatives=[],
            comparison=None,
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
            scenario: Scenario = WaiverScenario(
                label=f"ויתור - אחזקת רכב {to_display(amount):,} ₪", maintenance=amount
            )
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
                eligibility_result = elig.check_car_choice(employee_profile.group, car.group, rules)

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
                    reason=error_code,
                    net_display=None,
                    diff_display=None,
                    explanation=None,
                )
            )
            continue
        alt_result: AlternativeResult = comparison_result.alternatives[result_index]
        result_index += 1
        alternatives.append(
            AlternativeOutcome(
                choice=choice,
                label=alt_result.label,
                eligible=isinstance(alt_result.eligibility, Eligible),
                reason=alt_result.eligibility.reason,
                net_display=alt_result.net_display,
                diff_display=alt_result.diff_display,
                explanation=alt_result.explanation,
            )
        )

    return ComputeResult(
        missing=[],
        profile_consistency=consistency,
        profile_consistency_table_group=(
            table_occupation.group if table_occupation is not None else None
        ),
        today_net_display=comparison_result.today_net_display,
        alternatives=alternatives,
        comparison=comparison_result,
    )
