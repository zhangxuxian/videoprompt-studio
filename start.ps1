[CmdletBinding()]
param(
  [switch]$Down
)

$ErrorActionPreference = "Stop"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  throw "Docker is required. Install and start Docker Desktop, then try again."
}

Push-Location -LiteralPath $PSScriptRoot
try {
  if ($Down) {
    & docker compose down
  } else {
    & docker compose up --build
  }
  $exitCode = $LASTEXITCODE
} finally {
  Pop-Location
}

exit $exitCode
