# FleetWise

A Hebrew (RTL) chatbot that tells an employee what happens to their net salary if they switch car, go electric, take the large-family track, or give up the car. See [SPEC.md](SPEC.md) for the full requirements and [PLAN.md](PLAN.md) for the phased implementation plan this repository follows.

**Status:** Phase 1 (Foundations) — a runnable skeleton with quality tooling. No business logic yet.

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
powershell -NoProfile -File scripts\check.ps1 -Phase 1
```

`check.ps1 -Phase N` runs every check introduced at phase ≤ N, in order, and stops at the first failure. It is the single command that must exit 0 before a phase is considered complete (see `PLAN.md` §14).

Phase 1 runs: `ruff check backend`, `mypy backend\app`, `pytest backend\tests` (empty-suite placeholders, the business-literal scan, the secret scan), `npm run typecheck`, `npm run lint`, and `npm test` (Vitest) in `frontend/`.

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

## Status, limitations and what a pilot needs

See [SUMMARY.md](SUMMARY.md).
