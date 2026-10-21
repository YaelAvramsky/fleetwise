"""AGENT-12: employee-turn latency through the real app and the configured LLM
provider, reported as p50 / p95 / max (reported, not gated: AGENT-12 is H).

Run from the repo root, so `.env` is read as the dev server reads it, with the
database up (`docker compose up -d db`):

    $env:PYTHONPATH = "backend"
    .\\backend\\.venv\\Scripts\\python.exe -m tests.perf.latency
    .\\backend\\.venv\\Scripts\\python.exe -m tests.perf.latency --provider scripted
    .\\backend\\.venv\\Scripts\\python.exe -m tests.perf.latency --employees E-001 --pause-seconds 8

Each turn goes through ``POST /api/conversations/{id}/messages`` in-process, so a
figure is the whole server-side turn: database, every LLM call and tool, guard.
The conversations are the six fictional sample employees; with a live provider
their text is sent to that vendor (SEC-08). The probe uses its own database
(``fleetwise_latency``), emptied first, and never prints a key.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import asdict, dataclass
from time import perf_counter, sleep
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from fastapi.testclient import TestClient

from app.agent.llm_factory import set_llm_provider_override
from app.agent.orchestrator import (
    GUARD_FALLBACK_TEXT,
    LLM_UNAVAILABLE_TEXT,
    STEP_CAP_FALLBACK_TEXT,
    TURN_BUDGET_FALLBACK_TEXT,
)
from app.main import create_app
from app.settings import settings
from tests.e2e.server import reset_database

LATENCY_DATABASE_NAME = "fleetwise_latency"
# PLAN.md §3.4 AGENT-12: p95 per turn under 15 s with the live provider.
TARGET_P95_SECONDS = 15.0

_FALLBACKS = {
    LLM_UNAVAILABLE_TEXT: "fallback:llm_unavailable",
    GUARD_FALLBACK_TEXT: "fallback:guard",
    TURN_BUDGET_FALLBACK_TEXT: "fallback:time_budget",
    STEP_CAP_FALLBACK_TEXT: "fallback:step_cap",
}


@dataclass(frozen=True, slots=True)
class Script:
    messages: tuple[str, ...]
    choice: str
    expected_net: int


SCRIPTS: dict[str, Script] = {
    "E-001": Script(
        (
            "קבוצה ג, מנהל/ת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, "
            "קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 2 ילדים",
            "היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300",
            "מעניין אותי ATTO 3, מה ישתנה בנטו?",
        ),
        "CAR-10",
        11693,
    ),
    "E-002": Script(
        (
            "קבוצה ב, נציג/ת מכירות שטח, בסיס 9800, עמלות 2400, בונוס 0, פנסיה 6%, "
            "קרן השתלמות 0%, 2.25 נקודות זיכוי, 5 ילדים",
            "היום יש לי NIRO, שנת 2025, השתתפות 250",
            "אני רוצה לבדוק CARNIVAL במסלול ברוכת ילדים",
        ),
        "CAR-19",
        5078,
    ),
    "E-003": Script(
        (
            "קבוצה ב, מפתח/ת תוכנה, בסיס 21000, עמלות 0, בונוס 0, פנסיה 6.5%, "
            "קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 0 ילדים",
            "היום אני בויתור, אחזקת רכב 1500",
            "מעניין אותי MG4 החשמלי",
        ),
        "CAR-06",
        13109,
    ),
    "E-004": Script(
        (
            "קבוצה ג, מנהל/ת אזור מכירות, בסיס 16000, עמלות 3000, בונוס 0, פנסיה 6%, "
            "קרן השתלמות 2.5%, 2.25 נקודות זיכוי, 3 ילדים",
            "היום יש לי TUCSON, שנת 2025, השתתפות 400",
            "מעניין אותי EV3 החשמלי",
        ),
        "CAR-11",
        11900,
    ),
    "E-005": Script(
        (
            "קבוצה ג, מנהל/ת פיתוח, בסיס 27000, עמלות 0, בונוס 0, פנסיה 7%, "
            "קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 1 ילדים",
            "היום יש לי MAZDA 3, שנת 2025, השתתפות 350",
            "אני רוצה לוותר על הרכב ולקבל אחזקה",
        ),
        "waiver",
        17806,
    ),
    "E-006": Script(
        (
            "קבוצה ד, מנהל/ת מחלקה, בסיס 32000, עמלות 0, בונוס 2000, פנסיה 6%, "
            "קרן השתלמות 2.5%, 2.25 נקודות זיכוי, 4 ילדים",
            "היום יש לי OCTAVIA, שנת 2025, השתתפות 500",
            "מעניין אותי MODEL 3 של טסלה",
        ),
        "CAR-14",
        17794,
    ),
}


@dataclass(frozen=True, slots=True)
class TurnSample:
    employee: str
    turn: int
    seconds: float
    status: int
    outcome: str


@dataclass(frozen=True, slots=True)
class Report:
    provider: str
    model: str | None
    turns: int
    p50_seconds: float
    p95_seconds: float
    max_seconds: float
    # A fallback (outage, quota) is usually fast, so it is reported apart:
    # the reply-only figures are the latency of turns that actually answered.
    reply_turns: int
    reply_p95_seconds: float | None
    reply_max_seconds: float | None
    fallback_turns: int
    reference_nets_reached: dict[str, bool]
    target_p95_seconds: float
    samples: list[TurnSample]


def percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile: the smallest sample at or above ``pct`` percent."""
    if not values:
        raise ValueError("no samples")
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def _outcome(status: int, body: dict[str, Any]) -> str:
    if status != 200:
        return f"http_{status}"
    texts = [
        m["content"]["text"]
        for m in body.get("messages", [])
        if m["role"] == "assistant" and "text" in m["content"]
    ]
    return _FALLBACKS.get(texts[-1], "reply") if texts else "no_reply"


def run_conversations(
    client: TestClient, employee_ids: list[str], pause_seconds: float
) -> tuple[list[TurnSample], dict[str, bool]]:
    samples: list[TurnSample] = []
    reached: dict[str, bool] = {}
    for employee in employee_ids:
        script = SCRIPTS[employee]
        conv_id = client.post("/api/conversations").json()["id"]
        body: dict[str, Any] = {}
        for turn, text in enumerate(script.messages, start=1):
            started = perf_counter()
            response = client.post(f"/api/conversations/{conv_id}/messages", json={"text": text})
            elapsed = perf_counter() - started
            body = response.json() if response.status_code == 200 else {}
            samples.append(
                TurnSample(employee, turn, round(elapsed, 3), response.status_code,
                           _outcome(response.status_code, body))
            )
            if pause_seconds:
                sleep(pause_seconds)
        alternative = next(
            (a for a in body.get("alternativeResults", []) if a["choice"] == script.choice), None
        )
        reached[employee] = (
            alternative is not None and alternative["netDisplay"] == script.expected_net
        )
    return samples, reached


def measure(database_url: str, employee_ids: list[str], pause_seconds: float = 0.0) -> Report:
    reset_database(database_url)
    set_llm_provider_override(None)
    with TestClient(create_app(database_url=database_url)) as client:
        samples, reached = run_conversations(client, employee_ids, pause_seconds)
    seconds = [s.seconds for s in samples]
    replies = [s.seconds for s in samples if s.outcome == "reply"]
    return Report(
        provider=settings.llm_provider.strip().lower(),
        model=(settings.llm_model or "").strip() or None,
        turns=len(samples),
        p50_seconds=percentile(seconds, 50),
        p95_seconds=percentile(seconds, 95),
        max_seconds=max(seconds),
        reply_turns=len(replies),
        reply_p95_seconds=percentile(replies, 95) if replies else None,
        reply_max_seconds=max(replies) if replies else None,
        fallback_turns=len(samples) - len(replies),
        reference_nets_reached=reached,
        target_p95_seconds=TARGET_P95_SECONDS,
        samples=samples,
    )


def latency_database_url() -> str:
    parts = urlsplit(settings.test_database_url)
    return urlunsplit((parts.scheme, parts.netloc, f"/{LATENCY_DATABASE_NAME}", "", ""))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--employees", nargs="+", choices=sorted(SCRIPTS), default=sorted(SCRIPTS))
    parser.add_argument("--provider", help="override LLM_PROVIDER for this run (e.g. scripted)")
    parser.add_argument(
        "--pause-seconds", type=float, default=0.0,
        help="wait between turns (free-tier rate limits); not counted in the latency",
    )
    args = parser.parse_args(argv)
    if args.provider:
        settings.llm_provider = args.provider

    report = measure(latency_database_url(), args.employees, args.pause_seconds)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(json.dumps(asdict(report), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
