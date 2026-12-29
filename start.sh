#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if ! command -v docker >/dev/null 2>&1; then
  printf '%s\n' "Docker is required. Install and start Docker, then try again." >&2
  exit 1
fi

if [[ "${1:-}" == "down" ]]; then
  exec docker compose down
fi

exec docker compose up --build
