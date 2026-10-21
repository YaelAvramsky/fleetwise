"""The real agent loop (POST /messages -> orchestrator -> tools -> guard)
driven through ``OpenAICompatibleProvider`` against a mocked vendor
(PLAN.md Phase 11a, LLM-03/04/05/08). Proves a Gemini/OpenRouter/Groq-shaped
model gets the same deterministic E-001 numbers as the scripted provider,
and that SEC-07 and SEC-06 still hold. No network: ``httpx.MockTransport``.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent.llm_factory import set_llm_provider_override
from app.agent.orchestrator import GUARD_FALLBACK_TEXT, LLM_UNAVAILABLE_TEXT
from app.agent.providers.openai_compatible import OpenAICompatibleProvider

pytestmark = pytest.mark.postgres

E001_MESSAGE = (
    "קבוצה ג, מנהל/ת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, קרן השתלמות 2.5%, "
    "2.75 נקודות זיכוי, 2 ילדים. היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300. "
    "מה ישתנה בנטו עם ATTO 3?"
)
SIGNATURE = {"google": {"thought_signature": "opaque-sig=="}}


def _tool_call_reply(call_id: str, name: str, arguments: dict[str, Any]) -> httpx.Response:
    call = {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments, ensure_ascii=False)},
        "extra_content": SIGNATURE,
    }
    message = {"role": "assistant", "content": None, "tool_calls": [call]}
    return httpx.Response(200, json={"choices": [{"message": message}]})


def _text_reply(text: str) -> httpx.Response:
    message = {"role": "assistant", "content": text}
    return httpx.Response(200, json={"choices": [{"message": message}]})


def _e001_tool_calls() -> list[httpx.Response]:
    return [
        _tool_call_reply(
            "c1",
            "update_profile",
            {
                "group": "ג",
                "occupation": "מנהל/ת מוצר",
                "base_salary": 18500,
                "commissions": 0,
                "bonus": 0,
                "pension_rate_percent": 6,
                "study_fund_rate_percent": 2.5,
                "credit_points": 2.75,
                "children_up_to_max_age": 2,
            },
        ),
        _tool_call_reply(
            "c2",
            "set_current_situation",
            {
                "kind": "catalogue_car",
                "carId": "CAR-09",
                "confirmedRegYear": "2025",
                "participation": 300,
            },
        ),
        _tool_call_reply("c3", "compare", {"choices": ["CAR-10"]}),
    ]


class _FakeVendor:
    def __init__(self, *responses: httpx.Response) -> None:
        self._queue = list(responses)
        self.bodies: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        return self._queue.pop(0)


@pytest.fixture
def use_vendor() -> Iterator[Any]:
    def install(*responses: httpx.Response) -> _FakeVendor:
        vendor = _FakeVendor(*responses)
        set_llm_provider_override(
            OpenAICompatibleProvider(
                name="gemini",
                base_url="https://llm.example.test/v1/",
                api_key="test-key-not-real",
                model="test-model",
                timeout_seconds=5.0,
                max_tokens=1024,
                transport=httpx.MockTransport(vendor),
                sleep=lambda _seconds: None,
            )
        )
        return vendor

    yield install
    set_llm_provider_override(None)


def _send(client: TestClient, text: str) -> dict[str, Any]:
    conv_id = client.post("/api/conversations").json()["id"]
    response = client.post(f"/api/conversations/{conv_id}/messages", json={"text": text})
    assert response.status_code == 200, response.json()
    return response.json()  # type: ignore[no-any-return]


def _last_assistant_text(body: dict[str, Any]) -> str:
    texts = [
        m["content"]["text"]
        for m in body["messages"]
        if m["role"] == "assistant" and "text" in m["content"]
    ]
    return texts[-1]  # type: ignore[no-any-return]


def test_e001_through_an_openai_compatible_vendor(client: TestClient, use_vendor: Any) -> None:
    answer = "היום הנטו שלך 11,032 ₪, ועם ATTO 3 הוא יהיה 11,693 ₪ (הפרש +661 ₪)."
    vendor = use_vendor(*_e001_tool_calls(), _text_reply(answer))

    body = _send(client, E001_MESSAGE)

    assert body["today"]["netDisplay"] == 11032
    alt = next(a for a in body["alternativeResults"] if a["choice"] == "CAR-10")
    assert alt["eligible"] is True
    assert alt["netDisplay"] == 11693
    assert alt["diffDisplay"] == 661
    assert _last_assistant_text(body) == answer

    tool_rows = [m for m in body["messages"] if m["role"] == "tool"]
    assert [row["content"]["tool"] for row in tool_rows] == [
        "update_profile",
        "set_current_situation",
        "compare",
    ]

    assert len(vendor.bodies) == 4
    last_request = vendor.bodies[-1]["messages"]
    assistant_calls = [m["tool_calls"][0] for m in last_request if m.get("tool_calls")]
    assert [c["function"]["name"] for c in assistant_calls] == [
        "update_profile",
        "set_current_situation",
        "compare",
    ]
    # LLM-04: each call's thought signature is echoed back within the turn.
    assert all(c["extra_content"] == SIGNATURE for c in assistant_calls)
    compare_result = next(
        m for m in last_request if m["role"] == "tool" and m["tool_call_id"] == "c3"
    )
    assert "11693" in compare_result["content"]


def test_fabricated_amount_from_vendor_is_replaced_by_the_template(
    client: TestClient, use_vendor: Any
) -> None:
    invented = "הנטו שלך עם ATTO 3 יהיה 11,100 ₪."
    vendor = use_vendor(*_e001_tool_calls(), _text_reply(invented), _text_reply(invented))

    body = _send(client, E001_MESSAGE)

    final_text = _last_assistant_text(body)
    assert final_text == GUARD_FALLBACK_TEXT
    assert "11,100" not in json.dumps(body, ensure_ascii=False)
    # SEC-07: one regeneration with a correction instruction, then the template.
    assert len(vendor.bodies) == 5
    assert vendor.bodies[-1]["messages"][-1]["content"].startswith("[מערכת:")
    # The deterministic comparison is unaffected by the rejected prose.
    alt = next(a for a in body["alternativeResults"] if a["choice"] == "CAR-10")
    assert alt["netDisplay"] == 11693


def test_vendor_outage_yields_the_hebrew_fallback_not_a_500(
    client: TestClient, use_vendor: Any
) -> None:
    vendor = use_vendor(httpx.Response(503), httpx.Response(503), httpx.Response(503))

    body = _send(client, E001_MESSAGE)

    assert _last_assistant_text(body) == LLM_UNAVAILABLE_TEXT
    assert len(vendor.bodies) == 3
    assert body["busy"] is False
