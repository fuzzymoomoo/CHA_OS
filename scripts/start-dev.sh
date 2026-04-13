#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

(
  cd "$ROOT/apps/chaos-capture"
  python3 -m venv .venv
  source .venv/bin/activate
  pip install -r requirements.txt
  python -m chaos_capture.main
) &

(
  cd "$ROOT/apps/chaos-brain"
  python3 -m venv .venv
  source .venv/bin/activate
  pip install -r requirements.txt
  python -m chaos_brain.main
) &

(
  cd "$ROOT/apps/chaos-capture"
  source .venv/bin/activate
  python -m chaos_capture.voice_service
) &

cd "$ROOT/apps/chaos-hub"
npm install
npm run compile

echo "Launch 'Run CHA_OS Hub' from VS Code."
wait
