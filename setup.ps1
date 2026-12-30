#Requires -Version 5.1
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

function Write-Info($msg) { Write-Host $msg -ForegroundColor Cyan }
function Write-Ok($msg) { Write-Host $msg -ForegroundColor Green }
function Write-Warn($msg) { Write-Host $msg -ForegroundColor Yellow }

Write-Info "Checking Python 3.10+..."
$python = $null
foreach ($candidate in @("py -3", "python", "python3")) {
    try {
        $versionText = Invoke-Expression "$candidate -c `"import sys; print(sys.version.split()[0])`""
        if ($LASTEXITCODE -eq 0 -and $versionText) {
            $parts = $versionText.Trim().Split(".")
            $major = [int]$parts[0]
            $minor = [int]$parts[1]
            if ($major -gt 3 -or ($major -eq 3 -and $minor -ge 10)) {
                $python = $candidate
                Write-Ok "Found Python $versionText via '$candidate'"
                break
            }
        }
    } catch {
        continue
    }
}
if (-not $python) {
    throw "Python 3.10 or newer is required."
}

if (-not (Test-Path ".\.venv")) {
    Write-Info "Creating .venv..."
    Invoke-Expression "$python -m venv .venv"
}

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    throw "Virtualenv python not found at $venvPython"
}

Write-Info "Upgrading pip and installing requirements..."
& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -r requirements.txt

if (-not (Test-Path ".\.env")) {
    Copy-Item ".\.env.example" ".\.env"
    Write-Ok "Copied .env.example to .env"
} else {
    Write-Info ".env already exists; leaving it unchanged"
}

New-Item -ItemType Directory -Force -Path ".\data\memory\workspaces" | Out-Null
New-Item -ItemType Directory -Force -Path ".\data\memory\daily" | Out-Null
Write-Ok "Ensured data/memory directories"

Write-Info "Checking Ollama at http://localhost:11434 (never pulls models)..."
try {
    $tags = Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -TimeoutSec 3
    $names = @()
    foreach ($model in $tags.models) {
        if ($model.name) { $names += $model.name }
    }
    if ($names.Count -eq 0) {
        Write-Warn "Ollama is reachable but no models are installed. Pull a tag yourself; this script will not run ollama pull."
    } else {
        Write-Ok "Installed Ollama tags:"
        $names | ForEach-Object { Write-Host "  - $_" }
        Write-Info "Set OLLAMA_MODEL in .env or pick a tag in the Settings UI."
    }
} catch {
    Write-Warn "Ollama is not reachable at http://localhost:11434. Start Ollama, then re-run this script or open the app."
}

Write-Ok "Setup complete. Start the app with .\run.ps1"
