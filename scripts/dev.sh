#!/usr/bin/env bash
# Build the interface and serve the app on this machine only, with the invented
# family. Another tree is only served when GENEACINE_DATA names its folder.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -z "${GENEACINE_DATA:-}" ]]; then
  export GENEACINE_DATA="$ROOT/donnees/demo" GENEACINE_MEDIA="$ROOT/demo/media"
  # arbre.ged is what an import writes last.
  [[ -f "$GENEACINE_DATA/arbre.ged" ]] ||
    uv run --project "$ROOT/backend" geneacine importer "$ROOT/demo/famille.gramps"
  "$ROOT/scripts/demo_ready.sh"
fi
GENEACINE_DATA="$(realpath -m "$GENEACINE_DATA")"
[[ -d "$ROOT/frontend/node_modules" ]] || npm --prefix "$ROOT/frontend" ci
[[ -f "$ROOT/frontend/src/map/world/names.json" ]] || "$ROOT/scripts/map_data.sh" --names ||
  echo "La carte n'aura pas les noms des villes et des régions." >&2
[[ -f "$ROOT/backend/geneacine/region_names.json" ]] || "$ROOT/scripts/region_names.sh" ||
  echo "Les origines n'auront ni le nom des régions ni leur histoire." >&2
npm --prefix "$ROOT/frontend" run build
cd "$ROOT/backend"
exec uv run uvicorn --factory geneacine.app:create_app --host 127.0.0.1 --port "${PORT:-8200}"
