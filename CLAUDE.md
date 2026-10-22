# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

Hackathon project (Strauss "car advisor" challenge, AI open-source hackathon 2026), following `PLAN.md` phase by phase. **Phases 1–10 are complete** (every planned phase; only the optional Phase 11 remains): a runnable backend/frontend skeleton with quality tooling (ruff, mypy, ESLint, pytest, Vitest) wired into `scripts\check.ps1`; every supplied data file loads at startup into typed, validated, read-only structures (rules config, value-of-use CSV, vehicle catalogue, occupations); a pure, deterministic calculation engine (`backend/app/domain/`) that reproduces all 6 reference employees from `חישובים` exactly, plus eligibility rules and Hebrew explanations; a PostgreSQL-backed REST API (`backend/app/api/`, `backend/app/persistence/`, Alembic migrations) covering conversations, profile/current-car correction, alternative comparison, catalogue/occupations/vehicle lookup, and the full representative question-and-answer flow with PER-05 concurrency guarantees — documented in `docs/API.md`; and a Hebrew conversational agent (`backend/app/agent/`) on `POST /api/conversations/{id}/messages` that collects only missing data, calls typed tools backed entirely by the deterministic engine, escalates to the representative only on a real detected blockage, and resumes with exactly one follow-up once answered — guarded against ungrounded numbers/verdicts (SEC-07) and redacted against PII (SEC-08), driven by an offline scripted provider by default (`LLM_PROVIDER=scripted`). The live options are Anthropic, plus Gemini, OpenRouter, Groq and any other OpenAI-compatible endpoint (`LLM_PROVIDER=openai_compatible` with `OPENAI_COMPATIBLE_BASE_URL`) through one adapter (`agent/providers/openai_compatible.py`). They are selected by env vars only (`LLM_PROVIDER`, `LLM_MODEL`, the vendor's key); a misconfiguration fails at startup, never falling back. This is PLAN.md Phase 11a, pulled ahead of Phase 8 with approval. Phase 6 added the Hebrew RTL employee screen (`frontend/src/`: `pages/EmployeeChatPage.tsx`, `components/` ChatPanel, ProfileCard, CurrentCarPicker, AlternativePicker, ComparisonTable, PendingBadge, RepContactField; typed client in `api/client.ts`; all Hebrew strings in `strings.he.ts`), which renders only backend-computed values; the comparison response now carries per-scenario facts, statuses and breakdowns for it. Phase 7 added the Hebrew representative screen at `/rep` (`frontend/src/`: `pages/RepDashboardPage.tsx`, `components/` QuestionList, RepQuestionPanel, QuestionContext, AnswerForm, VehicleKeyPicker; `repApi` in `api/client.ts`): rep token in `sessionStorage`, open questions oldest first with auto-refresh, the allow-listed context per kind, a typed answer per kind; the backend now records each rep answer as a `rep_answer` event shown in the employee chat, labels rep-supplied values with server-owned source fields (`participationSource`, `identificationSource`, `groupSource`), gives vehicle questions their CSV candidate list (the failed search is replayed across turns), and exposes `GET /api/groups`. Phase 8 added the Playwright end-to-end suite (`frontend/e2e/`, `frontend/playwright.config.ts`, gate step `npm --prefix frontend run test:e2e`): it starts its own backend (`backend/tests/e2e/server.py` — a `fleetwise_e2e` database emptied per run, the LLM pinned to a test-only wrapper of the scripted provider that can fabricate an amount on cue) and a `vite preview` production build on ports 8100/5180, and drives the six reference employees, the participation-dispute and vehicle-identification escalations across tabs and refreshes, and the X1/X4/X15/SEC-07 scenarios. Phase 9 hardened it: logs carry IDs and event types only, through a redacting filter on every handler (`app/logging_config.py`, SEC-04); input bounds, a 64 KB body cap and a strict CORS policy (SEC-05); Hebrew replies for every LLM fault, a per-turn time budget, and a lease released on any failed turn (SEC-06, AGENT-12); fail-fast startup diagnostics (`app/startup_diagnostics.py`; an empty `REP_ACCESS_TOKEN` stops startup); one Hebrew error envelope for 404/405/413/500/503; axe accessibility checks at 375/1440 px (`frontend/e2e/accessibility.spec.ts`); a latency probe (`backend/tests/perf/latency.py`); and the three Phase 8 UX findings. Phase 10 finalised the deliverables: `README.md` (setup from a clean clone, every env var, data-file swap), `SUMMARY.md` (what works, limitations, pilot needs, the LLM data flow), `docs/GUIDELINES.md` (Hebrew: the full script, the rules table, data sources available vs. pending, what is submitted), `docs/API.md` completed and guarded by `backend/tests/test_api_docs_sync.py` (endpoints match `openapi.json`; every error code the API raises is documented); the test suite pins its own rep token (`tests/conftest.py`), so a developer's `REP_ACCESS_TOKEN` in `.env` cannot break it; and the agent's `compare` tool keeps a rep-answered participation override. A compliance audit (2026-10-22, PLAN.md "Compliance audit") then fixed the defects it found: the engine now reads the waiver and participation flags from the rules, a rep-confirmed group resolves BR-13, over-budget regular cars are refused (A14), the agent and the post-answer follow-up withhold exactly what the screen withholds (BR-11), alternative participation overrides are server-owned, and a second rep answer can no longer lose its follow-up. See `SUMMARY.md` for current status and limitations.

Available tooling on the dev machine: Python 3.11, Node 22, Docker Desktop. Windows with a Hebrew username in the path, so always quote paths.

## Technology Stack

- **Frontend:** React + TypeScript
- **Backend:** Python 3.11 + FastAPI
- **Database:** PostgreSQL

### Architecture guidelines

- Keep the frontend and backend separate, communicating through a REST API.
- Use FastAPI for backend endpoints, request validation, and orchestration of the agent tools.
- Implement all salary calculations, eligibility checks, vehicle lookups, and business rules in deterministic Python code. The LLM must never calculate net salary or invent missing values.
- Use PostgreSQL to persist conversations, pending representative questions, representative answers, and any application state that must survive page refreshes.
- Keep business rules and configurable amounts in the provided JSON configuration file rather than hardcoding them.
- Load the Tax Authority CSV using the correct encoding and preserve vehicle codes as strings with leading zeros.
- Define and document the API contracts between the frontend and backend.
- Add automated tests for the calculation engine, vehicle lookup, eligibility rules, and API endpoints.
- Use environment variables for configuration and secrets. Never commit credentials or API keys.

### Development commands

Run from the repository root in PowerShell 5.1 (no `&&`; one command per line):

```powershell
docker compose up -d db
python -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install --upgrade pip
.\backend\.venv\Scripts\python.exe -m pip install -e ".\backend[dev]"
npm ci --prefix frontend
npx --prefix frontend playwright install chromium
Copy-Item .env.example .env
```

Then set `REP_ACCESS_TOKEN` in `.env` to any non-empty code (an empty value stops backend startup; the test suite pins its own token).

Apply database migrations (required once before the backend can serve `/api/conversations` or `/api/rep`; run from `backend\` so Alembic's relative `script_location` resolves — see README "Troubleshooting"):

```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic upgrade head
cd ..
```

Run the backend and frontend dev servers:

```powershell
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --app-dir backend
npm --prefix frontend run dev
```

Run the gate command (every check for the given phase, in order, stopping at the first failure):

```powershell
powershell -NoProfile -File scripts\check.ps1 -Phase 10
```

Measure turn latency (AGENT-12) with the provider `.env` selects. Run from the repo root so `.env` is read; a live run sends the fictional sample conversations to that vendor:

```powershell
$env:PYTHONPATH = "backend"
.\backend\.venv\Scripts\python.exe -m tests.perf.latency --pause-seconds 8
```

Run only the browser E2E suite (needs `docker compose up -d db`; ports 8100 and 5180 free):

```powershell
npm --prefix frontend run test:e2e
```

See `README.md` for full setup instructions and troubleshooting (including a known local-network issue where a new venv's pip 24.0 fails TLS verification against PyPI while `curl` and `npm` succeed; the fix is a newer pip installed from a curl-downloaded, hash-checked wheel).

## Engineering Standards & Workflow

- **Quality:** Implement the entire project according to `SPEC.md`, `PLAN.md`, and all provided data and configuration files. Do not skip requirements, edge cases, validations, error handling, tests, documentation, or deliverables. Follow professional senior-level engineering standards and established best practices.
- **Step-by-step execution and verification:** Follow `PLAN.md` in order and complete only one phase at a time. After each phase, thoroughly verify all changes before proceeding: run the relevant automated tests, type checks, linting, build checks, and any applicable integration or end-to-end tests. Inspect the implementation for correctness, edge cases, regressions, security issues, and compliance with `SPEC.md`. Do not proceed to the next phase unless all relevant checks pass and the current phase works as intended. Never skip checks, ignore failures, weaken tests to make them pass, or claim something works without evidence. If a check fails, investigate the root cause, fix the issue, and rerun the affected checks until they pass. If a problem cannot be resolved, explain the exact issue, its impact, and what remains unverified, then stop and ask for my approval before proceeding. After each phase, report what was implemented, which checks were run and their actual results, any remaining limitations, and whether the phase is fully verified. Wait for my explicit approval before starting the next phase. Do not confuse completing implementation with verifying correctness.
- **Git and GitHub — User-operated workflow:** Never execute Git or GitHub operations on my behalf. Do not create or switch branches, stage files, commit, push, merge, open or modify pull requests, or perform any other repository-changing operation. Instead, guide me through the workflow step by step. At each appropriate point, provide the exact commands to run, the recommended branch name, a clear commit message, and, when relevant, the complete pull request title, description, and checklist. Explain briefly what each action accomplishes and when to perform it. Clearly distinguish commands I should run from verification commands. Wait for me to confirm the results before proceeding to the next Git/GitHub step. Never assume an operation succeeded without confirmation. Keep `main` protected from direct commits, use focused commits and pull requests, and follow professional Git best practices. Avoid destructive operations and never instruct me to rewrite shared history or force-push unless there is a justified need and I explicitly approve it.
- **Git naming conventions:** Use professional, concise, descriptive branch names and commit messages that follow established Git best practices. Never include internal planning labels such as `Phase 1`, `Phase 2`, or phase numbers in branch names, commit messages, or pull request titles. Branch names should describe the change using conventional prefixes such as `feat/`, `fix/`, `refactor/`, `test/`, or `chore/`. Commit messages should follow Conventional Commits (`feat:`, `fix:`, `refactor:`, `test:`, `chore:`, `docs:`), describe the actual changes, and omit internal phase references. Keep commits focused and meaningful. Phase labels may be used in internal planning documentation only.
- **Code quality:** Prefer simple, maintainable, modular, type-safe code with clear separation of concerns. Follow established conventions for each technology, avoid unnecessary abstractions and duplication, and never hide failures or weaken tests to make them pass.
- **Testing and verification:** Add appropriate automated tests for business logic, edge cases, API contracts, and integration points. Run relevant checks after each phase and report their actual results. Never claim unverified functionality works.
- **Security and reliability:** Validate all inputs, handle errors explicitly, protect sensitive data, keep secrets out of source control, and follow secure defaults.
- **Code commenting:** Write clean, self-explanatory code. Do not add comments by default. Add comments only when they clarify non-obvious business rules, complex algorithms, important assumptions, edge cases, or the reasoning behind non-obvious decisions. Avoid redundant, excessive, or AI-style comments.
- **Documentation:** Keep `CLAUDE.md`, `PLAN.md`, API documentation, setup instructions, and other relevant documentation synchronized with the actual implementation. Document deviations from the plan and obtain approval before changing its scope or sequence.

## What is being built

A Hebrew chatbot that answers an employee's question: "what happens to my net salary if I switch car / go electric / take the large-family track / give up the car?" Full requirements are in [SPEC.md](SPEC.md) (Hebrew). It has four parts:

1. **Employee screen**: Hebrew chat (RTL). It collects salary, salary components, and deductions, and asks only for what is missing. Uploading a payslip or contract is optional. The screen shows a comparison table with a two-line plain-language explanation.
2. **Agent with tools**: value-of-use lookup, eligibility check, net calculation, and send-question-to-representative.
3. **Deterministic calculation engine + rules config**: all numbers come from code, never from the LLM. The same inputs and rules must always give the same output. Budgets, groups, and amounts are read from a config file so a pilot swaps data, not code.
4. **Representative screen**: lists open questions. When the rep answers, the employee's conversation resumes from the same point. State must survive a page refresh, so it has to be persisted.

Core rule: never guess or invent eligibility or values. If data is missing, ask the employee or escalate to the representative ("חסר לי X, שאלתי את הנציג").

## Data files (repo root)

- `קובץ הכללים לדוגמה ... (JSON).json`: the rules config, which is the source of truth for the engine. It holds group budgets (א 3500 / ב 3700 / ג 4500 / ד 5200), `chooseFrom: own_group_or_lower`, the electric bonus (`gross_up` to exactly +250 net), the family track (4+ children up to age 23, cars CAR-19/CAR-20, gap above budget split 50% employee as a net deduction), waiver rules, tax brackets, and national insurance and health rates.
- `נתוני האתגר ... (Excel).xlsx`: sheets `קטלוג רכבים` (CAR-01..CAR-20 with group, manufacturer and model codes, year, drive, list price, value of use, company cost, default employee participation), `עיסוקים` (14 occupations: group, car mandatory, waiver allowed, maintenance amount), `עובדים לדוגמה` (6 sample employees), and `חישובים` (reference results).
- `מאגר שווי שימוש ברכב 2026 ... (CSV).csv`: the Tax Authority value-of-use DB, about 78k rows, 19 columns, ~19 MB.

### CSV gotchas (verified)

- The encoding is **windows-1255 (cp1255)**, not UTF-8.
- Fields are padded with spaces, so strip every field. Codes are zero-padded strings (`01014`, `00003`). Keep them as strings.
- Lookup key: tax year + registration year + vehicle type code (column 3) + manufacturer code + model code. The commercial name alone is not enough. The same manufacturer and model code pair can appear with a different vehicle type code and be a different car (e.g. `01014/00003` is ATTO 3 with type 1 and TANG with type 2).
- The drive column header says `1-חשמלי.2-היברידי.3-פלג-אין`, but the real encoding is **0 petrol · 1 hybrid · 2 plug-in · 3 electric** (also in `valueOfUse.driveField` in the JSON).
- Value of use is the last column (`שווי שימוש`).

## Net calculation method (from the rules JSON + spec)

- Monthly, non-cumulative, 2025 tables. A credit point is worth 242 ₪. National insurance and health each have two brackets (threshold 7522, ceiling 50695).
- Pension credit: 35% of the employee pension contribution, capped at 7% of 9,500 ₪ (max 232.75 ₪, so it is the same for every sample).
- Employee pension and study-fund contributions are computed on the full gross, including commissions and bonus. The study fund is a net deduction.
- Value of use is added to the income-tax base and the national-insurance base. Employee car participation is a **net-only deduction** and does not reduce the value of use.
- Waiver maintenance allowance is taxable and not pensionable.
- The electric bonus is grossed up with no rounding so that the net rises by exactly 250. Round to the shekel only for display.
- Unused budget is never paid out.

## Reference results (use as unit tests for the engine)

From the `חישובים` sheet. Each row lists: current option → alternative = net today → net alternative (diff) | electric bonus gross | family employee share.

| Employee | Scenario | Net today | Net alt | Diff | Elec. gross | Family share |
|---|---|---:|---:|---:|---:|---:|
| E-001 נועה לוי (ג) | COROLLA CROSS → ATTO 3 | 11032 | 11693 | +661 | 440 | 0 |
| E-002 דוד כהן (ב, 5 kids) | NIRO → CARNIVAL (family) | 8600 | 5078 | -3522 | 0 | 1150 |
| E-003 רחל פרידמן (ב) | waiver 1500 → MG4 | 15047 | 13109 | -1938 | 473 | 0 |
| E-004 יוסי מזרחי (ג) | TUCSON → EV3 | 10693 | 11900 | +1207 | 440 | 0 |
| E-005 מיכל אברהם (ג) | MAZDA 3 → waiver 2000 | 14244 | 17806 | +3562 | 0 | 0 |
| E-006 אלי שמעון (ד) | OCTAVIA → MODEL 3 | 17073 | 17794 | +721 | 473 | 0 |

The sheet also gives tax and national-insurance-plus-health totals per scenario, which help when debugging mismatches. E-002's family share is (catalogue cost 6000 − group budget 3700) × 50% = 1150. It is deducted from net on top of the 500 participation.

## Deliverables (per spec)

A working Hebrew app (employee screen, representative screen, comparison view). Each alternative shows: the car or the waiver, eligibility and the reason, cost vs. budget, participation, value of use, the electric bonus or maintenance allowance, estimated net, the diff vs. today, and a two-line explanation. Also deliver source code, run instructions, a sample config with no secrets, and a short summary of what works, the limitations, and what a pilot needs.
