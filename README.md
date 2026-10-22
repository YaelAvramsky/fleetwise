# FleetWise

A Hebrew (RTL) chatbot that tells an employee what happens to their net salary if they switch
car, go electric, take the large-family track, or give up the car. It was built for the Strauss
"car advisor" challenge of the 2026 AI open-source hackathon.

- **Employee screen** (`/`): a Hebrew chat that collects only the missing salary data, an editable
  profile, a current-car picker, an alternative picker, and a comparison table with a two-line
  plain-language explanation per alternative.
- **Representative screen** (`/rep`): open questions, a typed answer per question kind, and the
  employee's conversation resumes from the same point, even after a refresh.
- **Deterministic engine**: every number comes from Python code reading `config/rules.json`, the
  Excel catalogue and the Tax Authority CSV. The language model never calculates, and never
  decides eligibility.

| Document | What it holds |
|---|---|
| [SUMMARY.md](SUMMARY.md) | What works, limitations, what a pilot needs, the LLM data flow (Hebrew and English) |
| [docs/GUIDELINES.md](docs/GUIDELINES.md) | The full script, the rules table, data sources (available and pending), and what is submitted (Hebrew) |
| [docs/API.md](docs/API.md) | The REST contract between frontend and backend (`docs/openapi.json` is its machine-readable twin) |
| [SPEC.md](SPEC.md) | The challenge requirements (Hebrew) |
| [PLAN.md](PLAN.md) | The phased implementation plan, requirement IDs and decisions |

## Stack

- Backend: Python 3.11, FastAPI, SQLAlchemy 2.0, Alembic, PostgreSQL 16
- Frontend: React 18 + TypeScript (strict), Vite
- Tests: pytest (+ hypothesis), Vitest + React Testing Library, Playwright + axe
- Tooling: ruff, mypy, ESLint, Docker Compose (Postgres only)

## Prerequisites

- Python 3.11
- Node 22
- Docker Desktop, running (it hosts PostgreSQL on host port **5433**)
- Git
- Windows PowerShell 5.1. If the path contains Hebrew characters or spaces, always quote it.

## Setup from a clean clone

Run each command from the repository root, one per line. PowerShell 5.1 has no `&&`.

```powershell
git clone https://github.com/YaelAvramsky/fleetwise.git
cd fleetwise
docker compose up -d db
python -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install --upgrade pip
.\backend\.venv\Scripts\python.exe -m pip install -e ".\backend[dev]"
npm ci --prefix frontend
npx --prefix frontend playwright install chromium
Copy-Item .env.example .env
```

- Upgrading pip first matters on networks that inspect TLS: a new venv starts with the pip
  bundled with Python (24.0 for 3.11.9), which trusts only its own CA list. Recent pip uses the
  Windows certificate store. If even the upgrade fails, see "Troubleshooting".
- `npm ci` installs exactly what `frontend/package-lock.json` pins. Keep `--prefix` after `ci`:
  `npm --prefix frontend install` looks for `package.json` at the repo root and fails.
- The `playwright install` line downloads the browser the end-to-end tests use (once per machine, about
  150 MB).
- The three supplied data files (the rules JSON, the Excel and the 19 MB Tax Authority CSV) are
  part of the repository. Nothing else needs to be downloaded.

Then open `.env` (for example `notepad .env`) and set **`REP_ACCESS_TOKEN`** to a code of your
choice. The representative screen asks for this code. The backend refuses to start while it is
empty. Every other value in `.env.example` works as shipped. `LLM_PROVIDER=scripted` needs no API
key and makes no network call. Never commit `.env`.

Create the database schema once. Run it from `backend\` so Alembic finds its scripts:

```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic upgrade head
cd ..
```

Check the installation with the full gate (about 5 minutes; see "Tests and the gate"):

```powershell
powershell -NoProfile -File scripts\check.ps1 -Phase 10
```

It should end with `All checks passed for -Phase 10.`

## Running

Use two terminals, both at the repository root:

```powershell
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --app-dir backend
```

```powershell
npm --prefix frontend run dev
```

- Employee screen: http://localhost:5173
- Representative screen: http://localhost:5173/rep
- Backend health: http://localhost:8000/api/health (`dataLoaded` and `dbReachable` should be `true`)

On startup the backend prints a `startup_ready` line with what it loaded, and
`LLM provider=scripted`. The Vite dev server proxies `/api` to the backend
(`VITE_API_PROXY_TARGET`, default `http://127.0.0.1:8000`). Use the dev command exactly as shown:
in PowerShell, `npm --prefix frontend run dev -- --port N` passes `N` to Vite as a project folder,
not a port, and the page returns 404.

## Demo walkthrough

### Employee screen

Opening http://localhost:5173 creates a conversation and puts its ID in the URL (`?c=<uuid>`).
A refresh, or reopening that URL, restores the same conversation from PostgreSQL.

With the default `LLM_PROVIDER=scripted`, the advisor understands fixed phrasings. These three
messages per reference employee are the ones the end-to-end suite types, so they are known to
work:

| Employee | 1. Profile | 2. Today | 3. Question | Expected (today → alternative) |
|---|---|---|---|---|
| E-001 נועה לוי | `קבוצה ג, מנהל/ת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 2 ילדים` | `היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300` | `מעניין אותי ATTO 3, מה ישתנה בנטו?` | 11,032 → 11,693 (+661) |
| E-002 דוד כהן | `קבוצה ב, נציג/ת מכירות שטח, בסיס 9800, עמלות 2400, בונוס 0, פנסיה 6%, קרן השתלמות 0%, 2.25 נקודות זיכוי, 5 ילדים` | `היום יש לי NIRO, שנת 2025, השתתפות 250` | `אני רוצה לבדוק CARNIVAL במסלול ברוכת ילדים` | 8,600 → 5,078 (−3,522) |
| E-003 רחל פרידמן | `קבוצה ב, מפתח/ת תוכנה, בסיס 21000, עמלות 0, בונוס 0, פנסיה 6.5%, קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 0 ילדים` | `היום אני בויתור, אחזקת רכב 1500` | `מעניין אותי MG4 החשמלי` | 15,047 → 13,109 (−1,938) |
| E-004 יוסי מזרחי | `קבוצה ג, מנהל/ת אזור מכירות, בסיס 16000, עמלות 3000, בונוס 0, פנסיה 6%, קרן השתלמות 2.5%, 2.25 נקודות זיכוי, 3 ילדים` | `היום יש לי TUCSON, שנת 2025, השתתפות 400` | `מעניין אותי EV3 החשמלי` | 10,693 → 11,900 (+1,207) |
| E-005 מיכל אברהם | `קבוצה ג, מנהל/ת פיתוח, בסיס 27000, עמלות 0, בונוס 0, פנסיה 7%, קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 1 ילדים` | `היום יש לי MAZDA 3, שנת 2025, השתתפות 350` | `אני רוצה לוותר על הרכב ולקבל אחזקה` | 14,244 → 17,806 (+3,562) |
| E-006 אלי שמעון | `קבוצה ד, מנהל/ת מחלקה, בסיס 32000, עמלות 0, בונוס 2000, פנסיה 6%, קרן השתלמות 2.5%, 2.25 נקודות זיכוי, 4 ילדים` | `היום יש לי OCTAVIA, שנת 2025, השתתפות 500` | `מעניין אותי MODEL 3 של טסלה` | 17,073 → 17,794 (+721) |

Use a fresh conversation (open http://localhost:5173 without `?c=`) for each employee.
Everything can also be entered or corrected without the chat: "הנתונים שלך" (profile),
"המצב היום" (current car: catalogue, Tax Authority search with narrowing, waiver, or no car) and
"חלופות להשוואה" (alternatives) call the deterministic endpoints directly, with no LLM. Free-form
Hebrew needs a live provider (see "LLM provider").

### Representative escalation (the SPEC script)

1. Continue the E-001 conversation with `ההשתתפות לא נכונה, זו טעות`. The ATTO 3 column turns to
   "ממתין לתשובת הנציג". Today's net stays visible, and the alternative's net is withheld.
2. Open http://localhost:5173/rep in a second tab and enter your `REP_ACCESS_TOKEN`. The code is
   kept in that tab's `sessionStorage` only. The list of open questions refreshes every 5 s.
3. Pick the question and answer `350` with the note `בתוקף מ-1/1`.
4. Within about 3 s the employee tab shows the representative's answer in the chat, and the
   recomputed ATTO 3: 11,643 ₪ (+611 ₪), labelled "לפי תשובת הנציג". It also shows exactly one
   follow-up message.

Each question shows only what it needs (no salary data), with a form for its kind: an amount
(`participation_amount`), the exact Tax Authority CSV row (`vehicle_identification`), a group
and occupation from the configured lists (`profile_consistency`), or a written reply
(`free_text`).

The two identifying kinds (`vehicle_identification`, `profile_consistency`) also need the
employee number. The advisor asks for it, and a field opens on the employee screen, outside the
chat. Saving it sends the waiting question at once; the employee does not write again. Asking
again in the chat never sends a second copy.

## Configuration

### Environment variables

Every backend setting comes from the environment or `.env` (`backend/app/settings.py`).
`.env.example` lists them with comments.

| Variable | Default | Purpose |
|---|---|---|
| `REP_ACCESS_TOKEN` | `dev-rep-token` if the line is absent | Shared code for `/api/rep/*` (`X-Rep-Token` header). An empty value stops startup. The development default logs a warning |
| `DATABASE_URL` | `postgresql+psycopg://fleetwise:fleetwise@localhost:5433/fleetwise` | App and Alembic database |
| `TEST_DATABASE_URL` | same server, database `fleetwise_test` | Test database, created and migrated by the test suite. Never used by the app |
| `LLM_PROVIDER` | `scripted` | `scripted`, `anthropic`, `gemini`, `openrouter`, `groq` or `openai_compatible` (see "LLM provider") |
| `LLM_MODEL` | — | Model ID for live providers |
| `LLM_TIMEOUT_SECONDS` / `LLM_MAX_TOKENS` | `20` / `1024` | Per-call limits for every live provider |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | —, `claude-sonnet-5` | Anthropic |
| `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `GROQ_API_KEY` | — | The other live providers |
| `OPENAI_COMPATIBLE_BASE_URL`, `OPENAI_COMPATIBLE_API_KEY` | — | Endpoint and key for `LLM_PROVIDER=openai_compatible` |
| `RULES_CONFIG_PATH` | `config/rules.json` | Rules config (see "Swapping the data for a pilot") |
| `CHALLENGE_XLSX_PATH` | the supplied Excel at the repo root | Catalogue and occupations |
| `VOU_CSV_PATH` | the supplied CSV at the repo root | Tax Authority value-of-use database |
| `CORS_ORIGINS` | `["http://localhost:5173"]` | Exact frontend origins. `*` stops startup |
| `MAX_REQUEST_BODY_BYTES` | `65536` | A larger declared body gets 413 |
| `LOG_LEVEL` | `INFO` | Level of the app's own log lines |
| `TURN_LEASE_SECONDS`, `SWEEP_INTERVAL_SECONDS`, `MAX_CONTINUATION_ATTEMPTS` | `90`, `10`, `3` | Turn lease and follow-up retry timing |
| `AGENT_MAX_TOOL_STEPS`, `AGENT_TURN_BUDGET_SECONDS` | `6`, `60` | Per-turn tool-call cap and time budget |

Startup checks that `LLM_TIMEOUT_SECONDS` < `AGENT_TURN_BUDGET_SECONDS`, and that the budget plus
one timeout fits in `TURN_LEASE_SECONDS`.

Frontend (optional, at build or dev time): `VITE_API_PROXY_TARGET` (where the dev server proxies
`/api`), and `VITE_API_BASE_URL` (call a backend on another origin instead, which must then be in
`CORS_ORIGINS`).

### Rules config

`config/rules.json` is the supplied rules file (`קובץ הכללים לדוגמה ... (JSON).json`, kept
untouched at the repo root as a reference) plus three fields the engine needs that the original
lacks (`PLAN.md` §6.2 A4–A6):

- `catalogue.vehicleTypeCode: "1"`: the catalogue has no vehicle-type column. All 20 cars resolve
  to type `1` in the CSV (verified).
- `valueOfUse.taxYear: 2026`: the CSV's tax year, part of the lookup key. The tax tables stay
  2025, as SPEC states.
- `electric.eligibleDriveCodes: ["3"]`: the electric bonus applies to drive code 3 (electric)
  only, not to 2 (plug-in).

Every amount the engine uses comes from this file. `backend/tests/unit/test_no_business_literals.py`
fails the build if a business number is hardcoded in `backend/app/domain/`. Changing a budget, a
bracket or the electric method (`gross_up` or `gross`) needs no code change, only a backend
restart. The same holds for the flags `waiver.maintenanceIsTaxable`,
`waiver.maintenanceIsPensionable`, `netMethod.participation.reducesValueOfUse` (the supplied values
are `true`, `false`, `false`) and `familyTrack.childMaxAge`, which also sets the age the agent asks
about.

### Swapping the data for a pilot

A pilot replaces data files, not code. Point the env vars at the new files and restart:

| File | Env var | Must keep |
|---|---|---|
| Rules JSON | `RULES_CONFIG_PATH` | The schema in `backend/app/config/rules_schema.py`, including the three fields above. Set `valueOfUse.taxYear` to the new CSV's tax year |
| Catalogue and occupations workbook | `CHALLENGE_XLSX_PATH` | Sheets `קטלוג רכבים` and `עיסוקים` with the same column headers |
| Tax Authority CSV | `VOU_CSV_PATH` | The Tax Authority's extended format: windows-1255, 19 columns |

Startup validates the data and stops with a message naming the file, sheet, row or car when:

- the JSON is invalid or breaks the schema;
- a sheet or header changed, or a row is malformed;
- the CSV has the wrong column count, no rows, or two rows with the same lookup key;
- a catalogue car has no CSV row for its key, or its value of use differs from the CSV;
- a car's group, or an occupation's group, is not in the rules' budgets;
- an occupation allows a waiver but has no maintenance amount;
- `familyTrack.cars` does not name exactly the catalogue's `משפחתי` cars.

A regular car that costs more than its group budget is only a warning, because the rules do not
say who pays that gap. The warning is listed in `GET /api/health`; the car is left out of the
alternatives listing and refused as an alternative with that reason (it can still be picked as
today's car).

The automated tests assert the supplied sample data (the six reference employees, the 20-car
catalogue, the 77,988-row CSV). Run the gate without these overrides. With pilot data, the golden
tests are expected to fail, because the reference numbers belong to the sample data.

## LLM provider

`LLM_PROVIDER` selects what answers `POST /api/conversations/{id}/messages`:

- `scripted` (the default): a deterministic, offline provider (`app/agent/providers/scripted.py`)
  that drives the same tool-calling loop a real model would, with no network call. Every
  automated test and the offline demo use it.
- `anthropic`: `app/agent/providers/anthropic_provider.py` (Anthropic Messages API).
- `gemini`, `openrouter`, `groq`: one adapter, `app/agent/providers/openai_compatible.py`, for any
  vendor with an OpenAI-compatible Chat Completions endpoint. The vendor's base URL comes from a
  registry in `app/agent/llm_factory.py`. Adding another such vendor is one entry there.
- `openai_compatible`: the same adapter pointed at any other endpoint of that kind, with the
  base URL taken from `OPENAI_COMPATIBLE_BASE_URL` instead of the registry.

Switching provider is configuration only. Set these in `.env` and restart the backend (the
provider is built once at startup):

| Provider | `LLM_PROVIDER` | Also required | `LLM_MODEL` |
|---|---|---|---|
| Offline (default) | `scripted` | — | — |
| Anthropic | `anthropic` | `ANTHROPIC_API_KEY` | optional; falls back to `ANTHROPIC_MODEL` |
| Google Gemini | `gemini` | `GEMINI_API_KEY` | required, e.g. `gemini-3.5-flash` |
| OpenRouter | `openrouter` | `OPENROUTER_API_KEY` | required, a tool-calling model ID |
| Groq | `groq` | `GROQ_API_KEY` | required, e.g. `openai/gpt-oss-120b` |
| Other OpenAI-compatible endpoint | `openai_compatible` | `OPENAI_COMPATIBLE_BASE_URL`, `OPENAI_COMPATIBLE_API_KEY` | required, a tool-calling model ID |

- **Fail fast, never fall back.** An unknown `LLM_PROVIDER`, a missing or blank key, a missing
  `LLM_MODEL`, or a missing or non-`https` `OPENAI_COMPATIBLE_BASE_URL` (plain `http` is accepted
  only for `localhost`) stops the backend at startup with an error naming the variable. A live provider
  never silently turns into `scripted`.
- **Vendors retire models.** A model can still appear in the vendor's model list and answer
  HTTP 404. As of 2026-10-21, Google returns 404 for `gemini-2.5-flash` on new keys
  ("no longer available to new users"), while `gemini-3.5-flash` answers with tool calls. A 404
  in the `LLM call failed` log line means: change `LLM_MODEL`.
- **The model must support tool calling.** Hebrew quality and tool-following vary by model.
  Numbers and eligibility verdicts stay guarded by the engine and the output guard. Gemini
  thinking models count reasoning tokens toward `LLM_MAX_TOKENS`, so raise it if replies come
  back empty.
- **Failures are visible but not fatal.** A timeout, an HTTP error or a malformed reply logs one
  warning (provider, model, status, attempt; never the key, the prompt or the vendor's body), and
  the employee gets a Hebrew "service unavailable" message. HTTP 429/5xx and connection errors
  are retried at most twice. Timeouts and other 4xx errors are not retried.
- **Slow endpoints need a longer timeout.** A `ReadTimeout` in the `LLM call failed` line means
  one call took longer than `LLM_TIMEOUT_SECONDS`. Raise it together with `TURN_LEASE_SECONDS`:
  startup requires `AGENT_TURN_BUDGET_SECONDS + LLM_TIMEOUT_SECONDS < TURN_LEASE_SECONDS`, e.g.
  `LLM_TIMEOUT_SECONDS=45` with `TURN_LEASE_SECONDS=120`.
- **Tests never call a live provider.** `backend/tests/conftest.py` pins the suite to `scripted`,
  whatever `.env` says. The live adapters are tested against mocked HTTP.
- **Data handling (SEC-08).** In live mode the redacted conversation goes to the chosen vendor.
  Free tiers may use inputs for training (Google's free Gemini tier does). That is acceptable
  only for this project's fictional demo data. With `openai_compatible`, the data goes to whoever
  runs that endpoint, under that operator's terms. See SUMMARY.md, "LLM data flow".

In every mode, the agent's tools end in `app/domain/` and `app/data/`, so the model never computes
a number or decides eligibility (AGENT-04). The agent never asks for a name, ID number, phone or
email. If an employee types one anyway, `app/agent/redaction.py` replaces it before it is stored
or sent. `app/agent/guard.py` rejects any model-written number that does not trace back to the
employee's own words or a tool result, and any eligibility-verdict phrasing. A rejected reply is
replaced by a deterministic Hebrew template (SEC-07).

## Tests and the gate

```powershell
powershell -NoProfile -File scripts\check.ps1 -Phase 10
```

`check.ps1 -Phase N` runs every check introduced up to phase `N`, in order, and stops at the
first failure. `-Phase 10` runs all of them:

| Step | What it checks |
|---|---|
| `ruff check backend` | Python lint |
| `mypy backend\app` | Types (`--strict` on `app/domain/`) |
| `docker compose up -d db` | Starts Postgres and waits for it to report healthy |
| `pytest backend\tests` | Every backend test, Postgres included (see below) |
| `pytest --cov=app/domain --cov-fail-under=95` | Branch coverage of the calculation engine |
| `npm run typecheck`, `npm run lint` | TypeScript and ESLint |
| `npm test` | Vitest + React Testing Library component tests |
| `npm run build` | Production build |
| OpenAPI export + `npm run gen:api` + `git diff` | `docs/openapi.json` and the generated TS types match the code |
| `npm run test:e2e` | Playwright end-to-end suite, with axe accessibility checks |

The last step starts its own servers on ports 8100 (backend, offline scripted LLM, its own
`fleetwise_e2e` database emptied every run) and 5180 (a production build served by
`vite preview`). It needs neither dev server, but those ports must be free.

What the suites cover:

- **Engine** (`backend/tests/unit/domain/`): the six reference employees exactly (net, tax,
  national insurance plus health, electric gross-up, family share), bracket and ceiling
  boundaries, the eligibility matrix, the Hebrew
  explanations word for word against the reference sheet, and property tests (determinism, an
  electric gain of exactly 250). The rule-derived scenarios X1–X21 of `PLAN.md` §10 are each
  tested in the suite that owns them (engine, data, agent or API).
- **Data** (`backend/tests/unit/`): the rules schema, the CSV loader (cp1255, zero-padded codes,
  the five-part key), the catalogue against the CSV, vehicle resolution and ambiguity, and
  startup validation, all against the real files.
- **Agent** (`backend/tests/agent/`, `backend/tests/api/test_messages_api.py`): every tool; the
  output guard and the redactor; scripted conversations for all six employees; escalation, the
  representative's answer and exactly one follow-up; LLM fault injection; and the
  provider adapters against mocked HTTP.
- **API and persistence** (`backend/tests/api/`, `backend/tests/integration/`): every endpoint and
  documented error, migrations up and down, and the concurrency guarantees (turn lease, one
  follow-up per answer, two simultaneous answers). It also covers log redaction, input limits,
  CORS and the rep token.
- **Repository hygiene**: `test_no_secrets.py` (no key patterns in the tree) and
  `test_api_docs_sync.py` (`docs/API.md` lists exactly the endpoints in `openapi.json`, and every
  error code the API raises).
- **Frontend** (`frontend/src/**/*.test.tsx`): both screens, rendered from real API output
  (`frontend/src/test/fixtures/conversations.generated.json`, regenerated and checked by
  `backend/tests/api/test_ui_fixtures.py`).
- **End to end** (`frontend/e2e/`): the six reference employees typed into the chat and checked
  field by field, also after a refresh; the participation escalation across separate browser
  sessions with two employee tabs; a vehicle-identification escalation; X1, X4 and X15; a
  fabricated model amount that never reaches the employee; and axe (WCAG 2.1 A/AA) on both
  screens at 375 px and 1440 px.

Tests marked `postgres` skip themselves, with a clear reason, when the database is not reachable.
The gate always starts the database first, so under the gate they run.

To run one part alone:

```powershell
.\backend\.venv\Scripts\python.exe -m pytest backend\tests\unit\domain
npm --prefix frontend test
npm --prefix frontend run test:e2e
npx --prefix frontend playwright show-report frontend\playwright-report
```

A failing E2E test keeps a trace and a screenshot under `frontend\test-results\` (git-ignored).
After an intended change to the comparison contract, regenerate the frontend fixture with
`$env:UPDATE_UI_FIXTURES="1"`, run `backend\tests\api\test_ui_fixtures.py`, and commit the file.

### Measuring turn latency

`backend/tests/perf/latency.py` runs the six reference conversations through the real app and
the provider `.env` selects. It prints p50/p95/max per turn as JSON, and reports real replies
separately from fallbacks. Run it from the repo root so `.env` is read. It uses its own
`fleetwise_latency` database:

```powershell
$env:PYTHONPATH = "backend"
.\backend\.venv\Scripts\python.exe -m tests.perf.latency --pause-seconds 8
.\backend\.venv\Scripts\python.exe -m tests.perf.latency --provider scripted
```

With a live provider, the fictional sample employees' messages are sent to that vendor.

## Logs and startup diagnostics

The app's own log lines go to stderr and carry IDs, counts and event types only:

- `startup_ready`: what loaded and how long it took.
- `startup_warning`: one actionable line per problem (database unreachable, schema not migrated,
  the development rep token).
- `agent_turn`: outcome, LLM calls, tool names, guard-violation kinds, duration.
- Errors and retries: `agent_llm_error`, `agent_tool_rejected`, `continuation_attempt`,
  `unhandled_error`, `database_unavailable`.

A redacting filter on every handler, uvicorn's included, removes ID-like numbers, phones and
emails. It prints a traceback's frames without the exception's message. Settings that cannot work
stop startup with a message naming the variable.

## Database and migrations

Migrations live in `backend/alembic/` (one initial migration, `f7d8ae19e830_initial_schema.py`,
with tables `conversations`, `messages`, `rep_questions` and `calculations`). The app never
creates tables itself. `alembic upgrade head` (Setup) is required once per database before
`/api/conversations` or `/api/rep` can serve. The test suite creates and migrates its own
databases.

## API contract

[docs/API.md](docs/API.md) documents every endpoint, its requests, responses and error codes.
`docs/openapi.json` is regenerated with `python -m app.export_openapi` (run from `backend/`), and
`frontend/src/api/types.generated.ts` with `npm --prefix frontend run gen:api`. The gate fails if
either differs from the committed version. The rep endpoints (`/api/rep/*`) require the header
`X-Rep-Token: <REP_ACCESS_TOKEN>`. Every other endpoint is accessed by the conversation's
unguessable UUID.

## Project layout

```
backend/
  app/domain/       pure calculation engine: net, gross-up, eligibility, Hebrew explanations
  app/data/         loaders for the CSV, catalogue and occupations; vehicle resolution; startup validation
  app/config/       rules.json schema and loader
  app/api/          FastAPI routers, schemas, error envelope, middleware
  app/persistence/  SQLAlchemy models and repositories (turn lease, optimistic locking)
  app/agent/        orchestrator, tools, prompts, output guard, redaction, LLM providers, sweeper
  alembic/          database migrations
  tests/            unit, agent, api, integration, e2e server, perf
frontend/
  src/pages/        EmployeeChatPage, RepDashboardPage
  src/components/   chat, profile, pickers, comparison table, rep question panel and forms
  src/api/          typed client and generated OpenAPI types
  src/strings.he.ts every Hebrew UI string
  e2e/              Playwright suite (config in playwright.config.ts)
config/rules.json   business rules and amounts (the only place they live)
docs/               API.md, openapi.json, GUIDELINES.md, HEBREW_UX_CHECKLIST.md
scripts/check.ps1   the gate command
```

## Troubleshooting

**The backend stops at startup with `REP_ACCESS_TOKEN is empty`.** `.env.example` ships it empty
on purpose. Set it in `.env` to a code of your choice (Setup).

**`docker compose up -d db` fails with "port is already allocated" (5433).** Another container
already uses host port 5433, for example a second copy of this repository, which Compose treats as
a separate project. Stop that one (`docker compose stop db` in its folder) or change the host port
in `docker-compose.yml`, `DATABASE_URL` and `TEST_DATABASE_URL` together.

**Docker Desktop is installed but `docker compose up` fails with a named-pipe or engine error.**
The Docker Desktop application has to be running, not just installed. Start it and wait for
"Engine running" before retrying.

**`pip` fails with `CERTIFICATE_VERIFY_FAILED`, even for `pip install --upgrade pip`, while
`curl` and browsers work.** A TLS-intercepting content filter or antivirus (seen on this
project's dev machine: NetFree + AVG) signs traffic with its own certificate. Windows trusts it,
but pip 24.0's bundled CA list does not, and on that machine neither a configured CA bundle nor an
export of the Windows roots helped. What worked: fetch the current pip wheel with `curl` (which
uses Windows' TLS), check its SHA-256 against PyPI, and install it from the file. Then the
README's `pip install -e` works, because pip 26 verifies through the Windows certificate store.

```powershell
$meta = curl.exe -sS https://pypi.org/pypi/pip/json | ConvertFrom-Json
$wheel = $meta.urls | Where-Object { $_.packagetype -eq "bdist_wheel" } | Select-Object -First 1
curl.exe -sS -L -o $wheel.filename $wheel.url
(Get-FileHash $wheel.filename -Algorithm SHA256).Hash.ToLower() -eq $wheel.digests.sha256
.\backend\.venv\Scripts\python.exe -m pip install $wheel.filename
Remove-Item $wheel.filename
```

The fourth line must print `True` before you install. Then continue Setup from the
`pip install -e` line.

**A live LLM provider only ever answers with the Hebrew fallback, and the log shows
`error=ConnectError`.** On a network with a TLS interceptor, Python's bundled CA list does not
trust the interceptor's certificate, even though browsers do. `httpx` honours `SSL_CERT_FILE`, so
export the Windows trusted roots once and point the variable at them. This keeps certificate
verification on:

```powershell
.\backend\.venv\Scripts\python.exe -c "import ssl; open('windows-roots.pem','w').write(''.join(ssl.DER_cert_to_PEM_cert(c) for s in ('ROOT','CA') for c,e,t in ssl.enum_certificates(s) if e=='x509_asn'))"
$env:SSL_CERT_FILE = (Resolve-Path windows-roots.pem).Path
```

The file is machine-specific and git-ignored.

**`alembic` fails with `Path doesn't exist: '...\alembic'`.** Alembic resolves `alembic.ini`'s
relative `script_location` against the current directory. Run it from `backend\`, as in Setup.

**`mypy` reports different results by hand than in the gate.** mypy finds its config from the
current directory. Run it from `backend\`, or pass `--config-file backend\pyproject.toml` as
`check.ps1` does.

**`mypy` reports "Library stubs not installed for openpyxl".** `types-openpyxl` could not be
installed on the dev machine (the TLS issue above). `backend/pyproject.toml` ignores missing
imports for `openpyxl.*`. Install the stubs and remove that override if your network allows it.

**Under the gate, Postgres tests show `SKIPPED`.** Docker's engine is not reachable. The gate's
`docker compose up -d db` step should have failed first. Check Docker Desktop.

**The E2E step fails at once with a port error.** Ports 8100 or 5180 are in use, for example by
a previous run that did not exit. Free them and rerun.

## Status, limitations and what a pilot needs

See [SUMMARY.md](SUMMARY.md).
