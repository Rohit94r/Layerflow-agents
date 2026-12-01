<#
  Aentazo — one-time local setup on Windows (PowerShell 5.1 or 7). Safe to re-run.

    powershell -ExecutionPolicy Bypass -File scripts\setup-local.ps1      (from the repo root)
    pnpm setup:win                                                          (same thing)

  What it does:
    1. checks Python 3.12+, Node 20+, pnpm and Ollama
    2. pulls the three models (qwen2.5 3B fast, qwen2.5 7B writer, nomic-embed-text) if they are missing
    3. creates apps\api\.venv and installs the API (pip install -e ".[dev]")
    4. creates apps\api\.env and asks for the Neon connection string + the admin login; generates the secrets
    5. runs the database migrations on Neon, bootstrap and the agent registry check (doctor)
    6. optionally creates the CollegeApplier sample project
    7. installs the dashboard dependencies (pnpm install)
  Then start everything with:  pnpm dev
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Api = Join-Path $Root "apps\api"
$EnvFile = Join-Path $Api ".env"
$EnvExample = Join-Path $Api ".env.example"
$VenvPy = Join-Path $Api ".venv\Scripts\python.exe"
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

function Say($msg) { Write-Host ""; Write-Host "==> $msg" -ForegroundColor Cyan }
function Ok($msg) { Write-Host "   OK  $msg" -ForegroundColor Green }
function Warn($msg) { Write-Host "   !   $msg" -ForegroundColor Yellow }
function Fail($msg) { Write-Host ""; Write-Host "ERROR: $msg" -ForegroundColor Red; exit 1 }
function Has($cmd) { return [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
# Run a native probe without letting its stderr stop the script (Windows PowerShell 5.1 treats redirected stderr as
# an error when $ErrorActionPreference is Stop). Returns $true when the command exits with 0.
function Probe([scriptblock]$block) {
  $old = $ErrorActionPreference
  $ErrorActionPreference = "Continue"
  try { & $block 2>$null | Out-Null; return ($LASTEXITCODE -eq 0) } catch { return $false } finally { $ErrorActionPreference = $old }
}
function Assert-ExitCode($what) { if ($LASTEXITCODE -ne 0) { Fail "$what failed (exit code $LASTEXITCODE). Read the lines above." } }

function New-Secret([int]$bytes) {
  $buf = New-Object byte[] $bytes
  $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
  $rng.GetBytes($buf)
  $rng.Dispose()
  return $buf
}
function New-AppSecret { return ([Convert]::ToBase64String((New-Secret 48)) -replace '[^A-Za-z0-9]', '').Substring(0, 56) }
# Fernet key = urlsafe base64 of 32 random bytes (44 characters, with "=" padding)
function New-FernetKey { return [Convert]::ToBase64String((New-Secret 32)).Replace('+', '-').Replace('/', '_') }

function Get-EnvValue([string]$key) {
  if (-not (Test-Path $EnvFile)) { return "" }
  foreach ($line in [System.IO.File]::ReadAllLines($EnvFile)) {
    if ($line -match "^\s*$([regex]::Escape($key))=(.*)$") { return $Matches[1].Trim().Trim("'").Trim('"') }
  }
  return ""
}
function Set-EnvValue([string]$key, [string]$value) {
  $lines = New-Object System.Collections.Generic.List[string]
  $found = $false
  foreach ($line in [System.IO.File]::ReadAllLines($EnvFile)) {
    if ($line -match "^\s*$([regex]::Escape($key))=") { $lines.Add("$key=$value"); $found = $true } else { $lines.Add($line) }
  }
  if (-not $found) { $lines.Add("$key=$value") }
  [System.IO.File]::WriteAllLines($EnvFile, $lines, $Utf8NoBom)
}

# ------------------------------------------------------------------ 1. tools
Say "Checking tools"
$Python = $null
if (Has "py") {
  if (Probe { & py -3.12 -c "import sys" }) { $Python = @("py", "-3.12") }
  elseif (Probe { & py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)" }) { $Python = @("py", "-3") }
}
if (-not $Python -and (Has "python")) {
  if (Probe { & python -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)" }) { $Python = @("python") }
}
if (-not $Python) { Fail "Python 3.12 or newer is required: https://www.python.org/downloads/ (tick 'Add python.exe to PATH')" }
$pyExe = $Python[0]
$pyArgs = @()
if ($Python.Length -gt 1) { $pyArgs = $Python[1..($Python.Length - 1)] }
Ok ("Python " + (& $pyExe @pyArgs -c "import platform; print(platform.python_version())"))

if (-not (Has "node")) { Fail "Node.js 20 or newer is required: https://nodejs.org/" }
$nodeMajor = [int]((& node -v).TrimStart('v').Split('.')[0])
if ($nodeMajor -lt 20) { Fail "Node.js 20 or newer is required (found $(& node -v))" }
Ok "Node $(& node -v)"

if (-not (Has "pnpm")) {
  Warn "pnpm not found: enabling it through corepack"
  Probe { & corepack enable } | Out-Null
  if (-not (Has "pnpm")) { & npm install -g pnpm; Assert-ExitCode "npm install -g pnpm" }
}
Ok "pnpm $(& pnpm -v)"

if (-not (Has "ollama")) { Fail "Ollama is required: https://ollama.com/download (start it, then re-run this script)" }
Ok "Ollama installed"

# ----------------------------------------------------------------- 2. models
Say "Models (Ollama)"
if (-not (Probe { & ollama list })) { Fail "Ollama is not running. Start the Ollama app (or run 'ollama serve'), then re-run this script." }
$listed = (& ollama list | Out-String)
foreach ($m in @("qwen2.5:3b-instruct", "qwen2.5:7b-instruct", "nomic-embed-text")) {
  if ($listed -match [regex]::Escape($m)) {
    Ok "$m already pulled"
  } else {
    Write-Host "   pulling $m (this can take a while)..."
    & ollama pull $m; Assert-ExitCode "ollama pull $m"
    Ok "$m pulled"
  }
}

# ------------------------------------------------------------------- 3. venv
Say "API environment (apps\api\.venv)"
Push-Location $Api
try {
  if (-not (Test-Path $VenvPy)) {
    & $pyExe @pyArgs -m venv .venv; Assert-ExitCode "python -m venv"
    Ok "virtual environment created"
  } else { Ok "virtual environment exists" }
  & $VenvPy -m pip install --upgrade pip --quiet; Assert-ExitCode "pip upgrade"
  & $VenvPy -m pip install -e ".[dev]" --quiet; Assert-ExitCode "pip install"
  Ok "API installed"
} finally { Pop-Location }

# -------------------------------------------------------------------- 4. .env
Say "Settings (apps\api\.env)"
if (-not (Test-Path $EnvFile)) {
  Copy-Item $EnvExample $EnvFile
  Ok ".env created from .env.example"
} else { Ok ".env exists (only empty values are filled in)" }

if (-not (Get-EnvValue "DATABASE_URL")) {
  Write-Host "   Paste your Neon POOLED connection string (Neon console -> Connect -> 'Pooled connection')."
  Write-Host "   Type 'sqlite' instead to use a local SQLite file without Neon."
  $db = Read-Host "   DATABASE_URL"
  if ($db -eq "sqlite") { $db = "sqlite+aiosqlite:///./aentazo.db" }
  elseif ($db -notmatch '^postgres') { Fail "That does not look like a Neon connection string (it should start with postgresql://)" }
  Set-EnvValue "DATABASE_URL" "'$db'"
  if ($db -match '^postgres') {
    $direct = Read-Host "   Neon DIRECT connection string for migrations (optional, Enter to skip)"
    if ($direct) { Set-EnvValue "DATABASE_URL_DIRECT" "'$direct'" }
  }
  Ok "database set"
} else { Ok "DATABASE_URL already set" }

if (-not (Get-EnvValue "ADMIN_EMAIL")) {
  $email = Read-Host "   Admin email (your dashboard login)"
  Set-EnvValue "ADMIN_EMAIL" $email
}
if (-not (Get-EnvValue "ADMIN_PASSWORD")) {
  while ($true) {
    $secure = Read-Host "   Admin password (10+ characters, no single quote)" -AsSecureString
    $plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
    if ($plain.Length -ge 10 -and $plain -notmatch "'") { break }
    Warn "too short or contains a single quote; try again"
  }
  Set-EnvValue "ADMIN_PASSWORD" "'$plain'"
}
if (-not (Get-EnvValue "APP_SECRET_KEY")) { Set-EnvValue "APP_SECRET_KEY" (New-AppSecret); Ok "APP_SECRET_KEY generated" }
if (-not (Get-EnvValue "TOKEN_ENCRYPTION_KEY")) { Set-EnvValue "TOKEN_ENCRYPTION_KEY" (New-FernetKey); Ok "TOKEN_ENCRYPTION_KEY generated" }

# --------------------------------------------------------- 5. database + checks
Say "Database migrations, bootstrap and agent registry check"
Push-Location $Api
try {
  & $VenvPy -m aentazo.cli migrate; Assert-ExitCode "migrate (check DATABASE_URL / DATABASE_URL_DIRECT)"
  Ok "database schema up to date"
  & $VenvPy -m aentazo.cli bootstrap; Assert-ExitCode "bootstrap"
  Ok "home workspace + admin ready"
  & $VenvPy -m aentazo.cli doctor
  if ($LASTEXITCODE -ne 0) { Warn "the agent registry reported problems (see above); the app still starts" } else { Ok "agent registry OK" }

  # ------------------------------------------------------------- 6. sample
  $answer = Read-Host "   Create the CollegeApplier sample project (SEO Room + Lead Room, SAMPLE-labelled data)? [y/N]"
  if ($answer -match '^[Yy]') {
    & $VenvPy -m aentazo.cli seed-sample; Assert-ExitCode "seed-sample"
    Ok "CollegeApplier created (switch workspace in the dashboard)"
  }
} finally { Pop-Location }

# ---------------------------------------------------------------- 7. dashboard
Say "Dashboard dependencies (pnpm install)"
Push-Location $Root
try { & pnpm install; Assert-ExitCode "pnpm install" } finally { Pop-Location }
Ok "dashboard ready"

Say "Done"
Write-Host @"

   Start everything:   pnpm dev
   Dashboard:          http://localhost:3000   (log in with ADMIN_EMAIL / ADMIN_PASSWORD from apps\api\.env)
   API health:         http://localhost:8000/api/v1/health
   Tests (offline):    cd apps\api; .\.venv\Scripts\python -m pytest
   Guide:              docs\setup\local-dev.md

"@
