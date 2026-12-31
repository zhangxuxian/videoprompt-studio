[CmdletBinding()]
param(
  [switch]$Docker,
  [switch]$Down
)

$ErrorActionPreference = "Stop"
Push-Location -LiteralPath $PSScriptRoot
try {
  if ($Docker) {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
      throw "Docker is required for -Docker. Install and start Docker Desktop, then try again."
    }
    if ($Down) { & docker compose down } else { & docker compose up --build }
    exit $LASTEXITCODE
  }

  $python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
  if (-not (Test-Path -LiteralPath $python)) {
    throw "Native mode requires .venv\Scripts\python.exe. Create the virtual environment and install backend\requirements.txt first."
  }
  if ($Down) { Write-Host "Native services stop when their terminal processes exit."; exit 0 }

  $api = Start-Process -FilePath $python -ArgumentList "backend\run.py" -WorkingDirectory $PSScriptRoot -NoNewWindow -PassThru
  $web = Start-Process -FilePath $python -ArgumentList "-m", "http.server", "5173", "--bind", "127.0.0.1" -WorkingDirectory $PSScriptRoot -NoNewWindow -PassThru
  try {
    $ready = $false
    1..30 | ForEach-Object {
      if (-not $ready) {
        try { Invoke-WebRequest -Uri "http://127.0.0.1:8000/health" -UseBasicParsing -TimeoutSec 2 | Out-Null; $ready = $true } catch { Start-Sleep -Seconds 1 }
      }
    }
    if (-not $ready) { throw "API did not become ready at http://127.0.0.1:8000/health" }
    Write-Host "VideoPrompt Studio is running"
    Write-Host "Web: http://127.0.0.1:5173"
    Write-Host "API: http://127.0.0.1:8000/docs"
    Write-Host "Press Enter to stop both services."
    [Console]::ReadLine() | Out-Null
  } finally {
    Stop-Process -Id $api.Id, $web.Id -Force -ErrorAction SilentlyContinue
  }
} finally {
  Pop-Location
}
