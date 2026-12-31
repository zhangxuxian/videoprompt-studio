#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

RUNTIME_DIR="$SCRIPT_DIR/.run"
API_PID_FILE="$RUNTIME_DIR/api.pid"
WEB_PID_FILE="$RUNTIME_DIR/web.pid"

stop_native() {
  for pid_file in "$API_PID_FILE" "$WEB_PID_FILE"; do
    if [[ -f "$pid_file" ]]; then
      pid="$(cat "$pid_file" 2>/dev/null || true)"
      if [[ "$pid" =~ ^[0-9]+$ ]]; then kill "$pid" 2>/dev/null || true; fi
      rm -f "$pid_file"
    fi
  done
}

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
  stop_native
  printf '%s\n' "Native services stopped."
  exit 0
fi

PYTHON="${PYTHON:-$SCRIPT_DIR/.venv/bin/python}"
if [[ ! -x "$PYTHON" ]]; then
  printf '%s\n' "Native mode requires .venv/bin/python. Create the virtual environment and install backend/requirements.txt first." >&2
  exit 1
fi

mkdir -p "$RUNTIME_DIR"
stop_native
"$PYTHON" backend/run.py & API_PID=$!
"$PYTHON" -m http.server 5173 --bind 127.0.0.1 & WEB_PID=$!
printf '%s\n' "$API_PID" > "$API_PID_FILE"
printf '%s\n' "$WEB_PID" > "$WEB_PID_FILE"
cleanup() { kill "$API_PID" "$WEB_PID" 2>/dev/null || true; rm -f "$API_PID_FILE" "$WEB_PID_FILE"; }
trap cleanup EXIT INT TERM
api_ready=0
web_ready=0
for _ in {1..30}; do
  if [[ "$api_ready" -eq 0 ]] && "$PYTHON" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)" >/dev/null 2>&1; then api_ready=1; fi
  if [[ "$web_ready" -eq 0 ]] && "$PYTHON" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5173/', timeout=2)" >/dev/null 2>&1; then web_ready=1; fi
  if [[ "$api_ready" -eq 1 && "$web_ready" -eq 1 ]]; then break; fi
  sleep 1
done
if [[ "$api_ready" -ne 1 ]]; then
  printf '%s\n' "API did not become ready at http://127.0.0.1:8000/health" >&2
  exit 1
fi
if [[ "$web_ready" -ne 1 ]]; then
  printf '%s\n' "Web did not become ready at http://127.0.0.1:5173/" >&2
  exit 1
fi
printf '%s\n' "VideoPrompt Studio is running at http://127.0.0.1:5173"
printf '%s\n' "API docs are available at http://127.0.0.1:8000/docs"
wait "$API_PID" "$WEB_PID"
