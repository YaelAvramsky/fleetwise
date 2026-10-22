"""The intake dialogue of the SPEC script, and what the server does when the
model does not follow it. The scripted provider plays a well-behaved model;
``FaultInjectingProvider`` queues the exact calls a misbehaving one would make
(picking cars itself, assuming today's car, inventing an amount), and every
one must be refused by the tools, not merely discouraged by the prompt."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent.llm_factory import set_llm_provider_override
from app.agent.llm_port import LLMResponse, ToolCall
from app.agent.orchestrator import GUARD_FALLBACK_TEXT
from tests.api.faults import FaultInjectingProvider

pytestmark = pytest.mark.postgres

NOA_PROFILE = (
    "קבוצה ג, מנהל/ת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, "
    "קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 2 ילדים"
)
NOA_TODAY = "היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300"
ELECTRIC_IN_GROUP_C_OR_LOWER = ["BYD DOLPHIN", "MG4", "KONA EV", "ATTO 3", "EV3"]


@pytest.fixture
def provider(client: TestClient) -> Iterator[FaultInjectingProvider]:
    fake = FaultInjectingProvider(client.app.state.data)  # type: ignore[attr-defined]
    set_llm_provider_override(fake)
    yield fake
    set_llm_provider_override(None)


def _create(client: TestClient) -> str:
    response = client.post("/api/conversations")
    assert response.status_code == 201
    return str(response.json()["id"])


def _send(client: TestClient, conv_id: str, text: str) -> dict[str, Any]:
    response = client.post(f"/api/conversations/{conv_id}/messages", json={"text": text})
    assert response.status_code == 200, response.json()
    body: dict[str, Any] = response.json()
    return body


def _last_reply(body: dict[str, Any]) -> str:
    texts = [
        m["content"]["text"]
        for m in body["messages"]
        if m["role"] == "assistant" and "text" in m["content"]
    ]
    return str(texts[-1])


def _tool_results(body: dict[str, Any], tool: str) -> list[dict[str, Any]]:
    return [
        m["content"]["result"]
        for m in body["messages"]
        if m["role"] == "tool" and m["content"]["tool"] == tool
    ]


def _call(name: str, **arguments: object) -> LLMResponse:
    return LLMResponse(tool_call=ToolCall(id=f"bad-{name}", name=name, arguments=arguments))


# ---------------------------------------------------------------------------
# The SPEC script, played by the default (scripted) provider
# ---------------------------------------------------------------------------


def test_spec_script_a_kind_of_car_gets_the_catalogue_and_a_question(client: TestClient) -> None:
    """SPEC script: "electric" names no car. The bot first asks for what is
    missing, then - with the current-car question - shows the electric cars
    of the employee's group and lower, and waits for the employee's choice."""
    conv_id = _create(client)

    opening = _send(client, conv_id, "אני שוקל לעבור לרכב חשמלי. כמה זה ישנה לי בנטו?")
    assert opening["alternatives"] == []
    assert _tool_results(opening, "list_catalogue") == []  # the group is not known yet
    assert "?" in _last_reply(opening)

    listed = _send(client, conv_id, NOA_PROFILE)
    [listing] = _tool_results(listed, "list_catalogue")
    assert [car["modelName"] for car in listing["cars"]] == ELECTRIC_IN_GROUP_C_OR_LOWER
    reply = _last_reply(listed)
    assert "מה הרכב שלך היום (תוצר, דגם, שנת רישום)" in reply
    for model in ELECTRIC_IN_GROUP_C_OR_LOWER:
        assert model in reply
    assert "איזה מהם לבדוק" in reply
    assert listed["alternatives"] == []  # nothing chosen for the employee

    today = _send(client, conv_id, NOA_TODAY)
    assert today["today"]["netDisplay"] == 11032
    assert today["alternatives"] == []

    chosen = _send(client, conv_id, "מעניין אותי ATTO 3")
    assert chosen["alternatives"] == [{"choice": "CAR-10", "participationOverride": None}]
    (alt,) = chosen["alternativeResults"]
    assert (alt["netDisplay"], alt["diffDisplay"]) == (11693, 661)


def test_family_track_request_lists_the_family_cars_instead_of_picking_one(
    client: TestClient,
) -> None:
    conv_id = _create(client)
    _send(
        client,
        conv_id,
        "קבוצה ב, נציג/ת מכירות שטח, בסיס 9800, עמלות 2400, בונוס 0, פנסיה 6%, "
        "קרן השתלמות 0%, 2.25 נקודות זיכוי, 5 ילדים",
    )
    _send(client, conv_id, "היום יש לי NIRO, שנת 2025, השתתפות 250")

    body = _send(client, conv_id, "מה עם מסלול ברוכת ילדים?")

    [listing] = _tool_results(body, "list_catalogue")
    assert {"CARNIVAL", "SANTA FE"} <= {car["modelName"] for car in listing["cars"]}
    assert body["alternatives"] == []
    reply = _last_reply(body)
    assert "CARNIVAL" in reply and "SANTA FE" in reply
    assert "NIRO" not in reply  # a family-track question lists the family-track cars


# ---------------------------------------------------------------------------
# A model that picks cars itself
# ---------------------------------------------------------------------------


def test_a_model_choosing_cars_for_the_employee_is_refused(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    """The known bug: "electric" only, and the model compared ATTO 3 and EV3
    on its own. The tool refuses; nothing reaches the comparison."""
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE)
    _send(client, conv_id, NOA_TODAY)
    provider.queue = [
        _call("compare", choices=["CAR-10", "CAR-11"]),
        LLMResponse(text="איזה רכב חשמלי מעניין אותך?"),
    ]

    body = _send(client, conv_id, "אני שוקל לעבור לרכב חשמלי")

    [refused] = _tool_results(body, "compare")[-1:]
    assert refused["error"] == "NOT_CHOSEN_BY_EMPLOYEE"
    assert refused["notChosen"] == ["CAR-10", "CAR-11"]
    assert body["alternatives"] == []
    assert body["alternativeResults"] == []

    chosen = _send(client, conv_id, "מעניין אותי EV3")  # the scripted model again
    assert chosen["alternatives"] == [{"choice": "CAR-11", "participationOverride": None}]


def test_one_car_the_employee_did_not_name_refuses_the_whole_comparison(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE)
    _send(client, conv_id, NOA_TODAY)
    provider.queue = [
        _call("compare", choices=["CAR-10", "CAR-14"]),
        LLMResponse(text="רק רגע."),
    ]

    body = _send(client, conv_id, "מעניין אותי ATTO 3")

    assert _tool_results(body, "compare")[-1]["notChosen"] == ["CAR-14"]
    assert body["alternatives"] == []


def test_a_blocked_eligibility_check_cannot_slip_in_an_unnamed_car(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    """``check_eligibility`` keeps an asked-about car for later while BR-13
    blocks the verdict - only if the employee named it."""
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE.replace("קבוצה ג", "קבוצה א"))
    provider.queue = [_call("check_eligibility", choice="CAR-11"), LLMResponse(text="?")]

    body = _send(client, conv_id, "אני שוקל לעבור לרכב חשמלי")

    assert _tool_results(body, "check_eligibility")[-1]["eligible"] is None
    assert body["alternatives"] == []


# ---------------------------------------------------------------------------
# A model that skips the current-car question
# ---------------------------------------------------------------------------


def test_a_model_assuming_todays_car_is_refused(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE)
    provider.queue = [
        _call(
            "set_current_situation", kind="catalogue_car", carId="CAR-09", confirmedRegYear="2025"
        ),
        LLMResponse(text="?"),
    ]

    body = _send(client, conv_id, "מעניין אותי ATTO 3")

    assert _tool_results(body, "set_current_situation")[-1]["error"] == "NOT_STATED_BY_EMPLOYEE"
    assert body["current"] is None
    assert "current_situation" in body["missingFields"]


def test_a_registration_year_the_employee_never_gave_is_refused(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE)
    provider.queue = [
        _call(
            "set_current_situation", kind="catalogue_car", carId="CAR-09", confirmedRegYear="2025"
        ),
        LLMResponse(text="באיזו שנה הרכב נרשם?"),
    ]

    body = _send(client, conv_id, "היום יש לי COROLLA CROSS, השתתפות 300")

    assert _tool_results(body, "set_current_situation")[-1]["error"] == "NOT_STATED_BY_EMPLOYEE"
    assert body["current"] is None


def test_no_car_is_set_only_when_the_employee_says_so(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE)
    provider.queue = [_call("set_current_situation", kind="no_car"), LLMResponse(text="?")]
    assumed = _send(client, conv_id, "מעניין אותי ATTO 3")
    assert _tool_results(assumed, "set_current_situation")[-1]["error"] == "NOT_STATED_BY_EMPLOYEE"
    assert assumed["current"] is None

    provider.queue = [_call("set_current_situation", kind="no_car"), LLMResponse(text="תודה.")]
    stated = _send(client, conv_id, "אין לי רכב חברה כרגע")
    assert stated["current"] == {"kind": "no_car"}


def test_a_vehicle_key_no_search_returned_is_refused(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE)
    provider.queue = [
        _call(
            "set_current_situation",
            kind="resolved_vehicle",
            regYear="2025",
            vehicleTypeCode="1",
            manufacturerCode="00588",
            modelCode="00446",
        ),
        LLMResponse(text="?"),
    ]

    body = _send(client, conv_id, "יש לי מאזדה משנת 2025")

    assert _tool_results(body, "set_current_situation")[-1]["error"] == "VEHICLE_NOT_RESOLVED"
    assert body["current"] is None


def test_comparing_before_todays_car_is_known_produces_no_numbers(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    """Skipping the question cannot produce a comparison: the engine has no
    today, and a net the model writes anyway is stopped by the guard."""
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE)
    invented = "היום נטו 11,032 ₪, ועם ATTO 3 נטו 11,693 ₪"
    provider.queue = [
        _call("compare", choices=["CAR-10"]),
        LLMResponse(text=invented),
        LLMResponse(text=invented),
    ]

    body = _send(client, conv_id, "מעניין אותי ATTO 3")

    assert "current_situation" in body["missingFields"]
    assert body["today"] is None
    assert _last_reply(body) == GUARD_FALLBACK_TEXT


# ---------------------------------------------------------------------------
# A model that invents a participation amount
# ---------------------------------------------------------------------------


def test_an_invented_participation_is_refused_and_never_shown(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE)
    claim = "רשמתי השתתפות של 300 ₪ ברכב הנוכחי."
    provider.queue = [
        _call(
            "set_current_situation",
            kind="catalogue_car",
            carId="CAR-09",
            confirmedRegYear="2025",
            participation=300,
        ),
        LLMResponse(text=claim),
        LLMResponse(text=claim),
    ]

    body = _send(client, conv_id, "היום יש לי COROLLA CROSS, שנת 2025")

    assert _tool_results(body, "set_current_situation")[-1]["error"] == "UNGROUNDED_AMOUNT"
    assert body["current"] is None
    assert _last_reply(body) == GUARD_FALLBACK_TEXT


# ---------------------------------------------------------------------------
# Found by the live-LLM runs
# ---------------------------------------------------------------------------


def test_none_in_words_is_a_zero_the_employee_stated(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    """Live run: "אין עמלות ואין בונוס" - the model sent 0 and the tool refused
    it as ungrounded, so no conversation could ever be computed; its reply
    "confirm 0 ₪" was then stopped by the guard."""
    conv_id = _create(client)
    reply = "רשמתי עמלות 0 ₪ ובונוס 0 ₪. מה הרכב שלך היום?"
    provider.queue = [
        _call(
            "update_profile",
            group="ג",
            occupation="מנהלת מוצר",
            base_salary=18500,
            commissions=0,
            bonus=0,
            pension_rate_percent=6,
            study_fund_rate_percent=2.5,
            credit_points=2.75,
        ),
        LLMResponse(text=reply),
    ]

    body = _send(
        client,
        conv_id,
        "קבוצה ג, מנהלת מוצר, שכר בסיס 18500, אין עמלות ואין בונוס, פנסיה 6%, "
        "קרן השתלמות 2.5%, 2.75 נקודות זיכוי",
    )

    assert _tool_results(body, "update_profile")[-1]["rejected"] == []
    assert (body["profile"]["commissions"], body["profile"]["bonus"]) == ("0", "0")
    assert _last_reply(body) == reply


def test_a_zero_never_stated_is_still_refused(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    conv_id = _create(client)
    provider.queue = [_call("update_profile", commissions=0), LLMResponse(text="?")]
    body = _send(client, conv_id, "קבוצה ג, יש לי עמלות משתנות")
    assert _tool_results(body, "update_profile")[-1]["rejected"] == ["commissions"]


def test_a_search_for_a_catalogue_car_points_at_the_catalogue_car(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    """Live run: the model searched the CSV for "COROLLA CROSS 2025", got 30
    trims and asked for a model code (or escalated) - for a catalogue car.
    The CSV verdict stays honest (ambiguous); the result now names the
    catalogue car, and saving its key keeps the catalogue facts."""
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE)
    provider.queue = [
        _call("resolve_current_vehicle", commercialName="COROLLA CROSS", regYear="2025"),
        _call(
            "set_current_situation",
            kind="resolved_vehicle",
            regYear="2025",
            vehicleTypeCode="1",
            manufacturerCode="00413",
            modelCode="00296",
            participation=300,
        ),
        LLMResponse(text="תודה."),
    ]

    body = _send(client, conv_id, "היום יש לי COROLLA CROSS משנת 2025, ההשתתפות שלי 300")

    searched = _tool_results(body, "resolve_current_vehicle")[-1]
    assert searched["status"] == "ambiguous"
    assert searched["catalogueMatch"]["carId"] == "CAR-09"
    assert body["current"]["kind"] == "catalogue_car"
    assert body["current"]["carId"] == "CAR-09"
    assert body["today"]["netDisplay"] == 11032
    assert body["today"]["facts"]["monthlyCost"] == 4300  # cost vs budget kept


def test_a_catalogue_hint_never_saves_a_car_by_itself(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    """The employee says the car is not the catalogue one: the hint is only
    information - with no set_current_situation, nothing is saved."""
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE)
    provider.queue = [
        _call("resolve_current_vehicle", commercialName="MAZDA 3", regYear="2025"),
        LLMResponse(text="יש כמה גרסאות - מה מחיר המחירון?"),
    ]

    body = _send(client, conv_id, "הרכב שלי לא מהקטלוג, MAZDA 3 משנת 2025")

    searched = _tool_results(body, "resolve_current_vehicle")[-1]
    assert searched["status"] == "ambiguous"
    assert searched["catalogueMatch"]["carId"] == "CAR-13"
    assert body["current"] is None


def test_a_car_named_with_a_description_is_compared_not_listed(client: TestClient) -> None:
    """User's live run: "BYD Atto 3 החשמלי" names ATTO 3 - "החשמלי" only
    describes it. The default bot compares it at once."""
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE)
    _send(client, conv_id, NOA_TODAY)

    body = _send(client, conv_id, "BYD Atto 3 החשמלי")

    assert _tool_results(body, "list_catalogue") == []
    assert body["alternatives"] == [{"choice": "CAR-10", "participationOverride": None}]
    (alt,) = body["alternativeResults"]
    assert (alt["netDisplay"], alt["diffDisplay"]) == (11693, 661)


def test_a_model_that_lists_instead_of_comparing_is_told_the_car_is_chosen(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    """The live model's exact call on that turn. The listing now tells it the
    employee already chose ATTO 3, and compare with it is accepted."""
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE)
    _send(client, conv_id, NOA_TODAY)
    provider.queue = [
        _call("list_catalogue", maxGroup="ג", electricOnly=True),
        _call("compare", choices=["CAR-10"]),
        LLMResponse(text="הנה ההשוואה."),
    ]

    body = _send(client, conv_id, "BYD Atto 3 החשמלי")

    listing = _tool_results(body, "list_catalogue")[-1]
    assert listing["alreadyChosen"] == [{"id": "CAR-10", "modelName": "ATTO 3"}]
    assert body["alternativeResults"][0]["netDisplay"] == 11693
