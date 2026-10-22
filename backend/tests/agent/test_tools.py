"""Agent tool handlers (AGENT-03). Each tool is exercised directly against a
``ToolContext`` built from the real data files - no LLM, no DB. ``compare``
is checked against the same golden reference the domain engine itself is
tested against (E-001), so a regression here would also break Phase 3's
gate, not just this one.
"""

from __future__ import annotations

from decimal import Decimal

from app.agent.tools import ToolContext, execute_tool, failed_vehicle_search_from_history
from app.api.state_schemas import (
    ConversationState,
    CurrentCatalogueCar,
    CurrentWaiver,
    ProfileState,
)
from app.app_data import AppData

E001_PROFILE = ProfileState(
    group="ג",
    occupation="מנהל/ת מוצר",
    base_salary=Decimal(18500),
    commissions=Decimal(0),
    bonus=Decimal(0),
    pension_rate_percent=Decimal(6),
    study_fund_rate_percent=Decimal("2.5"),
    credit_points=Decimal("2.75"),
    children_up_to_max_age=2,
)
E001_CURRENT = CurrentCatalogueCar(
    car_id="CAR-09", confirmed_reg_year="2025", participation=Decimal(300)
)


def _ctx(app_data: AppData, state: ConversationState, *, employee_text: str = "") -> ToolContext:
    return ToolContext(
        app_data=app_data, state=state, employee_text=employee_text, rep_contact=None
    )


# ---------------------------------------------------------------------------
# update_profile
# ---------------------------------------------------------------------------


def test_update_profile_stores_the_table_name_for_a_gender_form(app_data: AppData) -> None:
    profile = E001_PROFILE.model_copy(update={"occupation": None})
    ctx = _ctx(app_data, ConversationState(profile=profile))
    execute_tool("update_profile", {"occupation": "מנהלת מוצר"}, ctx)
    assert ctx.state.profile.occupation == "מנהל/ת מוצר"


def test_update_profile_keeps_an_unknown_occupation_as_typed(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState(profile=E001_PROFILE))
    execute_tool("update_profile", {"occupation": "מנהלת שיווק"}, ctx)
    assert ctx.state.profile.occupation == "מנהלת שיווק"  # BR-13 then asks, as before


def test_update_profile_accepts_a_grounded_value(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState(), employee_text="הבסיס שלי הוא 18500")
    result = execute_tool("update_profile", {"base_salary": 18500}, ctx)
    assert result.llm_view == {"updated": ["base_salary"], "rejected": []}
    assert ctx.state.profile.base_salary == Decimal("18500")


def test_update_profile_rejects_an_ungrounded_value(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState(), employee_text="אין נתוני שכר בהודעה הזו")
    result = execute_tool("update_profile", {"base_salary": 18500}, ctx)
    assert result.llm_view == {"updated": [], "rejected": ["base_salary"]}
    assert ctx.state.profile.base_salary is None


def test_update_profile_applies_grounded_and_rejects_ungrounded_in_one_call(
    app_data: AppData,
) -> None:
    ctx = _ctx(app_data, ConversationState(), employee_text="קבוצה ג, בסיס 18500")
    result = execute_tool(
        "update_profile", {"group": "ג", "base_salary": 18500, "bonus": 2000}, ctx
    )
    assert set(result.llm_view["updated"]) == {"group", "base_salary"}  # type: ignore[index]
    assert result.llm_view["rejected"] == ["bonus"]
    assert ctx.state.profile.group == "ג"
    assert ctx.state.profile.bonus is None


# ---------------------------------------------------------------------------
# set_current_situation
# ---------------------------------------------------------------------------


def test_set_current_situation_catalogue_car_happy_path(app_data: AppData) -> None:
    ctx = _ctx(
        app_data,
        ConversationState(profile=E001_PROFILE),
        employee_text="היום יש לי COROLLA CROSS משנת 2025, השתתפות 300",
    )
    result = execute_tool(
        "set_current_situation",
        {
            "kind": "catalogue_car",
            "carId": "CAR-09",
            "confirmedRegYear": "2025",
            "participation": 300,
        },
        ctx,
    )
    assert result.llm_view == {"status": "ok", "current": "catalogue_car"}
    assert isinstance(ctx.state.current, CurrentCatalogueCar)
    assert ctx.state.current.participation == Decimal("300")


def test_set_current_situation_rejects_reg_year_mismatch(app_data: AppData) -> None:
    ctx = _ctx(
        app_data,
        ConversationState(profile=E001_PROFILE),
        employee_text="היום יש לי COROLLA CROSS, שנת 2019",
    )
    result = execute_tool(
        "set_current_situation",
        {"kind": "catalogue_car", "carId": "CAR-09", "confirmedRegYear": "2019"},
        ctx,
    )
    assert result.llm_view["error"] == "REG_YEAR_MISMATCH"
    assert ctx.state.current is None


def test_set_current_situation_rejects_ungrounded_waiver_amount(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState(profile=E001_PROFILE), employee_text="אני בוויתור")
    result = execute_tool("set_current_situation", {"kind": "waiver", "maintenance": 1500}, ctx)
    assert result.llm_view["error"] == "UNGROUNDED_AMOUNT"
    assert ctx.state.current is None


def test_set_current_situation_waiver_with_grounded_amount(app_data: AppData) -> None:
    profile = E001_PROFILE.model_copy(update={"occupation": "מפתח/ת תוכנה", "group": "ב"})
    ctx = _ctx(app_data, ConversationState(profile=profile), employee_text="אחזקת רכב 1500")
    result = execute_tool("set_current_situation", {"kind": "waiver", "maintenance": 1500}, ctx)
    assert result.llm_view == {"status": "ok", "current": "waiver"}
    assert isinstance(ctx.state.current, CurrentWaiver)
    assert ctx.state.current.maintenance == Decimal("1500")


# ---------------------------------------------------------------------------
# resolve_current_vehicle
# ---------------------------------------------------------------------------


def test_resolve_current_vehicle_catalogue_pick(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState())
    result = execute_tool(
        "resolve_current_vehicle", {"carId": "CAR-09", "confirmedRegYear": "2025"}, ctx
    )
    assert result.llm_view["status"] == "resolved"
    assert ctx.blocked_evidence == {}


def test_resolve_current_vehicle_ambiguous_sets_blocked_evidence(app_data: AppData) -> None:
    """PLAN.md §4.1 evidence: 6 unrelated MAZDA 3 / 2025 rows exist, and
    without narrowing they do not all share value of use + drive code."""
    ctx = _ctx(app_data, ConversationState())
    result = execute_tool(
        "resolve_current_vehicle", {"commercialName": "MAZDA 3", "regYear": "2025"}, ctx
    )
    assert result.llm_view["status"] in ("ambiguous", "equivalent_candidates")
    if result.llm_view["status"] == "ambiguous":
        assert ctx.blocked_evidence.get("vehicle_identification") is True


def test_resolve_current_vehicle_not_found_sets_blocked_evidence(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState())
    result = execute_tool(
        "resolve_current_vehicle", {"commercialName": "NO-SUCH-MODEL-XYZ", "regYear": "2025"}, ctx
    )
    assert result.llm_view == {"status": "not_found"}
    assert ctx.blocked_evidence.get("vehicle_identification") is True


# ---------------------------------------------------------------------------
# list_catalogue
# ---------------------------------------------------------------------------


def test_list_catalogue_filters_by_group(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState(profile=ProfileState(group="א")))
    result = execute_tool("list_catalogue", {}, ctx)
    groups = {car["group"] for car in result.llm_view["cars"]}  # type: ignore[union-attr]
    assert groups == {"א"}


def test_list_catalogue_includes_family_cars_when_asked(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState(profile=ProfileState(group="ד")))
    result = execute_tool("list_catalogue", {"includeFamily": True}, ctx)
    ids = {car["id"] for car in result.llm_view["cars"]}  # type: ignore[union-attr]
    assert "CAR-19" in ids and "CAR-20" in ids


# ---------------------------------------------------------------------------
# check_eligibility
# ---------------------------------------------------------------------------


def test_check_eligibility_eligible_car(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState(profile=E001_PROFILE))
    result = execute_tool("check_eligibility", {"choice": "CAR-10"}, ctx)
    assert result.llm_view["eligible"] is True


def test_check_eligibility_ineligible_higher_group(app_data: AppData) -> None:
    # רכז/ת רכש is group א in the occupation table - no mismatch, so the
    # group-order check itself (not the BR-13 consistency gate) decides this.
    profile = E001_PROFILE.model_copy(update={"group": "א", "occupation": "רכז/ת רכש"})
    ctx = _ctx(app_data, ConversationState(profile=profile))
    result = execute_tool("check_eligibility", {"choice": "CAR-09"}, ctx)  # ג car, group א employee
    assert result.llm_view["eligible"] is False


def test_check_eligibility_waiver_refused_for_field_role(app_data: AppData) -> None:
    profile = E001_PROFILE.model_copy(update={"occupation": "נציג/ת מכירות שטח", "group": "ב"})
    ctx = _ctx(app_data, ConversationState(profile=profile))
    result = execute_tool("check_eligibility", {"choice": "waiver"}, ctx)
    assert result.llm_view["eligible"] is False
    assert "אין ויתור" in result.llm_view["reason"]  # type: ignore[arg-type]


def test_check_eligibility_sets_blocked_evidence_on_mismatch(app_data: AppData) -> None:
    profile = E001_PROFILE.model_copy(update={"group": "א"})  # table says ג for this occupation
    ctx = _ctx(app_data, ConversationState(profile=profile))
    execute_tool("check_eligibility", {"choice": "CAR-01"}, ctx)
    assert ctx.blocked_evidence.get("profile_consistency") is True


def test_a_blocked_eligibility_check_keeps_the_choice_for_the_comparison(
    app_data: AppData,
) -> None:
    # A live run: the employee named ATTO 3 while the group/occupation check was
    # blocked; after the rep resolved it, the table had no alternative at all.
    profile = E001_PROFILE.model_copy(update={"group": "א"})  # table says ג
    ctx = _ctx(app_data, ConversationState(profile=profile), employee_text="מעניין אותי ATTO 3")
    result = execute_tool("check_eligibility", {"choice": "CAR-10"}, ctx)
    assert result.llm_view["eligible"] is None
    assert [a.choice for a in ctx.state.alternatives] == ["CAR-10"]

    execute_tool("check_eligibility", {"choice": "CAR-10"}, ctx)
    execute_tool("check_eligibility", {"choice": "CAR-99"}, ctx)  # not in the catalogue
    assert [a.choice for a in ctx.state.alternatives] == ["CAR-10"]


def test_an_unknown_children_count_keeps_the_family_car_for_the_comparison(
    app_data: AppData,
) -> None:
    profile = E001_PROFILE.model_copy(update={"children_up_to_max_age": None})
    ctx = _ctx(app_data, ConversationState(profile=profile), employee_text="אולי CARNIVAL")
    result = execute_tool("check_eligibility", {"choice": "CAR-19"}, ctx)
    assert result.llm_view["error"] == "MISSING_CHILDREN_COUNT"
    assert [a.choice for a in ctx.state.alternatives] == ["CAR-19"]


def test_an_answered_eligibility_check_leaves_the_comparison_alone(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState(profile=E001_PROFILE))
    execute_tool("check_eligibility", {"choice": "CAR-10"}, ctx)
    execute_tool("check_eligibility", {"choice": "CAR-14"}, ctx)  # a ד car: ineligible
    assert ctx.state.alternatives == []


# ---------------------------------------------------------------------------
# compare
# ---------------------------------------------------------------------------


def test_compare_reproduces_e001_reference_numbers(app_data: AppData) -> None:
    ctx = _ctx(
        app_data,
        ConversationState(profile=E001_PROFILE, current=E001_CURRENT),
        employee_text="מעניין אותי ATTO 3",
    )
    result = execute_tool("compare", {"choices": ["CAR-10"]}, ctx)
    assert result.llm_view["todayNetDisplay"] == 11032
    alt = result.llm_view["alternatives"][0]  # type: ignore[index]
    assert alt["netDisplay"] == 11693
    assert alt["diffDisplay"] == 661


def test_compare_rejects_unknown_catalogue_car(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState(profile=E001_PROFILE, current=E001_CURRENT))
    result = execute_tool("compare", {"choices": ["CAR-99"]}, ctx)
    assert result.llm_view["error"] == "UNKNOWN_CATALOGUE_CAR"


# ---------------------------------------------------------------------------
# ask_representative
# ---------------------------------------------------------------------------


def test_ask_representative_rejects_unblocked_participation(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState(profile=E001_PROFILE, current=E001_CURRENT))
    result = execute_tool(
        "ask_representative",
        {
            "kind": "participation_amount",
            "target": {"scenario": "today", "field": "participation"},
        },
        ctx,
    )
    assert result.llm_view["error"] == "NOT_BLOCKED"
    assert ctx.pending_rep_questions == []


def test_ask_representative_accepts_missing_today_participation(app_data: AppData) -> None:
    current_without_participation = E001_CURRENT.model_copy(update={"participation": None})
    ctx = _ctx(
        app_data, ConversationState(profile=E001_PROFILE, current=current_without_participation)
    )
    result = execute_tool(
        "ask_representative",
        {
            "kind": "participation_amount",
            "target": {"scenario": "today", "field": "participation"},
        },
        ctx,
    )
    assert result.llm_view == {
        "status": "created",
        "kind": "participation_amount",
        "blocking": True,
    }
    assert len(ctx.pending_rep_questions) == 1


def test_ask_representative_rejects_vehicle_identification_without_evidence(
    app_data: AppData,
) -> None:
    ctx = _ctx(app_data, ConversationState(profile=E001_PROFILE), employee_text="x")
    result = execute_tool(
        "ask_representative",
        {"kind": "vehicle_identification", "target": {"scenario": "today", "field": "vehicle"}},
        ctx,
    )
    assert result.llm_view["error"] == "NOT_BLOCKED"


def test_ask_representative_requires_rep_contact_for_identifying_kinds(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState(profile=E001_PROFILE))
    ctx.blocked_evidence["vehicle_identification"] = True
    result = execute_tool(
        "ask_representative",
        {"kind": "vehicle_identification", "target": {"scenario": "today", "field": "vehicle"}},
        ctx,
    )
    assert result.llm_view["error"] == "MISSING_REP_CONTACT"


def test_ask_representative_free_text_always_allowed(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState())
    result = execute_tool("ask_representative", {"kind": "free_text", "note": "שאלה כללית"}, ctx)
    assert result.llm_view == {"status": "created", "kind": "free_text", "blocking": False}
    assert ctx.pending_rep_questions[0].kind == "free_text"
    assert ctx.pending_rep_questions[0].target is None


_TODAY_PARTICIPATION = {
    "kind": "participation_amount",
    "target": {"scenario": "today", "field": "participation"},
}


def _today_without_participation(app_data: AppData) -> ToolContext:
    current = E001_CURRENT.model_copy(update={"participation": None})
    return _ctx(app_data, ConversationState(profile=E001_PROFILE, current=current))


def test_ask_representative_never_sends_an_open_question_again(app_data: AppData) -> None:
    ctx = _today_without_participation(app_data)
    ctx.open_questions = [("participation_amount", "today")]
    result = execute_tool("ask_representative", _TODAY_PARTICIPATION, ctx)
    assert result.llm_view["error"] == "ALREADY_ASKED"
    assert ctx.pending_rep_questions == []


def test_ask_representative_sends_one_question_per_turn(app_data: AppData) -> None:
    ctx = _today_without_participation(app_data)
    first = execute_tool("ask_representative", _TODAY_PARTICIPATION, ctx)
    second = execute_tool("ask_representative", _TODAY_PARTICIPATION, ctx)
    assert (first.llm_view["status"], second.llm_view["error"]) == ("created", "ALREADY_ASKED")
    assert len(ctx.pending_rep_questions) == 1


def test_a_participation_question_is_per_scenario(app_data: AppData) -> None:
    ctx = _today_without_participation(app_data)
    ctx.open_questions = [("participation_amount", "alt:CAR-10")]  # another car is disputed
    result = execute_tool("ask_representative", _TODAY_PARTICIPATION, ctx)
    assert result.llm_view["status"] == "created"


def test_an_identifying_question_is_one_per_conversation(app_data: AppData) -> None:
    profile = E001_PROFILE.model_copy(update={"group": "א"})  # table says ג
    ctx = _ctx(app_data, ConversationState(profile=profile))
    ctx.rep_contact = {"employeeNumber": "100001"}
    ctx.open_questions = [("profile_consistency", "occupation_mismatch")]
    result = execute_tool(
        "ask_representative",
        {"kind": "profile_consistency", "target": {"scenario": "profile", "field": "group"}},
        ctx,
    )
    assert result.llm_view["error"] == "ALREADY_ASKED"


def test_execute_unknown_tool_returns_typed_error(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState())
    result = execute_tool("no_such_tool", {}, ctx)
    assert result.llm_view["error"] == "UNKNOWN_TOOL"


# ---------------------------------------------------------------------------
# Rep-question context (UIR-05) and the cross-turn vehicle blockage
# ---------------------------------------------------------------------------


def test_failed_search_from_history_survives_until_superseded() -> None:
    search = {
        "tool": "resolve_current_vehicle",
        "callId": "c1",
        "args": {"commercialName": "MAZDA", "regYear": "2025"},
    }
    failed = {"tool": "resolve_current_vehicle", "callId": "c1", "result": {"status": "ambiguous"}}
    records = [("assistant", search), ("tool", failed)]
    assert failed_vehicle_search_from_history(records) == {
        "commercialName": "MAZDA",
        "regYear": "2025",
    }

    set_ok = {"tool": "set_current_situation", "callId": "c2", "result": {"status": "ok"}}
    assert failed_vehicle_search_from_history([*records, ("tool", set_ok)]) is None

    resolved = {"tool": "resolve_current_vehicle", "callId": "c3", "result": {"status": "resolved"}}
    assert failed_vehicle_search_from_history([*records, ("tool", resolved)]) is None


def test_failed_catalogue_lookup_is_not_a_vehicle_blockage() -> None:
    call = {
        "tool": "resolve_current_vehicle",
        "callId": "c1",
        "args": {"carId": "CAR-09", "confirmedRegYear": "2019"},
    }
    result = {"tool": "resolve_current_vehicle", "callId": "c1", "result": {"status": "not_found"}}
    assert failed_vehicle_search_from_history([("assistant", call), ("tool", result)]) is None


def test_vehicle_question_context_lists_the_csv_candidates(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState(profile=E001_PROFILE))
    ctx.rep_contact = {"employeeNumber": "1"}
    execute_tool(
        "resolve_current_vehicle", {"commercialName": "NO-SUCH-MODEL-XYZ", "regYear": "2025"}, ctx
    )
    result = execute_tool(
        "ask_representative",
        {"kind": "vehicle_identification", "target": {"scenario": "today", "field": "vehicle"}},
        ctx,
    )
    assert result.llm_view["status"] == "created"
    context = ctx.pending_rep_questions[0].context
    assert context == {
        "scenario": "today",
        "statedName": "NO-SUCH-MODEL-XYZ",
        "statedRegYear": "2025",
        "candidateCount": 0,
        "candidates": [],
    }


def test_today_participation_context_names_the_car_and_group(app_data: AppData) -> None:
    state = ConversationState(
        profile=E001_PROFILE,
        current=CurrentCatalogueCar(car_id="CAR-09", confirmed_reg_year="2025"),
    )
    ctx = _ctx(app_data, state)
    execute_tool(
        "ask_representative",
        {"kind": "participation_amount", "target": {"scenario": "today", "field": "participation"}},
        ctx,
    )
    assert ctx.pending_rep_questions[0].context == {
        "scenario": "today",
        "carLabel": "COROLLA CROSS (2025)",
        "group": "ג",
    }


# ---------------------------------------------------------------------------
# Audit regressions
# ---------------------------------------------------------------------------


def test_update_profile_normalizes_a_spoken_group(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState())
    result = execute_tool("update_profile", {"group": "קבוצה ג'"}, ctx)
    assert result.llm_view == {"updated": ["group"], "rejected": []}
    assert ctx.state.profile.group == "ג"


def test_update_profile_refuses_a_group_outside_the_rules(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState())
    result = execute_tool("update_profile", {"group": "ה"}, ctx)
    assert result.llm_view == {"updated": [], "rejected": ["group"]}
    assert ctx.state.profile.group is None


def test_list_catalogue_never_lists_above_the_employee_group(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState(profile=E001_PROFILE))
    widened = execute_tool("list_catalogue", {"maxGroup": "ד"}, ctx)
    assert {c["group"] for c in widened.llm_view["cars"]} == {"א", "ב", "ג"}
    narrowed = execute_tool("list_catalogue", {"maxGroup": "א"}, ctx)
    assert {c["group"] for c in narrowed.llm_view["cars"]} == {"א"}


def test_compare_drops_a_repeated_choice(app_data: AppData) -> None:
    ctx = _ctx(
        app_data,
        ConversationState(profile=E001_PROFILE, current=E001_CURRENT),
        employee_text="מעניין אותי ATTO 3",
    )
    result = execute_tool("compare", {"choices": ["CAR-10", "CAR-10"]}, ctx)
    assert [a["choice"] for a in result.llm_view["alternatives"]] == ["CAR-10"]


def test_check_eligibility_accepts_a_rep_confirmed_group(app_data: AppData) -> None:
    confirmed = E001_PROFILE.model_copy(update={"group": "ב", "group_source": "rep_answer"})
    ctx = _ctx(app_data, ConversationState(profile=confirmed))
    result = execute_tool("check_eligibility", {"choice": "CAR-10"}, ctx)
    assert result.llm_view["eligible"] is False  # a verdict for group ב, not "no verdict"
    assert "profile_consistency" not in ctx.blocked_evidence


def test_compare_withholds_an_alternative_whose_rep_question_is_open(app_data: AppData) -> None:
    """BR-11: the model gets exactly what the screen shows - no net for a car
    whose participation is with the rep, so it cannot repeat one in chat."""
    ctx = _ctx(
        app_data,
        ConversationState(profile=E001_PROFILE, current=E001_CURRENT),
        employee_text="מעניין אותי ATTO 3 או EV3",
    )
    ctx.open_questions = [("participation_amount", "alt:CAR-10"), ("free_text", None)]
    result = execute_tool("compare", {"choices": ["CAR-10", "CAR-11"]}, ctx)
    atto, ev3 = result.llm_view["alternatives"]
    assert (atto["status"], atto["netDisplay"], atto["diffDisplay"]) == ("pending_rep", None, None)
    assert ev3["status"] == "ok"
    assert isinstance(ev3["netDisplay"], int)
    assert result.llm_view["todayNetDisplay"] == 11032

    ctx.open_questions = []
    (released,) = execute_tool("compare", {"choices": ["CAR-10"]}, ctx).llm_view["alternatives"]
    assert (released["status"], released["netDisplay"]) == ("ok", 11693)


def test_list_catalogue_electric_only_follows_the_csv_drive_code(app_data: AppData) -> None:
    """BR-06/07: electric means drive code 3 in the CSV - the plug-in SPORTAGE
    HEV (group ד) and the hybrids are never offered as "electric"."""
    group_d = E001_PROFILE.model_copy(update={"group": "ד"})
    ctx = _ctx(app_data, ConversationState(profile=group_d))
    cars = execute_tool("list_catalogue", {"electricOnly": True}, ctx).llm_view["cars"]
    assert [c["modelName"] for c in cars] == [
        "BYD DOLPHIN", "MG4", "KONA EV", "ATTO 3", "EV3", "MODEL 3", "SEAL",
    ]  # fmt: skip
    assert all(c["getsElectricBonus"] for c in cars)


def test_a_bare_no_answers_the_question_about_a_car_today(app_data: AppData) -> None:
    ctx = _ctx(app_data, ConversationState(profile=E001_PROFILE), employee_text="שלום\nלא")
    assert execute_tool("set_current_situation", {"kind": "no_car"}, ctx).llm_view == {
        "status": "ok",
        "current": "no_car",
    }


def test_list_catalogue_waits_for_the_group(app_data: AppData) -> None:
    """Live run: before the group was known the listing held every group,
    group ד included. The SPEC script asks the group first."""
    ctx = _ctx(app_data, ConversationState())
    result = execute_tool("list_catalogue", {"electricOnly": True}, ctx)
    assert result.llm_view["error"] == "MISSING_GROUP"
    assert "cars" not in result.llm_view


def test_list_catalogue_points_back_to_a_car_named_in_this_message(app_data: AppData) -> None:
    """User's live run: "BYD Atto 3 החשמלי" got the electric list and "which
    one?" - the car was already named, so the listing says so."""
    ctx = _ctx(app_data, ConversationState(profile=E001_PROFILE))
    ctx.latest_employee_text = "BYD Atto 3 החשמלי"
    named = execute_tool("list_catalogue", {"electricOnly": True}, ctx).llm_view
    assert named["alreadyChosen"] == [{"id": "CAR-10", "modelName": "ATTO 3"}]

    ctx.latest_employee_text = "אני שוקלת לעבור לרכב חשמלי"
    kind_only = execute_tool("list_catalogue", {"electricOnly": True}, ctx).llm_view
    assert "alreadyChosen" not in kind_only


def test_compare_accepts_a_catalogue_model_name_and_still_checks_the_choice(
    app_data: AppData,
) -> None:
    """Live runs: compare(["BYD Atto 3"]) failed as INVALID_ARGUMENTS and cost
    the model a catalogue lookup to find "CAR-10"."""
    ctx = _ctx(
        app_data,
        ConversationState(profile=E001_PROFILE, current=E001_CURRENT),
        employee_text="BYD Atto 3 החשמלי",
    )
    (alt,) = execute_tool("compare", {"choices": ["BYD Atto 3"]}, ctx).llm_view["alternatives"]
    assert (alt["choice"], alt["netDisplay"], alt["diffDisplay"]) == ("CAR-10", 11693, 661)

    unknown = execute_tool("compare", {"choices": ["TESLA ROADSTER"]}, ctx).llm_view
    assert unknown["error"] == "INVALID_ARGUMENTS"
    not_named = execute_tool("compare", {"choices": ["EV3"]}, ctx).llm_view
    assert not_named["error"] == "NOT_CHOSEN_BY_EMPLOYEE"
