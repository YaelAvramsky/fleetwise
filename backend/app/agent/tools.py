"""Agent tool definitions and handlers (AGENT-03). Every handler is a thin
wrapper around ``app/domain``, ``app/data`` and the existing ``app/api/
compute.py`` bridge - this module owns no business logic and computes no
number itself (AGENT-04). Results are already a compact "LLM view" (SEC-08(3)):
full breakdowns, audit rows and ``rep_contact`` are never built here.

``ask_representative`` is the one tool with a real precondition: PLAN.md §5.5
step 2 requires it to "accept only a kind and target that the deterministic
layer reported as blocked." ``ToolContext.blocked_evidence`` is the record of
what earlier tool calls actually found blocked; a call that does not match it
is rejected with ``NOT_BLOCKED`` so the model must correct itself rather than
escalate on a whim. A failed vehicle search is the one blockage that spans
turns (the employee is asked to narrow first, then escalates in a later
message), so the orchestrator seeds it from the persisted tool rows via
:func:`failed_vehicle_search_from_history`.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ValidationError

from app.agent.guard import check_numeric_grounding
from app.agent.llm_port import ToolSpec
from app.api.compute import compute, profile_consistency
from app.api.errors import ApiError
from app.api.state_schemas import (
    AlternativeChoice,
    ConversationState,
    CurrentCatalogueCar,
    CurrentNoCar,
    CurrentResolvedVehicle,
    CurrentWaiver,
    ProfileState,
    carry_current_sources,
    carry_profile_source,
)
from app.app_data import AppData
from app.data.catalogue import CatalogueCar, cars_named_in, filter_catalogue_by_group
from app.data.occupations import match_occupation_name
from app.data.vehicle_resolution import (
    AmbiguousVehicle,
    EquivalentCandidates,
    ResolvedVehicle,
    VehicleNotFoundResult,
    narrow_candidates,
    resolve_candidates,
    resolve_from_catalogue,
    search_vehicles,
)
from app.data.vou_csv import VehicleNotFound, VouRow
from app.domain import eligibility as elig
from app.domain.eligibility import Eligible, ProfileConsistency

logger = logging.getLogger(__name__)

# What a handler raises when the model sends arguments of the wrong shape or
# range (SEC-06): reported back as INVALID_ARGUMENTS so the model can correct
# itself, instead of failing the employee's request.
_MALFORMED_ARGUMENT_ERRORS = (
    ValidationError,
    ValueError,
    TypeError,
    KeyError,
    AttributeError,
    ArithmeticError,
)

# How many CSV rows a vehicle_identification question shows the rep; the rep
# screen can search the CSV for anything beyond that.
_MAX_REP_CANDIDATES = 25

_VEHICLE_SEARCH_ARGS = (
    "manufacturerText",
    "commercialName",
    "regYear",
    "typeCode",
    "modelDescription",
    "listPrice",
    "valueOfUse",
)

_PROFILE_NUMERIC_FIELDS = (
    "base_salary",
    "commissions",
    "bonus",
    "pension_rate_percent",
    "study_fund_rate_percent",
    "credit_points",
    "children_up_to_max_age",
)


@dataclass(slots=True)
class PendingRepQuestion:
    kind: str
    target: dict[str, Any] | None
    context: dict[str, Any]
    question_text: str


@dataclass(slots=True)
class ToolContext:
    """Mutable per-turn working state. ``state`` is reassigned (never mutated
    in place - the pydantic models are frozen-by-convention) as tools apply
    changes; the orchestrator persists the final value once the turn ends."""

    app_data: AppData
    state: ConversationState
    employee_text: str
    rep_contact: dict[str, Any] | None
    # This turn's own message, apart from the whole history in employee_text.
    latest_employee_text: str = ""
    blocked_evidence: dict[str, bool] = field(default_factory=dict)
    pending_rep_questions: list[PendingRepQuestion] = field(default_factory=list)
    last_vehicle_row: VouRow | None = None
    # The CSV-search arguments of the latest unresolved current-car search
    # (ambiguous/not_found); the vehicle_identification question re-runs it to
    # show the rep the candidate list (UIR-05).
    failed_vehicle_search: dict[str, Any] | None = None
    # (kind, target scenario) of the conversation's open rep questions, so the
    # same question is never sent twice.
    open_questions: list[tuple[str, str | None]] = field(default_factory=list)
    # CSV keys a resolve_current_vehicle search returned in this conversation:
    # the only keys set_current_situation accepts for a non-catalogue car.
    seen_vehicle_keys: set[tuple[str, ...]] = field(default_factory=set)


@dataclass(frozen=True, slots=True)
class ToolResult:
    llm_view: dict[str, Any]


def _reject(view: dict[str, Any]) -> ToolResult:
    return ToolResult(llm_view=view)


def _normalize_group(text: str) -> str:
    """"קבוצה ג'" or "ג׳" is the group "ג"; anything else stays as written and
    is refused unless it is a configured group."""
    group = text.strip().removeprefix("קבוצה").strip()
    return group.rstrip("׳'\"״ ").strip()


def _as_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


_KEY_ARGS = ("regYear", "vehicleTypeCode", "manufacturerCode", "modelCode")
_YEAR_PATTERN = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
# "אין לי רכב", "בלי רכב", "ללא רכב", "אני לא מקבל/ת רכב" - or a bare "לא"/"אין"
# as the latest message, answering the agent's own question about a car today.
_NO_CAR_PATTERN = re.compile(r"(?:אין|בלי|ללא|לא)(?:\s+\S+){0,2}\s+(?:רכב|מכונית)")
_BARE_NEGATIVE_PATTERN = re.compile(r"^\s*(?:לא|אין|אין לי)[\s.!,]*$")
_WAIVER_WORDS = ("ויתור", "לוותר", "אחזקה", "אחזקת")


def _not_stated(what: str) -> dict[str, Any]:
    return {
        "error": "NOT_STATED_BY_EMPLOYEE",
        "message": f"העובד/ת לא מסר/ה בשיחה {what} - יש לשאול, לא להניח",
    }


def _year_stated(year: str, employee_text: str) -> bool:
    return year in _YEAR_PATTERN.findall(employee_text)


def _no_car_stated(employee_text: str) -> bool:
    lines = [line for line in employee_text.splitlines() if line.strip()]
    return bool(_NO_CAR_PATTERN.search(employee_text)) or bool(
        lines and _BARE_NEGATIVE_PATTERN.match(lines[-1])
    )


def chosen_by_employee(choice: str, ctx: ToolContext) -> bool:
    """An alternative is the employee's choice when it is already in the
    saved comparison (picked on the screen, or accepted earlier in the chat)
    or the employee's own messages name it: a catalogue model name, or a
    waiver. A kind of car ("something electric") names no car - the agent
    has to show the matching cars and ask."""
    if any(a.choice == choice for a in ctx.state.alternatives):
        return True
    if choice == "waiver":
        return any(word in ctx.employee_text for word in _WAIVER_WORDS)
    named = cars_named_in(ctx.employee_text, ctx.app_data.catalogue)
    return any(car.id == choice for car in named)


# ---------------------------------------------------------------------------
# update_profile
# ---------------------------------------------------------------------------


def _handle_update_profile(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    updated: list[str] = []
    rejected: list[str] = []
    patch: dict[str, Any] = {}

    if args.get("group") is not None:
        group = _normalize_group(str(args["group"]))
        if group in ctx.app_data.rules.groupOrder:
            patch["group"] = group
            updated.append("group")
        else:
            rejected.append("group")
    if args.get("occupation") is not None:
        patch["occupation"] = str(args["occupation"])
        updated.append("occupation")
    if "occupation" in patch:
        # "מנהלת מוצר" is the table's "מנהל/ת מוצר": store the table's name, or
        # the consistency check (BR-13) reports it as not in the table.
        table_name = match_occupation_name(patch["occupation"], ctx.app_data.occupations)
        if table_name is not None:
            patch["occupation"] = table_name

    for field_name in _PROFILE_NUMERIC_FIELDS:
        if field_name not in args or args[field_name] is None:
            continue
        value = _as_decimal(args[field_name])
        if value is None:
            rejected.append(field_name)
            continue
        if not check_numeric_grounding(value, ctx.employee_text, field_name):
            rejected.append(field_name)
            continue
        patch[field_name] = value if field_name != "children_up_to_max_age" else int(value)
        updated.append(field_name)

    if patch:
        merged = ctx.state.profile.model_dump()
        merged.update(patch)
        new_profile = carry_profile_source(ctx.state.profile, ProfileState.model_validate(merged))
        ctx.state = ConversationState(
            profile=new_profile, current=ctx.state.current, alternatives=ctx.state.alternatives
        )

    return ToolResult(llm_view={"updated": updated, "rejected": rejected})


# ---------------------------------------------------------------------------
# set_current_situation
# ---------------------------------------------------------------------------


def _handle_set_current_situation(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    kind = args.get("kind")
    existing_participation = (
        ctx.state.current.participation
        if isinstance(ctx.state.current, CurrentCatalogueCar | CurrentResolvedVehicle)
        else None
    )

    participation = existing_participation
    if "participation" in args and args["participation"] is not None:
        value = _as_decimal(args["participation"])
        if value is None or not check_numeric_grounding(value, ctx.employee_text):
            return _reject(
                {
                    "error": "UNGROUNDED_AMOUNT",
                    "message": "סכום ההשתתפות לא הופיע בדברי העובד/ת - יש לשאול שוב",
                }
            )
        participation = value

    new_current: CurrentCatalogueCar | CurrentResolvedVehicle | CurrentWaiver | CurrentNoCar
    if kind == "catalogue_car":
        car_id = args.get("carId")
        confirmed_reg_year = args.get("confirmedRegYear")
        if not car_id or not confirmed_reg_year:
            return _reject({"error": "MISSING_FIELDS", "message": "carId ו-confirmedRegYear חובה"})
        named = {car.id for car in cars_named_in(ctx.employee_text, ctx.app_data.catalogue)}
        if str(car_id) not in named:
            return _reject(_not_stated("דגם הרכב הנוכחי"))
        if not _year_stated(str(confirmed_reg_year), ctx.employee_text):
            return _reject(_not_stated("שנת הרישום של הרכב הנוכחי"))
        new_current = CurrentCatalogueCar(
            car_id=str(car_id),
            confirmed_reg_year=str(confirmed_reg_year),
            participation=participation,
        )
    elif kind == "resolved_vehicle":
        for required in ("regYear", "vehicleTypeCode", "manufacturerCode", "modelCode"):
            if not args.get(required):
                return _reject({"error": "MISSING_FIELDS", "message": f"{required} חובה"})
        key = tuple(str(args[k]) for k in _KEY_ARGS)
        if key not in ctx.seen_vehicle_keys:
            return _reject(
                {
                    "error": "VEHICLE_NOT_RESOLVED",
                    "message": (
                        "המפתח לא הגיע מחיפוש resolve_current_vehicle בשיחה הזו - "
                        "יש לחפש את הרכב לפי מה שהעובד/ת מסר/ה"
                    ),
                }
            )
        if not _year_stated(str(args["regYear"]), ctx.employee_text):
            return _reject(_not_stated("שנת הרישום של הרכב הנוכחי"))
        catalogue_car = _catalogue_car_with_key(key, ctx.app_data)
        # The catalogue's own row keeps its company cost (cost vs budget) and
        # the family-track rule; a bare CSV key would lose both.
        new_current = (
            CurrentCatalogueCar(
                car_id=catalogue_car.id,
                confirmed_reg_year=catalogue_car.reg_year,
                participation=participation,
            )
            if catalogue_car is not None
            else CurrentResolvedVehicle(
                reg_year=str(args["regYear"]),
                vehicle_type_code=str(args["vehicleTypeCode"]),
                manufacturer_code=str(args["manufacturerCode"]),
                model_code=str(args["modelCode"]),
                participation=participation,
            )
        )
    elif kind == "waiver":
        maintenance = _as_decimal(args.get("maintenance"))
        if maintenance is None or not check_numeric_grounding(maintenance, ctx.employee_text):
            return _reject(
                {
                    "error": "UNGROUNDED_AMOUNT",
                    "message": "סכום האחזקה לא הופיע בדברי העובד/ת - יש לשאול שוב",
                }
            )
        new_current = CurrentWaiver(maintenance=maintenance)
    elif kind == "no_car":
        if not _no_car_stated(ctx.employee_text):
            return _reject(_not_stated("שאין לו/ה רכב היום"))
        new_current = CurrentNoCar()
    else:
        return _reject({"error": "UNKNOWN_KIND", "message": f"קינד לא מוכר: {kind}"})

    candidate_state = ConversationState(
        profile=ctx.state.profile,
        current=carry_current_sources(ctx.state.current, new_current),
        alternatives=ctx.state.alternatives,
    )
    try:
        compute(candidate_state, ctx.app_data)
    except ApiError as exc:
        return _reject({"error": exc.code, "message": exc.message})

    ctx.state = candidate_state
    _clear_vehicle_blockage(ctx)
    return ToolResult(llm_view={"status": "ok", "current": kind})


# ---------------------------------------------------------------------------
# resolve_current_vehicle
# ---------------------------------------------------------------------------

def _row_view(row: VouRow) -> dict[str, Any]:
    return {
        "regYear": row.reg_year,
        "vehicleTypeCode": row.vehicle_type_code,
        "manufacturerCode": row.manufacturer_code,
        "manufacturerName": row.manufacturer_name,
        "modelCode": row.model_code,
        "modelDescription": row.model_description,
        "commercialName": row.commercial_name,
        "driveCode": row.drive_code,
        "listPrice": row.list_price,
        "valueOfUse": row.value_of_use,
    }


def _search_args(args: dict[str, Any]) -> dict[str, Any]:
    return {k: args[k] for k in _VEHICLE_SEARCH_ARGS if args.get(k) is not None}


def _search_candidates(args: dict[str, Any], app_data: AppData) -> list[VouRow]:
    candidates = search_vehicles(
        app_data.vou_index,
        manufacturer_text=args.get("manufacturerText"),
        commercial_name=args.get("commercialName"),
        reg_year=args.get("regYear"),
        type_code=args.get("typeCode"),
    )
    return narrow_candidates(
        candidates,
        model_description=args.get("modelDescription"),
        list_price=args.get("listPrice"),
        value_of_use=args.get("valueOfUse"),
    )


def _mark_vehicle_unresolved(ctx: ToolContext, args: dict[str, Any]) -> None:
    ctx.blocked_evidence["vehicle_identification"] = True
    ctx.failed_vehicle_search = args


def _clear_vehicle_blockage(ctx: ToolContext) -> None:
    ctx.blocked_evidence.pop("vehicle_identification", None)
    ctx.failed_vehicle_search = None


def failed_vehicle_search_from_history(
    records: list[tuple[str, dict[str, Any]]],
) -> dict[str, Any] | None:
    """Replays persisted ``(role, content)`` message rows: the search
    arguments of the latest ``resolve_current_vehicle`` CSV search that came
    back ambiguous/not_found, unless a later resolution or current-situation
    write superseded it."""
    call_args: dict[str, dict[str, Any]] = {}
    failed: dict[str, Any] | None = None
    for role, content in records:
        tool = content.get("tool")
        if role == "assistant" and tool == "resolve_current_vehicle":
            call_args[str(content.get("callId"))] = dict(content.get("args") or {})
        elif role == "tool" and tool == "resolve_current_vehicle":
            result = content.get("result") or {}
            args = call_args.get(str(content.get("callId")), {})
            if result.get("status") in ("ambiguous", "not_found") and not args.get("carId"):
                failed = _search_args(args)
            elif result.get("status") in ("resolved", "equivalent_candidates"):
                failed = None
        elif (
            role == "tool"
            and tool == "set_current_situation"
            and (content.get("result") or {}).get("status") == "ok"
        ):
            failed = None
    return failed


def _handle_resolve_current_vehicle(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    result = _resolve_current_vehicle(args, ctx)
    if not args.get("carId"):
        match = _catalogue_match_view(args, ctx)
        if match is not None:
            result = ToolResult(llm_view={**result.llm_view, "catalogueMatch": match})
    ctx.seen_vehicle_keys |= _candidate_keys(result.llm_view)
    return result


def _catalogue_match_view(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any] | None:
    """A search that names a catalogue model with that car's registration year
    gets the catalogue car alongside the CSV verdict, which stays as it is:
    the employee (or the model, from what the employee said) confirms it
    through ``set_current_situation`` kind=catalogue_car. Nothing is picked
    here - the employee may have said the car is not the catalogue one."""
    car = _catalogue_car_searched_for(args, ctx)
    if car is None:
        return None
    rules = ctx.app_data.rules
    resolved = resolve_from_catalogue(
        car.id,
        car.reg_year,
        catalogue=ctx.app_data.catalogue,
        vou_index=ctx.app_data.vou_index,
        vehicle_type_code=rules.catalogue.vehicleTypeCode,
        tax_year=str(rules.valueOfUse.taxYear),
    )
    if resolved is None:
        return None
    return {
        "carId": car.id,
        **_row_view(resolved.row),
        "message": (
            "זה רכב מהקטלוג. אם זה הרכב של העובד/ת, לשמור עם set_current_situation "
            "kind=catalogue_car (carId ושנת הרישום) - אין צורך לצמצם בין הגרסאות במאגר"
        ),
    }


def _candidate_keys(view: dict[str, Any]) -> set[tuple[str, ...]]:
    candidates = view.get("candidates")
    if not isinstance(candidates, list):
        candidates = []
    match = view.get("catalogueMatch")
    if isinstance(match, dict):
        candidates = [*candidates, match]
    return {
        tuple(str(c[k]) for k in _KEY_ARGS)
        for c in candidates
        if isinstance(c, dict) and all(k in c for k in _KEY_ARGS)
    }


def vehicle_keys_from_history(records: list[tuple[str, dict[str, Any]]]) -> set[tuple[str, ...]]:
    """Replays persisted message rows: every CSV key an earlier
    ``resolve_current_vehicle`` call returned in this conversation."""
    keys: set[tuple[str, ...]] = set()
    for role, content in records:
        if role == "tool" and content.get("tool") == "resolve_current_vehicle":
            result = content.get("result")
            if isinstance(result, dict):
                keys |= _candidate_keys(result)
    return keys


def _catalogue_car_searched_for(args: dict[str, Any], ctx: ToolContext) -> CatalogueCar | None:
    """DATA-11 step 1 before step 2: a search that names exactly one catalogue
    model, with that car's registration year and no narrowing attribute,
    points at the catalogue car - the CSV alone returns every trim of the
    model (30 rows for "COROLLA CROSS 2025")."""
    if any(args.get(k) is not None for k in ("modelDescription", "listPrice", "valueOfUse")):
        return None
    searched = " ".join(str(args.get(k) or "") for k in ("commercialName", "manufacturerText"))
    named = cars_named_in(searched, ctx.app_data.catalogue)
    reg_year = str(args.get("regYear") or "")
    matches = [car for car in named if car.reg_year == reg_year]
    return matches[0] if len(named) == 1 and len(matches) == 1 else None


def _catalogue_car_with_key(key: tuple[str, ...], app_data: AppData) -> CatalogueCar | None:
    reg_year, type_code, manufacturer_code, model_code = key
    if type_code != app_data.rules.catalogue.vehicleTypeCode:
        return None
    return next(
        (
            car
            for car in app_data.catalogue
            if (car.reg_year, car.manufacturer_code, car.model_code)
            == (reg_year, manufacturer_code, model_code)
        ),
        None,
    )


def _resolve_current_vehicle(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    rules = ctx.app_data.rules
    tax_year = str(rules.valueOfUse.taxYear)

    car_id = args.get("carId")
    if car_id:
        confirmed_reg_year = str(args.get("confirmedRegYear") or "")
        resolved = resolve_from_catalogue(
            str(car_id),
            confirmed_reg_year,
            catalogue=ctx.app_data.catalogue,
            vou_index=ctx.app_data.vou_index,
            vehicle_type_code=rules.catalogue.vehicleTypeCode,
            tax_year=tax_year,
        )
        if resolved is None:
            return _reject(
                {
                    "status": "not_found",
                    "message": "המזהה או שנת הרישום לא תואמים לקטלוג - בדקו עם הקטלוג המלא",
                }
            )
        ctx.last_vehicle_row = resolved.row
        _clear_vehicle_blockage(ctx)
        return ToolResult(llm_view={"status": "resolved", "candidates": [_row_view(resolved.row)]})

    resolution = resolve_candidates(_search_candidates(args, ctx.app_data))

    if isinstance(resolution, ResolvedVehicle):
        ctx.last_vehicle_row = resolution.row
        _clear_vehicle_blockage(ctx)
        return ToolResult(
            llm_view={"status": "resolved", "candidates": [_row_view(resolution.row)]}
        )
    if isinstance(resolution, EquivalentCandidates):
        ctx.last_vehicle_row = resolution.candidates[0]
        _clear_vehicle_blockage(ctx)
        return ToolResult(
            llm_view={
                "status": "equivalent_candidates",
                "message": "כמה רשומות תואמות; החישוב זהה לכולן",
                "candidates": [_row_view(r) for r in resolution.candidates[:10]],
                "valueOfUse": resolution.value_of_use,
                "driveCode": resolution.drive_code,
            }
        )
    if isinstance(resolution, AmbiguousVehicle):
        _mark_vehicle_unresolved(ctx, _search_args(args))
        return ToolResult(
            llm_view={
                "status": "ambiguous",
                "candidateCount": len(resolution.candidates),
                "candidates": [_row_view(r) for r in resolution.candidates[:10]],
                "distinguishingAttributes": resolution.distinguishing_attributes,
            }
        )
    assert isinstance(resolution, VehicleNotFoundResult)
    _mark_vehicle_unresolved(ctx, _search_args(args))
    return ToolResult(llm_view={"status": "not_found"})


# ---------------------------------------------------------------------------
# list_catalogue
# ---------------------------------------------------------------------------


def _listing_max_group(requested: Any, own_group: str | None, group_order: list[str]) -> Any:
    """BR-02: the model may narrow the listing to a lower group, never widen it
    past the employee's own group."""
    if own_group not in group_order:
        return requested
    if requested in group_order and group_order.index(requested) <= group_order.index(own_group):
        return requested
    return own_group


def _is_electric(car: CatalogueCar, app_data: AppData) -> bool:
    """BR-06/07: the drive code in the CSV row - the same test the bonus uses -
    not the catalogue's drive text (a plug-in is not electric here)."""
    rules = app_data.rules
    row = app_data.vou_index.get(
        str(rules.valueOfUse.taxYear),
        car.reg_year,
        rules.catalogue.vehicleTypeCode,
        car.manufacturer_code,
        car.model_code,
    )
    return row.drive_code in rules.electric.eligibleDriveCodes


def _handle_list_catalogue(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    group_order = ctx.app_data.rules.groupOrder
    if ctx.state.profile.group not in group_order:
        # SPEC script: the group comes first, so the list is the employee's
        # own group and lower - never cars they cannot choose.
        return _reject(
            {
                "error": "MISSING_GROUP",
                "message": "קבוצת הזכאות עדיין לא ידועה - יש לשאול עליה לפני הצגת הקטלוג",
            }
        )
    max_group = _listing_max_group(args.get("maxGroup"), ctx.state.profile.group, group_order)
    include_family = bool(args.get("includeFamily", False))
    cars = filter_catalogue_by_group(
        ctx.app_data.catalogue,
        group_order,
        max_group=max_group,
        include_family=include_family,
        budgets=ctx.app_data.rules.budgets,
    )
    if args.get("electricOnly"):
        cars = [c for c in cars if _is_electric(c, ctx.app_data)]
    view: dict[str, Any] = {}
    named = cars_named_in(ctx.latest_employee_text, ctx.app_data.catalogue)
    if named:
        # Live run: "BYD Atto 3 החשמלי" got the electric list and "which one?"
        # instead of the comparison. A named car is the choice already.
        view["alreadyChosen"] = [{"id": c.id, "modelName": c.model_name} for c in named]
        view["message"] = (
            "העובד/ת כבר בחר/ה בהודעה הזו את הרכבים ב-alreadyChosen - יש להפעיל compare "
            "איתם עכשיו, בלי להציג רשימה ובלי לשאול שוב"
        )
    return ToolResult(
        llm_view={
            **view,
            "cars": [
                {
                    "id": c.id,
                    "group": c.group,
                    "manufacturerName": c.manufacturer_name,
                    "modelName": c.model_name,
                    "regYear": c.reg_year,
                    "drive": c.drive,
                    "companyCost": c.company_cost,
                    "employeeParticipationDefault": c.employee_participation_default,
                    "isFamilyCar": c.is_family_car,
                    "getsElectricBonus": _is_electric(c, ctx.app_data),
                }
                for c in cars
            ]
        }
    )


# ---------------------------------------------------------------------------
# check_eligibility
# ---------------------------------------------------------------------------


def _remember_alternative(ctx: ToolContext, choice: str) -> None:
    """A check that cannot answer yet (a group/occupation conflict, an unknown
    children count) keeps the asked-about choice in the comparison, so it is
    computed once the missing piece arrives - from the employee or the rep -
    without the employee having to name it again."""
    known = choice == "waiver" or any(car.id == choice for car in ctx.app_data.catalogue)
    if not known or not chosen_by_employee(choice, ctx):
        return
    if any(a.choice == choice for a in ctx.state.alternatives):
        return
    ctx.state = ConversationState(
        profile=ctx.state.profile,
        current=ctx.state.current,
        alternatives=[*ctx.state.alternatives, AlternativeChoice(choice=choice)],
    )


def _handle_check_eligibility(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    choice = str(args.get("choice", ""))
    profile = ctx.state.profile
    if profile.group is None:
        return _reject({"error": "MISSING_GROUP", "message": "קבוצת הזכאות עדיין לא ידועה"})

    consistency, _ = profile_consistency(profile, ctx.app_data)
    if consistency in (ProfileConsistency.MISMATCH, ProfileConsistency.NOT_IN_TABLE):
        ctx.blocked_evidence["profile_consistency"] = True
        _remember_alternative(ctx, choice)
        return ToolResult(
            llm_view={
                "choice": choice,
                "eligible": None,
                "reason": "הקבוצה שהוזנה אינה תואמת את טבלת העיסוקים - יש לאשר או לתקן מול העובד/ת",
            }
        )

    if choice == "waiver":
        occupation = next(
            (o for o in ctx.app_data.occupations if o.name == profile.occupation), None
        )
        if occupation is None:
            return _reject({"error": "UNKNOWN_OCCUPATION", "message": "העיסוק אינו מוכר"})
        result = elig.check_waiver(occupation)
        return ToolResult(
            llm_view={
                "choice": choice,
                "eligible": isinstance(result, Eligible),
                "reason": result.reason,
            }
        )

    car = next((c for c in ctx.app_data.catalogue if c.id == choice), None)
    if car is None:
        return _reject({"error": "UNKNOWN_CATALOGUE_CAR", "message": f"רכב {choice} אינו בקטלוג"})
    if car.is_family_car:
        if profile.children_up_to_max_age is None:
            _remember_alternative(ctx, choice)
            return _reject(
                {"error": "MISSING_CHILDREN_COUNT", "message": "מספר הילדים עדיין לא ידוע"}
            )
        result = elig.check_family_track(profile.children_up_to_max_age, ctx.app_data.rules)
    else:
        result = elig.check_car_choice(
            profile.group, car.group, ctx.app_data.rules, company_cost=car.company_cost
        )
    return ToolResult(
        llm_view={
            "choice": choice,
            "eligible": isinstance(result, Eligible),
            "reason": result.reason,
        }
    )


# ---------------------------------------------------------------------------
# compare
# ---------------------------------------------------------------------------


class _CompareArgs(BaseModel):
    choices: list[str]


def _catalogue_id_for(choice: str, ctx: ToolContext) -> str:
    """Live runs: models pass the model name ("BYD Atto 3") instead of the id,
    got INVALID_ARGUMENTS and spent a catalogue lookup finding "CAR-10". A name
    that matches exactly one catalogue car is that car's id; anything else is
    left as given, for AlternativeChoice to accept or refuse."""
    if choice == "waiver" or any(car.id == choice for car in ctx.app_data.catalogue):
        return choice
    named = cars_named_in(choice, ctx.app_data.catalogue)
    return named[0].id if len(named) == 1 else choice


def _withheld_by_open_questions(ctx: ToolContext) -> tuple[frozenset[str], bool]:
    """BR-11/BR-13, as on the screen (``compute_with_open_questions``): an
    alternative with an open blocking question - or every verdict while a
    group conflict is with the rep - is withheld from the model too, so it
    can never state a net the screen does not show."""
    blocking = [
        (kind, scenario)
        for kind, scenario in ctx.open_questions
        + [(q.kind, (q.target or {}).get("scenario")) for q in ctx.pending_rep_questions]
        if kind != "free_text"
    ]
    pending = frozenset(
        scenario.removeprefix("alt:")
        for _, scenario in blocking
        if isinstance(scenario, str) and scenario.startswith("alt:")
    )
    return pending, any(kind == "profile_consistency" for kind, _ in blocking)


def _handle_compare(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    raw_choices = [
        _catalogue_id_for(choice, ctx)
        for choice in _CompareArgs.model_validate({"choices": args.get("choices") or []}).choices
    ]
    # A participation the rep answered for a car stays with that car when the
    # model re-compares it; the model cannot set an override itself.
    overrides = {a.choice: a.participation_override for a in ctx.state.alternatives}
    alternatives = [
        AlternativeChoice(choice=c, participation_override=overrides.get(c))
        for c in dict.fromkeys(str(c) for c in raw_choices)
    ]
    catalogue_ids = {car.id for car in ctx.app_data.catalogue}
    not_chosen = [
        a.choice
        for a in alternatives
        if (a.choice == "waiver" or a.choice in catalogue_ids)
        and not chosen_by_employee(a.choice, ctx)
    ]
    if not_chosen:
        # SPEC script: the employee chooses, never the model. Nothing is
        # saved; the agent has to show the matching cars and ask.
        return _reject(
            {
                "error": "NOT_CHOSEN_BY_EMPLOYEE",
                "notChosen": not_chosen,
                "message": (
                    "העובד/ת לא בחר/ה את החלופות האלה בשיחה. יש להציג את הרכבים המתאימים "
                    "(list_catalogue) ולשאול איזה מהם לבדוק. compare מקבל רק רכב שהעובד/ת "
                    "כתב/ה את שם הדגם שלו, או waiver אם ביקש/ה ויתור"
                ),
            }
        )
    candidate_state = ConversationState(
        profile=ctx.state.profile, current=ctx.state.current, alternatives=alternatives
    )
    pending_choices, profile_escalated = _withheld_by_open_questions(ctx)
    try:
        result = compute(
            candidate_state,
            ctx.app_data,
            pending_choices=pending_choices,
            profile_escalated=profile_escalated,
        )
    except ApiError as exc:
        return _reject({"error": exc.code, "message": exc.message})

    ctx.state = candidate_state
    if result.profile_consistency in (ProfileConsistency.MISMATCH, ProfileConsistency.NOT_IN_TABLE):
        ctx.blocked_evidence["profile_consistency"] = True

    return ToolResult(
        llm_view={
            "missingFields": result.missing,
            "profileConsistency": result.profile_consistency.value,
            "todayNetDisplay": result.today_net_display,
            "alternatives": [
                {
                    "choice": a.choice,
                    "label": a.label,
                    "status": a.status,
                    "eligible": a.eligible,
                    "reason": a.reason,
                    "netDisplay": a.net_display,
                    "diffDisplay": a.diff_display,
                    "explanation": a.explanation,
                }
                for a in result.alternatives
            ],
        }
    )


# ---------------------------------------------------------------------------
# ask_representative
# ---------------------------------------------------------------------------

_IDENTIFYING_KINDS = ("profile_consistency", "vehicle_identification")


def _catalogue_label(car_id: str, app_data: AppData) -> str | None:
    car = next((c for c in app_data.catalogue if c.id == car_id), None)
    return f"{car.model_name} ({car.reg_year})" if car is not None else None


def _current_car_label(ctx: ToolContext) -> str | None:
    current = ctx.state.current
    if isinstance(current, CurrentCatalogueCar):
        return _catalogue_label(current.car_id, ctx.app_data)
    if isinstance(current, CurrentResolvedVehicle):
        try:
            row = ctx.app_data.vou_index.get(
                str(ctx.app_data.rules.valueOfUse.taxYear),
                current.reg_year,
                current.vehicle_type_code,
                current.manufacturer_code,
                current.model_code,
            )
        except VehicleNotFound:
            return None
        return f"{row.commercial_name} ({row.reg_year})"
    return None


def _vehicle_question_context(ctx: ToolContext) -> dict[str, Any]:
    """UIR-05 allow-list for vehicle_identification: what the employee said
    (make/model text and year) plus the CSV candidates it matched."""
    search = ctx.failed_vehicle_search or {}
    candidates = _search_candidates(search, ctx.app_data) if search else []
    return {
        "scenario": "today",
        "statedName": search.get("commercialName") or search.get("manufacturerText"),
        "statedRegYear": search.get("regYear"),
        "candidateCount": len(candidates),
        "candidates": [_row_view(r) for r in candidates[:_MAX_REP_CANDIDATES]],
    }


def _already_asked(ctx: ToolContext, kind: str, scenario: object) -> bool:
    """An identifying question is one per conversation; a participation
    question is one per scenario (two disputed cars are two questions)."""
    asked = ctx.open_questions + [
        (q.kind, (q.target or {}).get("scenario")) for q in ctx.pending_rep_questions
    ]
    if kind in _IDENTIFYING_KINDS:
        return any(open_kind == kind for open_kind, _ in asked)
    return (kind, scenario) in asked


def _handle_ask_representative(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    kind = str(args.get("kind", ""))
    target = args.get("target")
    note = args.get("note")

    if kind == "free_text":
        if not note:
            return _reject({"error": "MISSING_NOTE", "message": "free_text חייב note"})
        ctx.pending_rep_questions.append(
            PendingRepQuestion(kind=kind, target=None, context={}, question_text=str(note))
        )
        return ToolResult(llm_view={"status": "created", "kind": kind, "blocking": False})

    if not isinstance(target, dict) or "scenario" not in target or "field" not in target:
        return _reject({"error": "INVALID_TARGET", "message": "target.scenario/target.field חובה"})

    blocked = False
    context: dict[str, Any] = {}
    question_text = ""

    if kind == "participation_amount":
        scenario = target.get("scenario")
        if scenario == "today":
            result = compute(ctx.state, ctx.app_data)
            blocked = "current_participation" in result.missing
            context = {
                "scenario": "today",
                "carLabel": _current_car_label(ctx),
                "group": ctx.state.profile.group,
            }
            question_text = "חסרה השתתפות העובד/ת ברכב הנוכחי"
        elif isinstance(scenario, str) and scenario.startswith("alt:"):
            choice = scenario.removeprefix("alt:")
            blocked = any(a.choice == choice for a in ctx.state.alternatives)
            # The rep sees the car's name, never the internal CAR-xx id; the
            # id stays in the question's target and the context's scenario.
            car_label = _catalogue_label(choice, ctx.app_data) or "החלופה"
            context = {
                "scenario": scenario,
                "carLabel": car_label,
                "group": ctx.state.profile.group,
            }
            question_text = f"העובד/ת מערער/ת על סכום ההשתתפות עבור {car_label}"
        if not blocked:
            return _reject(
                {"error": "NOT_BLOCKED", "message": "ההשתתפות אינה חסרה ואינה שנויה במחלוקת"}
            )

    elif kind == "vehicle_identification":
        blocked = ctx.blocked_evidence.get("vehicle_identification", False)
        if not blocked:
            return _reject(
                {"error": "NOT_BLOCKED", "message": "לא בוצע ניסיון זיהוי רכב שנכשל בשיחה הזו"}
            )
        context = _vehicle_question_context(ctx)
        question_text = "זיהוי רכב לא הושלם - נדרש אימות נציג"

    elif kind == "profile_consistency":
        result = compute(ctx.state, ctx.app_data)
        blocked = result.profile_consistency in (
            ProfileConsistency.MISMATCH,
            ProfileConsistency.NOT_IN_TABLE,
        )
        if not blocked:
            return _reject({"error": "NOT_BLOCKED", "message": "אין אי-התאמה בין קבוצה לעיסוק"})
        context = {
            "statedGroup": ctx.state.profile.group,
            "statedOccupation": ctx.state.profile.occupation,
            "tableGroup": result.profile_consistency_table_group,
        }
        question_text = "העובד/ת שמר/ה על קבוצה שאינה תואמת את טבלת העיסוקים"

    else:
        return _reject({"error": "UNKNOWN_KIND", "message": f"סוג שאלה לא מוכר: {kind}"})

    if _already_asked(ctx, kind, target.get("scenario")):
        return _reject(
            {
                "error": "ALREADY_ASKED",
                "message": "השאלה הזו כבר נשלחה לנציג/ה וממתינה לתשובה - אין לשלוח אותה שוב",
            }
        )

    if kind in _IDENTIFYING_KINDS and not ctx.rep_contact:
        return _reject(
            {
                "error": "MISSING_REP_CONTACT",
                "message": "חסר מספר עובד/ת לזיהוי מול הנציג - יש לבקש מהעובד/ת למלא אותו",
            }
        )

    ctx.pending_rep_questions.append(
        PendingRepQuestion(kind=kind, target=target, context=context, question_text=question_text)
    )
    return ToolResult(llm_view={"status": "created", "kind": kind, "blocking": True})


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

_HANDLERS: dict[str, Any] = {
    "update_profile": _handle_update_profile,
    "set_current_situation": _handle_set_current_situation,
    "resolve_current_vehicle": _handle_resolve_current_vehicle,
    "list_catalogue": _handle_list_catalogue,
    "check_eligibility": _handle_check_eligibility,
    "compare": _handle_compare,
    "ask_representative": _handle_ask_representative,
}

TOOL_SPECS: list[ToolSpec] = [
    ToolSpec(
        name="update_profile",
        description=(
            "Save salary/profile fields the employee just stated (group, occupation, base_salary, "
            "commissions, bonus, pension_rate_percent, study_fund_rate_percent, credit_points, "
            "children_up_to_max_age). Only values literally present in the employee's own message "
            "are accepted - a value you infer or round yourself is rejected."
        ),
        parameters={
            "type": "object",
            "properties": {
                "group": {"type": "string"},
                "occupation": {"type": "string"},
                "base_salary": {"type": "number"},
                "commissions": {"type": "number"},
                "bonus": {"type": "number"},
                "pension_rate_percent": {"type": "number"},
                "study_fund_rate_percent": {"type": "number"},
                "credit_points": {"type": "number"},
                "children_up_to_max_age": {"type": "integer"},
            },
        },
    ),
    ToolSpec(
        name="set_current_situation",
        description=(
            "Set the employee's current car/waiver/no-car situation once known. kind is one of "
            "catalogue_car (carId, confirmedRegYear), resolved_vehicle (regYear, vehicleTypeCode, "
            "manufacturerCode, modelCode - from resolve_current_vehicle), waiver (maintenance), "
            "or no_car. participation is optional (the employee's own stated amount)."
        ),
        parameters={
            "type": "object",
            "properties": {
                "kind": {
                    "type": "string",
                    "enum": ["catalogue_car", "resolved_vehicle", "waiver", "no_car"],
                },
                "carId": {"type": "string"},
                "confirmedRegYear": {"type": "string"},
                "regYear": {"type": "string"},
                "vehicleTypeCode": {"type": "string"},
                "manufacturerCode": {"type": "string"},
                "modelCode": {"type": "string"},
                "maintenance": {"type": "number"},
                "participation": {"type": "number"},
            },
            "required": ["kind"],
        },
    ),
    ToolSpec(
        name="resolve_current_vehicle",
        description=(
            "Identify a non-catalogue current car from the Tax Authority database (DATA-11). Pass "
            "carId+confirmedRegYear for a catalogue pick, or manufacturerText/commercialName/"
            "regYear/typeCode to search, optionally narrowed by modelDescription/listPrice/"
            "valueOfUse. Returns status resolved/equivalent_candidates/ambiguous/not_found."
        ),
        parameters={
            "type": "object",
            "properties": {
                "carId": {"type": "string"},
                "confirmedRegYear": {"type": "string"},
                "manufacturerText": {"type": "string"},
                "commercialName": {"type": "string"},
                "regYear": {"type": "string"},
                "typeCode": {"type": "string"},
                "modelDescription": {"type": "string"},
                "listPrice": {"type": "integer"},
                "valueOfUse": {"type": "integer"},
            },
        },
    ),
    ToolSpec(
        name="list_catalogue",
        description=(
            "List catalogue cars available to the employee (own group or lower; "
            "family cars if includeFamily; only cars that get the electric bonus if "
            "electricOnly). Show the list and let the employee choose."
        ),
        parameters={
            "type": "object",
            "properties": {
                "maxGroup": {"type": "string"},
                "includeFamily": {"type": "boolean"},
                "electricOnly": {"type": "boolean"},
            },
        },
    ),
    ToolSpec(
        name="check_eligibility",
        description=(
            "Check whether a single catalogue car id or 'waiver' is eligible for the employee, "
            "before adding it to compare."
        ),
        parameters={
            "type": "object",
            "properties": {"choice": {"type": "string"}},
            "required": ["choice"],
        },
    ),
    ToolSpec(
        name="compare",
        description=(
            "Compute the full comparison (today vs. the given alternatives). choices is a list "
            "of catalogue CAR-xx ids (or catalogue model names) or 'waiver', and only ones the "
            "employee chose in this "
            "conversation - never pick cars for them; if they named only a kind (electric, "
            "family track), show the matching list_catalogue cars and ask. A car the employee "
            "did not name by its model name is refused with NOT_CHOSEN_BY_EMPLOYEE. An empty "
            "list computes today and reports the missing fields."
        ),
        parameters={
            "type": "object",
            "properties": {
                "choices": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["choices"],
        },
    ),
    ToolSpec(
        name="ask_representative",
        description=(
            "Escalate to the human representative. kind is participation_amount, "
            "vehicle_identification, profile_consistency or free_text. For the first three, target "
            "must reference a scenario this conversation already found blocked (a missing/disputed "
            "participation, a failed vehicle resolution, or a kept group/occupation mismatch) - "
            "calling this speculatively is rejected. free_text needs only note."
        ),
        parameters={
            "type": "object",
            "properties": {
                "kind": {
                    "type": "string",
                    "enum": [
                        "participation_amount",
                        "vehicle_identification",
                        "profile_consistency",
                        "free_text",
                    ],
                },
                "target": {
                    "type": "object",
                    "properties": {"scenario": {"type": "string"}, "field": {"type": "string"}},
                },
                "note": {"type": "string"},
            },
            "required": ["kind"],
        },
    ),
]


def _invalid_fields(exc: Exception) -> list[str]:
    if not isinstance(exc, ValidationError):
        return []
    return sorted({".".join(str(part) for part in error["loc"]) for error in exc.errors()})


def execute_tool(name: str, arguments: dict[str, Any], ctx: ToolContext) -> ToolResult:
    handler = _HANDLERS.get(name)
    if handler is None:
        logger.warning("agent_tool_rejected error=UNKNOWN_TOOL")
        return _reject({"error": "UNKNOWN_TOOL", "message": f"כלי לא מוכר: {name}"})
    try:
        return handler(arguments, ctx)  # type: ignore[no-any-return]
    except ApiError as exc:
        return _reject({"error": exc.code, "message": exc.message})
    except _MALFORMED_ARGUMENT_ERRORS as exc:
        logger.warning(
            "agent_tool_rejected tool=%s error=INVALID_ARGUMENTS cause=%s",
            name,
            type(exc).__name__,
            exc_info=True,
        )
        return _reject(
            {
                "error": "INVALID_ARGUMENTS",
                "message": (
                    "הארגומנטים לכלי אינם תקינים - יש לתקן לפי הגדרת הכלי או לשאול את העובד/ת"
                ),
                "fields": _invalid_fields(exc),
            }
        )
