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
    @{ Name = "pytest (backend)"; Phase = 1; Cmd = { & $venvPython -m pytest (Join-Path $backendDir "tests") } }
    @{ Name = "frontend typecheck"; Phase = 1; Cmd = { npm --prefix $frontendDir run typecheck } }
    @{ Name = "frontend lint"; Phase = 1; Cmd = { npm --prefix $frontendDir run lint } }
    @{ Name = "frontend test (Vitest)"; Phase = 1; Cmd = { npm --prefix $frontendDir test } }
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
