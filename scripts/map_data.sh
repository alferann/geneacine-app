#!/usr/bin/env bash
# The background of the map, in frontend/src/map/world. The data is Natural Earth's
# (naturalearthdata.com), in the public domain. The application asks nobody for it: this
# is run before building it.
#   without option  the shapes. Only to change what the map shows: they are in the
#                   repository.
#   --names         the names of the regions and of the towns, once. They are not in the
#                   repository: among thousands of towns some are in any real tree, and
#                   check_private.sh rightly refuses them. The map does without them.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FROM=https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson
if [[ "${1:-}" == --names ]]; then
  files="22d0e3ad85eb3e27f17cabf8ba2d50e554fbc27a87796ff891d958185da62fb5 admin_1_states_provinces
9b8e3de09048ef00dfc70357dbb9fa324493f214b5e0ae4daf1aa79a8d10116b populated_places"
else
  files="1ac90796408bc6ad6911d69448485d3c4dbf2190370080368a09976e1c9f7416 land
2d036f53dedec578001c5c30c2959ee7d4eebc1306900fa4367c49929ec8f2d9 lakes
b4dd9e7a5edd0d07b54768b5404d1ebe77f80b9d579c85fff65f90cf50369769 lakes_europe
bb854a900ecbd3b408df46d5e16e3e0f974ba55993f9d8b5c26e855273c0905a rivers_lake_centerlines
90712202ac46985812e90840df9acd5101599a9c649868d5bc55ee96c2fedd4c rivers_europe
74d9c16229c095fde65943a9919e337682f044bcebccb120764f38edf3b70f4a admin_0_boundary_lines_land
239eec57ac17f100a11e2536cffc56752c318b50ae765b0918ff7aab4ce8f255 admin_0_countries
1a1f30ccaaf4cc9c4bde34266f0b8cbb955d3a4cf254b756912255f2ec7c75b6 admin_1_states_provinces_lines"
fi
folder="$(mktemp -d)"
trap 'rm -rf "$folder"' EXIT

while read -r sum name; do
  # Each in a folder of its own: it is data, that nothing may run.
  mkdir -p "$folder/$name"
  curl -sfL -o "$folder/$name/data.json" "$FROM/ne_10m_$name.geojson"
  sha256sum --quiet --check <<<"$sum  $folder/$name/data.json"
done <<<"$files"
python3 -I "$ROOT/scripts/map_data.py" "$folder" "$ROOT/frontend/src/map/world"
