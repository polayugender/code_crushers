# One-command live demo launcher for ContentMemory (Windows PowerShell)
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoRoot

if (-not (Test-Path ".env")) {
    Write-Error "Missing .env file. Copy .env.example to .env and add HINDSIGHT_API_KEY and GROQ_API_KEY."
    exit 1
}

$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    Write-Host "Creating virtual environment and installing dependencies..."
    python -m venv .venv
    & $PythonExe -m pip install -r requirements.txt
}

Write-Host "Launching ContentMemory Streamlit Demo..."
& $PythonExe -m streamlit run app.py
