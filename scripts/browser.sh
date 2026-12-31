#!/usr/bin/env bash
# Use the application in the installed Google Chrome, on the invented family.
# Not part of test.sh: a machine may have no browser.
#   without option   the whole check, its parts side by side
#   PART...          only these: fan person editing documents reading portraits places reach news
#                    research flow timeline theme
#   --speed          images per second while moving, on a large invented tree
#   --pictures DIR   the pictures of the sheet
# PORT is the first port, AT_ONCE how many parts run together.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${PORT:-8299}"
# The longest first. Those that draw maps take the whole machine: at the end, alone.
PARTS=(documents portraits person editing reading news research timeline fan flow theme places reach)
MAPS=" theme places reach "
folder="$(mktemp -d)"
trap 'rm -rf "$folder"' EXIT

npm --prefix "$ROOT/frontend" run --silent build >/dev/null
export GENEACINE_DATA="$folder/data" GENEACINE_MEDIA="$ROOT/demo/media"
cd "$ROOT/backend"
uv sync -q
.venv/bin/geneacine importer "$ROOT/demo/famille.gramps" >/dev/null
"$ROOT/scripts/demo_ready.sh" >/dev/null

# A server and a copy of the tree for each: what a part writes is not seen by another.
run() (
  port="$1" own="$folder/$1"
  shift
  cp -r "$folder/data" "$own"
  GENEACINE_DATA="$own" .venv/bin/uvicorn --factory geneacine.app:create_app \
    --host 127.0.0.1 --port "$port" --log-level warning & server=$!
  trap 'kill "$server" 2>/dev/null || true' EXIT
  for _ in {1..100}; do
    curl -sf "http://127.0.0.1:$port/api/health" >/dev/null && break
    sleep 0.2
  done
  GENEACINE_DATA="$own" node "$ROOT/frontend/browser/try.mjs" "http://127.0.0.1:$port" "$@"
)

if [[ "${1:-}" == --speed ]]; then
  run "$PORT" --speed
elif [[ "${1:-}" == --pictures ]]; then
  run "$PORT" --pictures "$(realpath -m "$2")"
else
  [[ $# -gt 0 ]] && PARTS=("$@")
  status=0
  for at in "${!PARTS[@]}"; do
    [[ $MAPS == *" ${PARTS[at]} "* ]] && most=1 || most="${AT_ONCE:-3}"
    while (($(jobs -rp | wc -l) >= most)); do wait -n || status=1; done
    run "$((PORT - at))" "${PARTS[at]}" >"$folder/${PARTS[at]}.log" 2>&1 &
  done
  # Each one is waited for: a failure is never lost.
  while (($(jobs -p | wc -l) > 0)); do wait -n || status=1; jobs >/dev/null; done
  for part in "${PARTS[@]}"; do echo "== $part"; cat "$folder/$part.log"; done
  [[ $status == 0 ]] && echo "Browser check passed." || echo "FAILED"
  exit "$status"
fi
