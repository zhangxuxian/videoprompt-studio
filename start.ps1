[CmdletBinding()]
param(
  [switch]$Docker,
  [switch]$Down
)

$ErrorActionPreference = "Stop"
Push-Location -LiteralPath $PSScriptRoot
try {
  $runtimeDir = Join-Path $PSScriptRoot ".run"
  $apiPidFile = Join-Path $runtimeDir "api.pid"
  $webPidFile = Join-Path $runtimeDir "web.pid"

  function Stop-NativeServices {
    foreach ($pidFile in @($apiPidFile, $webPidFile)) {
      if (Test-Path -LiteralPath $pidFile) {
        $pidText = (Get-Content -LiteralPath $pidFile -Raw).Trim()
        $processId = 0
        if ([int]::TryParse($pidText, [ref]$processId)) {
          Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue
        }
        Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
      }
    }
  }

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
  if ($Down) {
    Stop-NativeServices
    Write-Host "Native services stopped."
    exit 0
  }

  New-Item -ItemType Directory -Path $runtimeDir -Force | Out-Null
  Stop-NativeServices

  $api = Start-Process -FilePath $python -ArgumentList "backend\run.py" -WorkingDirectory $PSScriptRoot -NoNewWindow -PassThru
  $web = Start-Process -FilePath $python -ArgumentList "-m", "http.server", "5173", "--bind", "127.0.0.1" -WorkingDirectory $PSScriptRoot -NoNewWindow -PassThru
  Set-Content -LiteralPath $apiPidFile -Value $api.Id -NoNewline
  Set-Content -LiteralPath $webPidFile -Value $web.Id -NoNewline
  try {
    $apiReady = $false
    $webReady = $false
    1..30 | ForEach-Object {
      if (-not $apiReady) { try { Invoke-WebRequest -Uri "http://127.0.0.1:8000/health" -UseBasicParsing -TimeoutSec 2 | Out-Null; $apiReady = $true } catch {} }
      if (-not $webReady) { try { Invoke-WebRequest -Uri "http://127.0.0.1:5173/" -UseBasicParsing -TimeoutSec 2 | Out-Null; $webReady = $true } catch {} }
      if (-not ($apiReady -and $webReady)) { Start-Sleep -Seconds 1 }
    }
    if (-not $apiReady) { throw "API did not become ready at http://127.0.0.1:8000/health" }
    if (-not $webReady) { throw "Web did not become ready at http://127.0.0.1:5173/" }
    Write-Host "VideoPrompt Studio is running"
    Write-Host "Web: http://127.0.0.1:5173"
    Write-Host "API: http://127.0.0.1:8000/docs"
    Write-Host "Press Enter to stop both services."
    [Console]::ReadLine() | Out-Null
  } finally {
    Stop-Process -Id $api.Id, $web.Id -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $apiPidFile, $webPidFile -Force -ErrorAction SilentlyContinue
  }
} finally {
  Pop-Location
}
