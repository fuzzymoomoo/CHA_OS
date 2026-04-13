$Root = Split-Path -Parent $PSScriptRoot

Write-Host "Starting CHA_OS Capture..."
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$Root/apps/chaos-capture'; if (-not (Test-Path .venv)) { python -m venv .venv }; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt; python -m chaos_capture.main"

Write-Host "Starting CHA_OS Brain..."
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$Root/apps/chaos-brain'; if (-not (Test-Path .venv)) { python -m venv .venv }; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt; python -m chaos_brain.main"

Write-Host "Starting CHA_OS Voice..."
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$Root/apps/chaos-capture'; if (-not (Test-Path .venv)) { python -m venv .venv }; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt; python -m chaos_capture.voice_service"

Write-Host "Preparing CHA_OS Hub..."
Set-Location "$Root/apps/chaos-hub"
npm install
npm run compile
Write-Host "Now launch 'Run CHA_OS Hub' from VS Code."
