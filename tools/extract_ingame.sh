#!/bin/sh
# Everything read from the running BO1 game (Plutonium t5sp, the map loaded in a solo game).
# Usage: PORT_MAP=sth sh tools/extract_ingame.sh
set -e
HERE="$(cd "$(dirname "$0")/.." && pwd)"
M="${PORT_MAP:-kino}"
X="$HERE/$M-extract"
mkdir -p "$X"
cd "$HERE/tools"
python read_t5_clipmap.py "$X/${M}_clipmap.json"
python read_t5_brushmodels.py "$X/${M}_brushmodels.json"
python read_t5_materials.py "$X/${M}_surface_materials.json"
python read_t5_vertices.py "$X/${M}_gfx_vertices.bin"
python extract_lightmaps.py
cd "$HERE/husky-cli" && ./HuskyCli.exe 2>&1 | tail -5
