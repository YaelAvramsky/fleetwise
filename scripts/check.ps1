[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateRange(1, 11)]
    [int]$Phase
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $repoRoot "backend"
$frontendDir = Join-Path $repoRoot "frontend"
$venvPython = Join-Path $backendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Error "Backend venv not found at `"$venvPython`". Run: python -m venv backend\.venv ; .\backend\.venv\Scripts\python.exe -m pip install -e `".\backend[dev]`""
    exit 1
}

# Each step names the lowest -Phase that includes it (PLAN.md §14). Steps accumulate:
# running -Phase N re-runs every step introduced at phase <= N, so regressions from
# earlier phases are always caught.
$steps = @(
    @{ Name = "ruff (backend)"; Phase = 1; Cmd = { & $venvPython -m ruff check backend } }
    @{ Name = "mypy (backend/app)"; Phase = 1; Cmd = {
        # mypy's config discovery is based on the *current working directory*, not on
        # the path being checked, so --config-file is passed explicitly here. Without
        # it, running from the repo root silently finds no config at all (no strict
        # override for app/domain, no openpyxl exemption) instead of falling back to
        # some default - this was invisible in Phase 1 (no untyped third-party
        # imports yet) and surfaced in Phase 2 (openpyxl has no type stubs).
        & $venvPython -m mypy --config-file (Join-Path $backendDir "pyproject.toml") (Join-Path $backendDir "app")
    } }
    @{ Name = "docker compose up -d db (Phase 4 gate)"; Phase = 4; Cmd = {
        # Without this, the tests below would just skip themselves (see
        # tests/conftest.py's `postgres` marker handling) instead of actually
        # proving PER-01..05/API-01..03 - the Phase 4 gate must exercise them,
        # not silently pass by skipping. Phases 1-3 never reach this step.
        $composeFile = Join-Path $repoRoot "docker-compose.yml"
        docker compose -f $composeFile up -d db
        if ($LASTEXITCODE -ne 0) { throw "docker compose up -d db failed" }
        $healthy = $false
        for ($i = 0; $i -lt 30; $i++) {
            $json = docker compose -f $composeFile ps db --format json 2>$null
            if ($json) {
                try { $status = ($json | ConvertFrom-Json).Health } catch { $status = $null }
                if ($status -eq "healthy") { $healthy = $true; break }
            }
            Start-Sleep -Seconds 1
        }
        if (-not $healthy) {
            throw "Postgres did not report healthy within 30s (docker compose ps db)"
        }
    } }
    @{ Name = "pytest (backend)"; Phase = 1; Cmd = { & $venvPython -m pytest (Join-Path $backendDir "tests") } }
    @{ Name = "pytest --cov=app/domain (Phase 3 gate)"; Phase = 3; Cmd = {
        # Run from $backendDir so --cov's path matches the pythonpath pytest uses to
        # import app.domain (CALC-01..13 branch coverage, PLAN.md §14 Phase 3 gate).
        Push-Location $backendDir
        try {
            & $venvPython -m pytest tests --cov=app/domain --cov-branch --cov-fail-under=95
        } finally {
            Pop-Location
        }
    } }
    @{ Name = "frontend typecheck"; Phase = 1; Cmd = { npm --prefix $frontendDir run typecheck } }
    @{ Name = "frontend lint"; Phase = 1; Cmd = { npm --prefix $frontendDir run lint } }
    @{ Name = "frontend test (Vitest)"; Phase = 1; Cmd = { npm --prefix $frontendDir test } }
    @{ Name = "frontend production build (Phase 6 gate)"; Phase = 6; Cmd = { npm --prefix $frontendDir run build } }
    @{ Name = "OpenAPI export + gen:api no-diff (Phase 4 gate)"; Phase = 4; Cmd = {
        # API-01: docs/openapi.json and frontend/src/api/types.generated.ts are
        # committed files, regenerated here and compared against the committed
        # version - any backend contract change that wasn't followed by a
        # regen (and a commit of the result) fails this step.
        Push-Location $backendDir
        try {
            & $venvPython -m app.export_openapi
        } finally {
            Pop-Location
        }
        if ($LASTEXITCODE -ne 0) { throw "python -m app.export_openapi failed" }

        npm --prefix $frontendDir run gen:api
        if ($LASTEXITCODE -ne 0) { throw "npm run gen:api failed" }

        git -C $repoRoot diff --exit-code -- docs/openapi.json frontend/src/api/types.generated.ts
        if ($LASTEXITCODE -ne 0) {
            throw ("docs/openapi.json or frontend/src/api/types.generated.ts is out of date " +
                "relative to the backend API - commit the regenerated files")
        }
    } }
    @{ Name = "Playwright E2E (Phase 8 gate)"; Phase = 8; Cmd = {
        # frontend/playwright.config.ts starts its own backend (tests/e2e/server.py:
        # fleetwise_e2e database, offline scripted LLM) and a production build on
        # ports 8100/5180, so it needs the Postgres step above but no dev server.
        # One-time setup: npx --prefix frontend playwright install chromium
        npm --prefix $frontendDir run test:e2e
    } }
)

foreach ($step in $steps) {
    if ($step.Phase -gt $Phase) { continue }

    Write-Host ""
    Write-Host "==> $($step.Name)" -ForegroundColor Cyan
    & $step.Cmd
    if ($LASTEXITCODE -ne 0) {
        Write-Host ""
        Write-Error "FAILED: $($step.Name) (exit $LASTEXITCODE)"
        exit $LASTEXITCODE
    }
}

Write-Host ""
Write-Host "All checks passed for -Phase $Phase." -ForegroundColor Green
exit 0
