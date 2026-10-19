# FleetWise

A Hebrew (RTL) chatbot that tells an employee what happens to their net salary if they switch car, go electric, take the large-family track, or give up the car. See [SPEC.md](SPEC.md) for the full requirements and [PLAN.md](PLAN.md) for the phased implementation plan this repository follows.

**Status:** Phase 3 (Calculation and eligibility engine) — the rules config and
every supplied data file (value-of-use CSV, catalogue, occupations) load into
typed, validated, read-only lookups at startup (Phase 2), and a pure,
deterministic engine (`backend/app/domain/`) now computes net pay, eligibility,
and Hebrew explanations for every one of the 6 reference employees exactly.
The conversational agent, persistence/API layer, and UI screens are Phases 4-7.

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
```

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
- Frontend: http://localhost:5173

## Verifying (the gate command)

```powershell
powershell -NoProfile -File scripts\check.ps1 -Phase 3
```

`check.ps1 -Phase N` runs every check introduced at phase ≤ N, in order, and stops at the first failure. It is the single command that must exit 0 before a phase is considered complete (see `PLAN.md` §14).

Phase 1 runs: `ruff check backend`, `mypy backend\app`, `pytest backend\tests` (empty-suite placeholders, the business-literal scan, the secret scan), `npm run typecheck`, `npm run lint`, and `npm test` (Vitest) in `frontend/`.

Phase 2 adds: unit tests for the rules config schema (`app/config/`), the value-of-use CSV loader and index (`app/data/vou_csv.py`), the catalogue and occupations loaders (`app/data/catalogue.py`, `app/data/occupations.py`), current-car resolution (`app/data/vehicle_resolution.py`), and startup cross-validation (`app/data/startup_validation.py`) — all run against the real supplied data files, not fixtures. `GET /api/health` now reports `dataLoaded`, row/car/occupation counts, and any startup warnings once the FastAPI lifespan has loaded them.

Phase 3 adds: the full unit-test suite for the pure calculation engine in `app/domain/` — golden tests for all 6 reference employees (net, tax, NI+health, the electric gross-up, the family-track share), the X-series rule-derived scenarios from `PLAN.md` §10, bracket/NI/ceiling boundary tests, the eligibility matrix, exact-match tests for the Hebrew explanation templates against the reference sheet's own "why" column, typed representative-answer validation, and hypothesis property tests (determinism, monotonicity, exact electric gain). It also re-runs the suite with `--cov=app/domain --cov-branch --cov-fail-under=95` and `mypy --strict` (already enforced via the `app.domain.*` override in `backend/pyproject.toml`).

## Configuration

`config/rules.json` is the supplied rules file (`קובץ הכללים לדוגמה ... (JSON).json`) plus three additions the engine needs that were not in the original (approved in `PLAN.md` §6.2 A4-A6):

- `catalogue.vehicleTypeCode: "1"` — the catalogue has no vehicle-type code column; all 20 cars resolve to type `1` in the value-of-use CSV (verified).
- `valueOfUse.taxYear: 2026` — the CSV's tax year, needed to build the lookup key (the tax tables themselves stay 2025, per SPEC).
- `electric.eligibleDriveCodes: ["3"]` — the electric bonus applies to drive code 3 (electric) only, not 2 (plug-in).

The original file at the repo root is left untouched as a reference. A pilot replaces `config/rules.json` with real data; it never needs to touch code (DATA-10, enforced by `tests/unit/test_no_business_literals.py` once `app/domain/` exists).

## Project layout

```
backend/   FastAPI app, domain engine, persistence, agent orchestration, tests
frontend/  React + TypeScript employee and representative screens
config/    Rules configuration (business amounts live here, not in code)
docs/      API contracts (added in Phase 4)
scripts/   check.ps1 — the phase gate command
```

## Troubleshooting

**`pip install` fails with `CERTIFICATE_VERIFY_FAILED` but `npm install` works.** Some networks run a content-filtering or antivirus TLS interceptor (seen on this project's dev machine: NetFree + AVG). If `npmjs.org` is allow-listed but `pypi.org` is not, `pip` will fail TLS verification no matter which CA bundle you pass it. Allow `pypi.org` and `files.pythonhosted.org` in the filter, or run `pip install` from a network without interception, then resume from the repo root.

**`mypy` reports "Library stubs not installed for openpyxl".** `types-openpyxl` could not be installed on this dev machine due to the TLS issue above. `backend/pyproject.toml` has a `[[tool.mypy.overrides]]` entry (`module = "openpyxl.*"`, `ignore_missing_imports = true`) so the gate passes without it; install `types-openpyxl` and remove that override if your network allows it.

**`mypy` finds no errors it should, or reports errors `check.ps1` doesn't.** mypy's config-file discovery is based on the *current working directory*, not the path being checked. `check.ps1` always passes `--config-file backend\pyproject.toml` explicitly for this reason — if you run `mypy` by hand from the repo root without `--config-file`, it silently uses mypy's bare defaults (no strict override for `app/domain`, no openpyxl exemption) instead of this project's config. Run it from `backend\` instead, or always pass `--config-file`.

## Status, limitations and what a pilot needs

See [SUMMARY.md](SUMMARY.md).
