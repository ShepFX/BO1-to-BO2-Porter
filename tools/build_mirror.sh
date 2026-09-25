#!/bin/sh
# Mirrored Kino: link zm_transit.ff from left-right mirrored copies of the built map glbs into
# kino-build/zone_out_mirror/, then deploy it as its own mod ("zm_ShepsKinoAlt") beside the
# normal one. Scripts (zm_transit_patch.ff), mod.ff and the AI sound bank are shared: nothing in
# them depends on which way round the map is. Run after build_kino.py + link.sh.
# A server picks the version with fs_game (mods/zm_ShepsKino or mods/zm_ShepsKinoAlt).
set -e
HERE="$(cd "$(dirname "$0")/.." && pwd)"
BSP="$HERE/kino-build/zone_raw/zm_transit/bsp"
OUT="$HERE/kino-build/zone_out_mirror"
BO2="${BO2_DIR:-D:/PlutoAlterware/Plutonium/BO2}/zone/all"
SAVE="$HERE/kino-build/bsp_unmirrored"

MODELS="$HERE/kino-build/zone_raw/zm_transit/model_export"
mkdir -p "$SAVE/models" "$OUT"
cp "$BSP/map_gfx.glb" "$BSP/map_col.glb" "$SAVE/"
cp "$MODELS"/*.glb "$SAVE/models/"
restore() { cp "$SAVE/map_gfx.glb" "$SAVE/map_col.glb" "$BSP/"; cp "$SAVE/models/"*.glb "$MODELS/"; }
trap restore EXIT
for g in map_gfx map_col; do python "$HERE/tools/mirror_glb.py" "$SAVE/$g.glb" "$BSP/$g.glb"; done
(cd "$HERE/tools" && python mirror_models.py "$MODELS")

cd "$HERE/kino-build"
../oat-bsp-2.0/Linker.exe --load "$BO2/zm_transit.ff" --load "$BO2/so_zclassic_zm_transit.ff" \
  --load "$BO2/so_zsurvival_zm_transit.ff" --load "$BO2/zm_highrise.ff" --load "$BO2/zm_tomb.ff" \
  --output-folder "$OUT" zm_transit > link_mirror.log 2>&1 || true
tail -1 link_mirror.log
