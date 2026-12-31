#!/usr/bin/env bash
# Run every check. Backend and frontend share nothing, so they run side by side.
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

backend() (
  set -e
  cd "$ROOT/backend"
  uv sync -q
  uv run ruff format --check --config pyproject.toml . ../demo
  uv run ruff check --config pyproject.toml . ../demo
  uv run pytest -n auto
)

frontend() (
  set -e
  cd "$ROOT/frontend"
  [[ -d node_modules ]] || npm ci --silent
  npm run --silent check
  npm run --silent test
  npm run --silent build
)

out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
backend >"$out/backend" 2>&1 & b=$!
frontend >"$out/frontend" 2>&1 & f=$!
status=0
wait "$b" || status=1
wait "$f" || status=1
echo "== backend"; cat "$out/backend"
echo "== frontend"; cat "$out/frontend"
[[ $status == 0 ]] && echo "All checks passed." || echo "FAILED"
exit "$status"
