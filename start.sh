#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [[ "${1:-}" == "--docker" ]]; then
  shift
  if ! command -v docker >/dev/null 2>&1; then
    printf '%s\n' "Docker is required for --docker." >&2
    exit 1
  fi
  if [[ "${1:-}" == "down" ]]; then exec docker compose down; fi
  exec docker compose up --build
fi

if [[ "${1:-}" == "down" ]]; then
  printf '%s\n' "Native services stop when their terminal processes exit."
  exit 0
fi

PYTHON="${PYTHON:-$SCRIPT_DIR/.venv/bin/python}"
if [[ ! -x "$PYTHON" ]]; then
  printf '%s\n' "Native mode requires .venv/bin/python. Create the virtual environment and install backend/requirements.txt first." >&2
  exit 1
fi

"$PYTHON" backend/run.py & API_PID=$!
"$PYTHON" -m http.server 5173 --bind 127.0.0.1 & WEB_PID=$!
cleanup() { kill "$API_PID" "$WEB_PID" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
ready=0
for _ in {1..30}; do
  if "$PYTHON" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)" >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 1
done
if [[ "$ready" -ne 1 ]]; then
  printf '%s\n' "API did not become ready at http://127.0.0.1:8000/health" >&2
  exit 1
fi
printf '%s\n' "VideoPrompt Studio is running at http://127.0.0.1:5173"
printf '%s\n' "API docs are available at http://127.0.0.1:8000/docs"
wait "$API_PID" "$WEB_PID"
