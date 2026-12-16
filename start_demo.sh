#!/usr/bin/env bash
# One-command local launcher for the Bilingual PHQ-9 Voice Screening Demo
# Starts FastAPI backend (port 8000) + React Vite frontend (port 5173).
# Research demo only — NOT a clinical diagnosis tool.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [[ ! -x "$ROOT_DIR/.venv/bin/python" ]]; then
  echo "Error: Python virtualenv not found at .venv/. Run:"
  echo "  python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exit 1
fi

if [[ ! -d "$ROOT_DIR/frontend/node_modules" ]]; then
  echo "Installing frontend dependencies..."
  (cd "$ROOT_DIR/frontend" && npm install)
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "Warning: ffmpeg not found on PATH. Browser voice recordings (webm/mp4) require ffmpeg."
  echo "  macOS: brew install ffmpeg   |   Ubuntu/Debian: sudo apt install ffmpeg"
fi

# Configure temporary local dev reviewer credentials ONLY if not already set in env
if [[ -z "${REVIEWER_AUTH_SECRET:-}" || -z "${REVIEWER_PASSWORD_HASH:-}" ]]; then
  DEV_PASS="demo-reviewer-2026"
  export REVIEWER_AUTH_SECRET="$("$ROOT_DIR/.venv/bin/python" -c "import secrets; print(secrets.token_hex(32))")"
  export REVIEWER_PASSWORD_HASH="$("$ROOT_DIR/.venv/bin/python" -c "from app.auth import hash_password; print(hash_password('$DEV_PASS'))")"
  echo "==================================================================="
  echo "Using temporary local reviewer credentials (in-memory env only):"
  echo "  Reviewer Portal : http://127.0.0.1:5173/reviewer"
  echo "  Password        : $DEV_PASS"
  echo "  (Set REVIEWER_PASSWORD_HASH & REVIEWER_AUTH_SECRET to override.)"
  echo "==================================================================="
fi

export PHQ9_PRELOAD_MODELS="${PHQ9_PRELOAD_MODELS:-1}"

BACKEND_PID=""
FRONTEND_PID=""

cleanup() {
  echo ""
  echo "Stopping backend and frontend..."
  [[ -n "$FRONTEND_PID" ]] && kill "$FRONTEND_PID" 2>/dev/null || true
  [[ -n "$BACKEND_PID" ]] && kill "$BACKEND_PID" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Starting FastAPI backend on http://127.0.0.1:8000 (PHQ9_PRELOAD_MODELS=$PHQ9_PRELOAD_MODELS)..."
"$ROOT_DIR/.venv/bin/uvicorn" app.api:app --host 127.0.0.1 --port 8000 &
BACKEND_PID=$!

echo "Starting React frontend on http://127.0.0.1:5173..."
(cd "$ROOT_DIR/frontend" && npm run dev -- --host 127.0.0.1 --port 5173) &
FRONTEND_PID=$!

echo ""
echo "Respondent Demo : http://127.0.0.1:5173"
echo "Reviewer Portal : http://127.0.0.1:5173/reviewer"
echo "API Docs        : http://127.0.0.1:8000/docs"
echo "Press Ctrl+C to stop both servers."
echo ""

wait
