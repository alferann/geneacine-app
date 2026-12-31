#!/usr/bin/env bash
# The names of the regions of Europe and of the Mediterranean, in backend/geneacine/
# region_names.json: once for each copy of the repository. They come from the CLDR of
# Unicode (cldr.unicode.org), free to use, with the province that is in each region.
# They are not in the repository: some are in any real tree, and check_private.sh
# rightly refuses them. Without them, an origin has the region that the label says, as
# it is written, and nothing of its history.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
folder="$(mktemp -d)"
trap 'rm -rf "$folder"' EXIT
curl -sfL -o "$folder/core.zip" https://unicode.org/Public/cldr/48/core.zip
sha256sum --quiet --check <<<"06c7c698d6fd8d67cefac15a0206b0109b00e0ef1636f86f84449fa959561f74  $folder/core.zip"
python3 -I "$ROOT/scripts/region_names.py" "$folder/core.zip" "$ROOT/backend/geneacine/region_names.json"
