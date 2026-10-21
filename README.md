# FleetWise

A Hebrew (RTL) chatbot that tells an employee what happens to their net salary if they switch car, go electric, take the large-family track, or give up the car. See [SPEC.md](SPEC.md) for the full requirements and [PLAN.md](PLAN.md) for the phased implementation plan this repository follows.

**Status:** Phase 7 (Representative screen and continuity) — both Hebrew RTL screens now run on
top of the agent (Phase 5), persistence/REST (Phase 4), the deterministic engine (Phase 3) and the
data loaders (Phase 2). The employee screen (`/`) has a chat with the advisor, an editable
profile, a current-car picker (catalogue first, then the Tax Authority CSV with narrowing), an
alternative picker, and a comparison table showing every field SPEC asks for. The representative
screen (`/rep`) lists open questions, shows only what each question needs, takes a typed answer per
question kind, and the employee's conversation resumes from the same point — with the rep's answer
shown in the chat, the comparison recomputed, and exactly one follow-up. All values are rendered
from the backend engine, none computed in the browser. `LLM_PROVIDER=scripted` (the default)
drives the whole suite with no network call; `anthropic`, `gemini`, `openrouter` and `groq`
are the live options, switched by environment variables only (see "Agent / LLM provider").

## Stack

- Backend: Python 3.11, FastAPI, SQLAlchemy 2.0, Alembic, PostgreSQL
- Frontend: React 18 + TypeScript (strict), Vite, Vitest + React Testing Library
- Tooling: ruff, mypy, ESLint, Docker Compose (Postgres only)

## Prerequisites

- Python 3.11
- Node 22
- Docker Desktop (for PostgreSQL)
- Windows: this repo lives under a path with Hebrew characters — always quote paths in PowerShell.

## Setup

Run from the repository root (PowerShell 5.1, one command per line — PowerShell 5.1 has no `&&`):

```powershell
docker compose up -d db
python -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -e ".\backend[dev]"
npm --prefix frontend install
npx --prefix frontend playwright install chromium
```

The last line downloads the browser the end-to-end tests run in (once per machine, ~150 MB).

Copy `.env.example` to `.env` and fill in real values (never commit `.env`):

```powershell
Copy-Item .env.example .env
```

## Running

```powershell
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --app-dir backend
npm --prefix frontend run dev
```

- Backend: http://localhost:8000/api/health
- Frontend (employee screen): http://localhost:5173
- Frontend (representative screen): http://localhost:5173/rep

Run `alembic upgrade head` once first (see "Database and migrations"). The Vite dev server proxies
`/api` to the backend (`VITE_API_PROXY_TARGET`, default `http://127.0.0.1:8000`). Use the
documented command as-is: in PowerShell, `npm --prefix frontend run dev -- --port N` is passed to
Vite as a project-root argument, not a port, and serves 404s.

### Using the employee screen

Opening http://localhost:5173 creates a conversation and puts its ID in the URL (`?c=<uuid>`), so a
refresh, or reopening that URL, restores the same conversation from PostgreSQL. With the default
`LLM_PROVIDER=scripted`, these messages reproduce reference employee E-001 (Noa Levi) in chat:

1. `קבוצה ג, מנהל/ת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 2 ילדים`
2. `היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300`
3. `אני רוצה לעבור ל-ATTO 3`

The table then shows 11,032 ₪ → 11,693 ₪ (+661 ₪). Everything can also be entered or corrected
without the chat: "הנתונים שלך" (profile), "המצב היום" (current car — catalogue, Tax Authority
search with narrowing, waiver, or no car) and "חלופות להשוואה" (alternatives) all call the
deterministic endpoints directly, with no LLM involved. When today's car is known but its
participation is not (for example a car the representative identified), "המצב היום" asks for just
that amount, so the identification is kept. The scripted provider only understands
fixed phrasings like these; free-form Hebrew needs a live provider (see "Agent / LLM provider").

### Using the representative screen

Open http://localhost:5173/rep (a second tab works) and enter the rep access code —
`REP_ACCESS_TOKEN` from `.env`, `dev-rep-token` by default. The code is kept in the tab's
`sessionStorage` only (never in the URL); a wrong code clears it and asks again. The open-questions
list (oldest first) refreshes every 5 s; the selected question is kept in the URL (`?q=<uuid>`), so
a refresh restores it. Each question shows only its allow-listed context (no salary data) and a
form for its kind: an amount (`participation_amount`), a pick of the exact Tax Authority CSV row
from the matched candidates or a fresh CSV search (`vehicle_identification`), a group and an
optional occupation from the configured lists (`profile_consistency`), or a written reply
(`free_text`), each with an optional note for the employee.

To try the SPEC script's escalation, continue the E-001 conversation above with
`ההשתתפות לא נכונה, זו טעות`: the ATTO 3 column turns "ממתין לתשובת הנציג" (today's net stays
visible). Answer it on `/rep` with `350` and the note `בתוקף מ-1/1`. Within ~3 s the employee
tab shows the rep's answer in the chat, the recomputed ATTO 3 net (11,643 ₪, +611 ₪) labelled
"לפי תשובת הנציג", and one follow-up message.

## Verifying (the gate command)

```powershell
powershell -NoProfile -File scripts\check.ps1 -Phase 9
```

`check.ps1 -Phase N` runs every check introduced at phase ≤ N, in order, and stops at the first failure. It is the single command that must exit 0 before a phase is considered complete (see `PLAN.md` §14). From `-Phase 4` on, it starts `docker compose up -d db` itself and waits for it to report healthy before running the test suite, so you do not need to start it by hand first (it is still fine to leave it running from the Setup step above).

Phase 1 runs: `ruff check backend`, `mypy backend\app`, `pytest backend\tests` (empty-suite placeholders, the business-literal scan, the secret scan), `npm run typecheck`, `npm run lint`, and `npm test` (Vitest) in `frontend/`.

Phase 2 adds: unit tests for the rules config schema (`app/config/`), the value-of-use CSV loader and index (`app/data/vou_csv.py`), the catalogue and occupations loaders (`app/data/catalogue.py`, `app/data/occupations.py`), current-car resolution (`app/data/vehicle_resolution.py`), and startup cross-validation (`app/data/startup_validation.py`) — all run against the real supplied data files, not fixtures. `GET /api/health` now reports `dataLoaded`, row/car/occupation counts, and any startup warnings once the FastAPI lifespan has loaded them.

Phase 3 adds: the full unit-test suite for the pure calculation engine in `app/domain/` — golden tests for all 6 reference employees (net, tax, NI+health, the electric gross-up, the family-track share), the X-series rule-derived scenarios from `PLAN.md` §10, bracket/NI/ceiling boundary tests, the eligibility matrix, exact-match tests for the Hebrew explanation templates against the reference sheet's own "why" column, typed representative-answer validation, and hypothesis property tests (determinism, monotonicity, exact electric gain). It also re-runs the suite with `--cov=app/domain --cov-branch --cov-fail-under=95` and `mypy --strict` (already enforced via the `app.domain.*` override in `backend/pyproject.toml`).

Phase 4 adds: Alembic migrations (`backend/alembic/`) against a dedicated `fleetwise_test` database created on demand; API tests for every endpoint in `docs/API.md`, including every documented 401/404/409/422 path; the PER-05 concurrency tests (a turn-lease claim race, a stale-token release, a duplicate `continuation_for`, and two simultaneous rep answers, each run across genuinely separate DB connections); and an OpenAPI export (`python -m app.export_openapi`) plus `npm run gen:api`, diffed against the committed `docs/openapi.json` / `frontend/src/api/types.generated.ts`. Tests that need Postgres are marked `postgres` and skip themselves with a clear message (instead of failing) if `docker compose up -d db` has not been run — so `-Phase 1..3` stay green on a machine without Docker running, while `-Phase 4+` starts the DB itself and runs them for real.

Phase 5 adds: unit tests for every agent tool (`app/agent/tools.py`) against the real data files, the output guard (`app/agent/guard.py` — ungrounded numbers and eligibility-verdict phrasing are both rejected) and the message redactor (`app/agent/redaction.py`); scripted end-to-end conversations for all 6 §10 reference employees plus a field-role waiver refusal and an "estimate it for me" refusal, driven through `POST /messages` with no network call (`LLM_PROVIDER=scripted`); a `CONVERSATION_BUSY` (409) test for the turn lease; and an escalation → representative-answer → exactly-one-follow-up test, including the in-process sweeper picking up a continuation a background task never ran (`tests/integration/test_continuation_sweeper.py`, `postgres`-marked).

Phase 6 adds: Vitest + React Testing Library tests for the employee screen — the comparison table for all 6 reference employees (every UIE-02 field: eligibility and reason, cost vs. budget, participation and its source, value of use, electric bonus or maintenance, family share, net, diff, and the two-line explanation), X15 (an electric car today keeps its own bonus: +229), ineligible, refused-waiver, pending-rep and missing-data states, the current-car picker (a catalogue pick, an ambiguous CSV search that saves nothing, an `equivalent_candidates` result saved with every key), the alternative picker, the profile card, chat rendering/busy handling/privacy notice, conversation-ID-in-URL refresh survival, polling, and the employee-number field. The table tests render `frontend/src/test/fixtures/conversations.generated.json`, which is **real API output**: `backend/tests/api/test_ui_fixtures.py` rebuilds every case through the REST API and fails if the committed file differs (regenerate after an intended contract change with `$env:UPDATE_UI_FIXTURES="1"` before running that test, then commit the file). Backend contract tests for the new comparison fields are in `backend/tests/api/test_comparison_contract.py`. The gate also runs `npm run build` (production build).

Phase 7 adds: Vitest + RTL tests for the representative screen — the question list (only open
questions, oldest first, refreshing on its interval), the answer form for every kind (a negative or
empty amount is blocked, no submit without a picked vehicle, only the configured groups and the
occupation table are offered, a non-empty note is required for `free_text`, a server 422 is shown
next to the field), the page (token prompt and `sessionStorage`, a 401 clears the token, a 409
shows "השאלה כבר נענתה" and refreshes, the answered state, the context panel rendering only the
fields it receives, the employee number only when sent) — and for the employee screen reacting to
an answer (the rep's words in the chat, the `rep_answer` source label, polling while a `free_text`
question is open). Backend: `backend/tests/api/test_rep_resume_flow.py` drives each structured
kind end to end through the real agent (scripted provider) and the rep API — the question's
allow-listed context, the answer, the recomputed comparison with source `rep_answer`, exactly one
follow-up, and an identical refresh — plus rep API contract tests (`answer`/`answerNote`,
`scenario`/`answeredAt`, the rep-answer event, X20's `free_text` note, `/api/groups`, and that an
employee PATCH can never claim a value is the rep's).

Phase 8 adds: the Playwright end-to-end suite (`frontend/e2e/`, 13 tests in Chromium), which drives
the real screens against the real backend and Postgres:
- the 6 reference employees typed into the chat, with every UIE-02 field and the two-line
  explanation checked against SPEC.md's own numbers and "למה" lines, then again after a refresh;
- the SPEC script's escalation: a disputed participation → the rep answers in a separate browser
  session → two employee tabs, both polling, show the recomputed ATTO 3 (11,643 ₪, +611 ₪) with
  exactly one follow-up message, also after a few more poll cycles and after a refresh;
- a `vehicle_identification` escalation: an ambiguous non-catalogue car → the employee number
  (Q2) → the rep picks the exact CSV row → the employee adds the participation → today uses that
  row's value of use (4,570 ₪);
- a higher-group car (ineligible, not offered by the picker), a field role refused a waiver, an
  electric car today (X15, +229), recomputing from the alternative picker, and a model reply with a
  fabricated amount that the employee never sees (the SEC-07 template is shown instead).

The suite starts its own servers on ports 8100 (backend) and 5180 (a production build served by
`vite preview`), so it needs neither dev server and fails fast if those ports are taken. The backend
is `backend/tests/e2e/server.py`: the real app on its own `fleetwise_e2e` database, emptied on every
run, with the LLM pinned to the offline scripted provider whatever `.env` says. To run or debug it
alone:

```powershell
docker compose up -d db
npm --prefix frontend run test:e2e
npx --prefix frontend playwright show-report frontend\playwright-report
```

A failing test keeps a trace and a screenshot under `frontend\test-results\` (git-ignored).

Phase 9 (hardening) adds no new gate step; its tests run inside the existing pytest and Playwright
steps:
- **Accessibility and layout (NFR-01):** `frontend/e2e/accessibility.spec.ts` runs
  `@axe-core/playwright` (WCAG 2.1 A/AA) on both screens, empty and populated, at 375 px and
  1440 px, plus the dark theme at 1440 px. Any serious or critical violation fails, and so does a
  page that scrolls sideways.
- **Logs (SEC-04):** `tests/api/test_log_redaction.py` captures the whole golden flow and finds no
  salary, net, car, occupation or message text, while the `agent_turn` events are present;
  `tests/unit/test_logging_config.py` covers the redacting filter (exception messages withheld,
  frames and IDs kept).
- **Limits, CORS and errors (SEC-05):** `tests/api/test_api_hardening.py`: input bounds, the 413
  body cap, CORS for allowed and refused origins and headers, the rep token, and a Hebrew envelope
  for 404/405/413/503.
- **LLM faults (SEC-06):** `tests/api/test_llm_fault_handling.py` injects faults into the scripted
  provider: a timeout, an outage mid-turn (the screen still computes without the LLM), an unknown
  tool, malformed arguments, an out-of-range salary, a provider crash (Hebrew 500, nothing stored,
  conversation unlocked), the time budget, the step cap, an empty reply, and a follow-up that
  fails until the template.
- **Startup diagnostics:** `tests/unit/test_startup_diagnostics.py`.
- **Phase 8 UX findings:** formatted profile numbers (`ProfileCard.test.tsx`), thousands
  separators in the advisor's chat (`test_messages_api.py`, `test_amount_format.py`), and car
  names instead of `CAR-xx` on the rep screen (`RepDashboardPage.test.tsx`,
  `test_rep_resume_flow.py`, `rep-escalation.spec.ts`).

### Measuring turn latency (AGENT-12)

`backend/tests/perf/latency.py` runs the six reference conversations through the real app and
whatever LLM provider `.env` selects, and prints p50/p95/max per turn as JSON, with the
reply-only figures separate from fallbacks (a quota error is a fast failure, not a fast answer).
Run it from the repo root so `.env` is read; it uses its own `fleetwise_latency` database:

```powershell
$env:PYTHONPATH = "backend"
.\backend\.venv\Scripts\python.exe -m tests.perf.latency --pause-seconds 8
.\backend\.venv\Scripts\python.exe -m tests.perf.latency --provider scripted
```

With a live provider the fictional sample employees' messages are sent to that vendor (SEC-08).
On this machine a live run also needs `SSL_CERT_FILE` (Troubleshooting below).

### Logs and startup diagnostics

The app's own log lines go to stderr and carry IDs, counts and event types only (`LOG_LEVEL`,
default `INFO`): `startup_ready` (what loaded and how long it took), `startup_warning` (one
actionable line per problem: database unreachable, schema not migrated, the development rep
token), `agent_turn` (outcome, LLM calls, tool names, guard-violation kinds, duration),
`agent_llm_error`, `agent_tool_rejected`, `continuation_attempt`, `unhandled_error` and
`database_unavailable`. A redacting filter on every handler, uvicorn's included, removes ID-like
numbers, phones and emails, and prints a traceback's frames without the exception's message.
Settings that cannot work stop startup with a message naming the env var: an empty
`REP_ACCESS_TOKEN`, `*` in `CORS_ORIGINS`, or timings that do not fit the turn lease.

## Configuration

`config/rules.json` is the supplied rules file (`קובץ הכללים לדוגמה ... (JSON).json`) plus three additions the engine needs that were not in the original (approved in `PLAN.md` §6.2 A4-A6):

- `catalogue.vehicleTypeCode: "1"` — the catalogue has no vehicle-type code column; all 20 cars resolve to type `1` in the value-of-use CSV (verified).
- `valueOfUse.taxYear: 2026` — the CSV's tax year, needed to build the lookup key (the tax tables themselves stay 2025, per SPEC).
- `electric.eligibleDriveCodes: ["3"]` — the electric bonus applies to drive code 3 (electric) only, not 2 (plug-in).

The original file at the repo root is left untouched as a reference. A pilot replaces `config/rules.json` with real data; it never needs to touch code (DATA-10, enforced by `tests/unit/test_no_business_literals.py` once `app/domain/` exists).

## Agent / LLM provider

`LLM_PROVIDER` (see `.env.example`) selects what answers `POST /api/conversations/{id}/messages`:

- `scripted` (the default): a deterministic, offline provider (`app/agent/providers/scripted.py`) that drives the same tool-calling loop a real model would, with no network call. Every automated test and the offline demo use this.
- `anthropic`: `app/agent/providers/anthropic_provider.py` (Anthropic Messages API).
- `gemini`, `openrouter`, `groq`: one adapter, `app/agent/providers/openai_compatible.py`, for any vendor with an OpenAI-compatible Chat Completions endpoint. The vendor's base URL comes from a registry in `app/agent/llm_factory.py`; adding another such vendor is one entry there.

Switching provider is configuration only. Set these in `.env` (or the process environment) and restart the backend, because the provider is built once at startup:

| Provider | `LLM_PROVIDER` | Also required | `LLM_MODEL` |
|---|---|---|---|
| Offline (default) | `scripted` | — | — |
| Anthropic | `anthropic` | `ANTHROPIC_API_KEY` | optional; falls back to `ANTHROPIC_MODEL` (`claude-sonnet-5`) |
| Google Gemini | `gemini` | `GEMINI_API_KEY` | required, e.g. `gemini-2.5-flash` |
| OpenRouter | `openrouter` | `OPENROUTER_API_KEY` | required, a tool-calling model id |
| Groq | `groq` | `GROQ_API_KEY` | required, e.g. `openai/gpt-oss-120b` |

You can keep every key in `.env` and switch with just `LLM_PROVIDER` and `LLM_MODEL`. `LLM_TIMEOUT_SECONDS` (default 20) and `LLM_MAX_TOKENS` (default 1024) apply to every live provider. The startup log line `LLM provider=<name> model=<model>` confirms which one is active.

- **Fail fast, never fall back.** An unknown `LLM_PROVIDER`, a missing or blank key, or a missing `LLM_MODEL` stops the backend at startup with an error naming the variable to fix. A live provider never silently turns into `scripted`.
- **The model must support tool calling.** Hebrew quality and tool-following vary by model; numbers and eligibility verdicts are still guarded by the engine and the output guard below. Gemini thinking models count reasoning tokens toward `LLM_MAX_TOKENS`, so raise it if replies come back empty.
- **Failures are visible but not fatal.** A timeout, an HTTP error (rate limit, bad key, unknown model) or a malformed reply logs one warning (provider, model, status, attempt; never the key, the prompt or the vendor's response body) and the employee gets the Hebrew fallback message. HTTP 429/5xx and connection errors are retried at most twice, with a short backoff or a `Retry-After` of up to 5 s; timeouts and other 4xx are not retried.
- **Tests never call a live provider.** `backend/tests/conftest.py` pins the suite to `scripted` whatever `.env` says; the live adapters are tested against mocked HTTP.
- **Data handling (SEC-08).** In live mode the redacted conversation goes to the chosen vendor. Free tiers may use inputs for training (Google's free Gemini tier does), which is acceptable only for this project's fictional demo data; see SUMMARY.md for what a pilot needs.

The agent never computes a number or decides eligibility itself in any mode — every tool call bottoms out in `app/domain/` and `app/data/` (AGENT-04).

The agent never asks for a name, ID number, phone or email (SEC-08); if an employee types one anyway, it is redacted (`app/agent/redaction.py`) before being stored or sent to the model. An output guard (`app/agent/guard.py`) rejects any LLM-authored number that cannot be traced back to the employee's own words or a tool result, and rejects eligibility-verdict phrasing outright, falling back to a deterministic Hebrew template rather than ever showing an ungrounded claim (SEC-07).

Escalation to the representative (`ask_representative`) and the resume flow after they answer (PER-05 §5.5) use the same turn-lease and `continuation_for` primitives introduced in Phase 4; `TURN_LEASE_SECONDS` / `SWEEP_INTERVAL_SECONDS` / `MAX_CONTINUATION_ATTEMPTS` (see `.env.example`) control that timing, not any business rule.

## Database and migrations

Schema migrations live in `backend/alembic/` (one initial migration, `f7d8ae19e830_initial_schema.py` — `conversations`, `messages`, `rep_questions`, `calculations`; see `PLAN.md` §5.4). Run from `backend/` so Alembic's relative `script_location` resolves:

```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic upgrade head
cd ..
```

The app itself never auto-creates tables; `alembic upgrade head` is a required one-time step against `DATABASE_URL` before `uvicorn` can serve any endpoint under `/api/conversations` or `/api/rep`. Tests use a second, separate database (`TEST_DATABASE_URL`, default `fleetwise_test` on the same server) that they create and migrate automatically.

## API contract

`docs/API.md` documents every REST endpoint (requests, responses, error codes). `docs/openapi.json` is the machine-readable twin, regenerated with `python -m app.export_openapi` (run from `backend/`) and kept in sync with `frontend/src/api/types.generated.ts` via `npm --prefix frontend run gen:api`; `check.ps1 -Phase 4` regenerates both and fails if either is out of date relative to what is committed.

The representative endpoints (`/api/rep/*`) require a shared token: send header `X-Rep-Token: <REP_ACCESS_TOKEN>` (see `.env.example`; the dev default is `dev-rep-token`).

## Project layout

```
backend/   FastAPI app, domain engine, persistence (SQLAlchemy + Alembic), REST API, tests
frontend/  React + TypeScript employee and representative screens; generated API types;
           e2e/ (Playwright end-to-end suite, config in playwright.config.ts)
config/    Rules configuration (business amounts live here, not in code)
docs/      API.md (contract) and openapi.json (generated, kept in sync by the Phase 4+ gate)
scripts/   check.ps1 — the phase gate command
```

## Troubleshooting

**`pip install` fails with `CERTIFICATE_VERIFY_FAILED` but `npm install` works.** Some networks run a content-filtering or antivirus TLS interceptor (seen on this project's dev machine: NetFree + AVG). If `npmjs.org` is allow-listed but `pypi.org` is not, `pip` will fail TLS verification no matter which CA bundle you pass it. Allow `pypi.org` and `files.pythonhosted.org` in the filter, or run `pip install` from a network without interception, then resume from the repo root.

**A live LLM provider only ever answers with the Hebrew fallback, and the log shows `error=ConnectError`.** On a network with a TLS interceptor (see the previous item), Python's bundled CA list does not trust the interceptor's certificate, even though `curl` and browsers (which use the Windows certificate store) connect fine. `httpx` honours `SSL_CERT_FILE`, so export the Windows trusted roots to a PEM file once and point the variable at it; this keeps certificate verification on:

```powershell
.\backend\.venv\Scripts\python.exe -c "import ssl; open('windows-roots.pem','w').write(''.join(ssl.DER_cert_to_PEM_cert(c) for s in ('ROOT','CA') for c,e,t in ssl.enum_certificates(s) if e=='x509_asn'))"
$env:SSL_CERT_FILE = (Resolve-Path windows-roots.pem).Path
```

The file is machine-specific and git-ignored. This affects the `anthropic` provider the same way.

**`mypy` reports "Library stubs not installed for openpyxl".** `types-openpyxl` could not be installed on this dev machine due to the TLS issue above. `backend/pyproject.toml` has a `[[tool.mypy.overrides]]` entry (`module = "openpyxl.*"`, `ignore_missing_imports = true`) so the gate passes without it; install `types-openpyxl` and remove that override if your network allows it.

**`mypy` finds no errors it should, or reports errors `check.ps1` doesn't.** mypy's config-file discovery is based on the *current working directory*, not the path being checked. `check.ps1` always passes `--config-file backend\pyproject.toml` explicitly for this reason — if you run `mypy` by hand from the repo root without `--config-file`, it silently uses mypy's bare defaults (no strict override for `app/domain`, no openpyxl exemption) instead of this project's config. Run it from `backend\` instead, or always pass `--config-file`.

**`alembic` fails with `Path doesn't exist: '...\alembic'`.** Like mypy above, Alembic resolves `alembic.ini`'s relative `script_location = alembic` against the *process* working directory, not the ini file's own folder — running `python -m alembic ...` from the repo root instead of `backend\` looks for `alembic\` one level too high. Run Alembic commands from `backend\` (as shown above), or pass an absolute `script_location`. The test helper (`tests/integration/db_test_support.py`) already pins this absolutely, so the test suite is unaffected regardless of where `pytest` itself is invoked from.

**Docker Desktop is installed but `docker compose up` fails with a named-pipe/engine error.** The Docker Desktop application has to actually be running (not just installed) for its daemon to be reachable — start it from the Start Menu (or `Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"`) and wait for it to report "Engine running" before retrying.

**A Phase 4+ gate run reports Postgres-dependent tests as `SKIPPED` instead of running them.** This is deliberate (`tests/conftest.py`'s `postgres` marker) so Phases 1-3 stay green without Docker, but `scripts\check.ps1 -Phase 4` itself always starts `docker compose up -d db` first — if you still see skips under `-Phase 4`, Docker Desktop's engine is not actually reachable (see the previous item); `docker compose up -d db` exiting non-zero is what the gate's first Phase 4 step would have caught before even reaching pytest.

## Status, limitations and what a pilot needs

See [SUMMARY.md](SUMMARY.md).
