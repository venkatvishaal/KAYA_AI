# One-step setup on Windows:  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
# Creates .venv, installs the app, writes .env with a random database password, starts PostgreSQL
# (Docker if available, otherwise your local Postgres via scripts\setup_db.py), creates the tables and
# loads the shipped model-answer cache, so the demo and evaluation run without any API quota.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

function Step($msg) { Write-Host "`n== $msg" -ForegroundColor Cyan }
function Write-Utf8($path, $lines) { [IO.File]::WriteAllLines((Join-Path (Get-Location) $path), $lines, (New-Object Text.UTF8Encoding $false)) }

Step "Python 3.12+"
if (Get-Command py -ErrorAction SilentlyContinue) { $pyExe = "py"; $pyArgs = @("-3.12") } else { $pyExe = "python"; $pyArgs = @() }
& $pyExe @pyArgs -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"
if ($LASTEXITCODE -ne 0) { throw "Python 3.12 or newer is required (https://www.python.org/downloads/)" }

Step "Virtual environment and dependencies"
if (-not (Test-Path .venv)) { & $pyExe @pyArgs -m venv .venv }
.venv\Scripts\python -m pip install --quiet --upgrade pip
.venv\Scripts\python -m pip install --quiet -e ".[dev]"
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

Step ".env"
if (Test-Path .env) {
    Write-Host ".env exists; leaving it unchanged"
} else {
    $pw = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 24 | ForEach-Object { [char]$_ })
    $envLines = (Get-Content .env.example) -replace "CHANGE_ME", $pw
    $key = Read-Host "Gemini API key from https://aistudio.google.com (Enter to skip: cached answers only)"
    if ($key) { $envLines = $envLines -replace "^GEMINI_API_KEYS=.*", "GEMINI_API_KEYS=$key" }
    Write-Utf8 ".env" $envLines
    Write-Host ".env created with a random database password (never commit .env)"
}

Step "PostgreSQL"
# Native commands' stderr must not stop the script in Windows PowerShell 5.1, so probes run with "Continue".
function Test-Quiet([scriptblock]$cmd) { $ErrorActionPreference = "Continue"; & $cmd *> $null; return ($LASTEXITCODE -eq 0) }
$portBusy = [bool](Get-NetTCPConnection -LocalPort 5432 -State Listen -ErrorAction SilentlyContinue)
if (Test-Quiet { .venv\Scripts\python -c "from amber.core import db; db.connect().close()" }) {
    Write-Host "DATABASE_URL in .env already connects; nothing to create"
} elseif (-not $portBusy -and (Get-Command docker -ErrorAction SilentlyContinue) -and (Test-Quiet { docker info })) {
    docker compose up -d --wait
    if ($LASTEXITCODE -ne 0) { throw "docker compose failed" }
} elseif ($portBusy) {
    Write-Host "A PostgreSQL server is running on port 5432; creating the amber role and database in it"
    Write-Host "(asks for its superuser password once; it isn't stored)"
    .venv\Scripts\python scripts\setup_db.py
    if ($LASTEXITCODE -ne 0) { throw "database setup failed" }
} else {
    throw "No database: start Docker Desktop and re-run this script, or install PostgreSQL 18 (https://www.postgresql.org/download/)"
}

Step "Tables and cached model answers"
.venv\Scripts\python -m amber migrate
if ($LASTEXITCODE -ne 0) { throw "migrate failed" }

Step "Done. Next:"
Write-Host "  .venv\Scripts\python -m amber demo                     # both showcase jobs"
Write-Host "  .venv\Scripts\python -m eval.run --project alpha --cache-only"
Write-Host "  .venv\Scripts\python -m pytest"
Write-Host "  .venv\Scripts\streamlit run dashboard/app.py"
