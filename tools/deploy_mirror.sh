#!/bin/sh
# Deploy the mirrored build (tools/build_mirror.sh) as its own mod folder (game must be closed).
set -e
HERE="$(cd "$(dirname "$0")/.." && pwd)"
MOD="$LOCALAPPDATA/Plutonium/storage/t6/mods/zm_ShepsKinoAlt"
mkdir -p "$MOD/sound"
cp "$HERE/kino-build/zone_out/mod/mod.ff" "$MOD/mod.ff"
cp "$HERE/kino-build/zone_out_mirror/zm_transit.ff" "$MOD/zm_transit.ff"
cp "$HERE/kino-build/zone_out/zm_transit_patch/zm_transit_patch.ff" "$MOD/zm_transit_patch.ff"
for f in "$HERE"/kino-build/zone_out_mirror/*.sab[ls]; do
  [ -f "$f" ] && cp "$f" "$MOD/" && cp "$f" "$MOD/sound/"
done
# Loading music bank from mod.ff (Kino theatre underscore)
for f in "$HERE"/kino-build/zone_out/mod/*.sab[ls]; do
  [ -f "$f" ] && cp "$f" "$MOD/" && cp "$f" "$MOD/sound/"
done
ls -la "$MOD"
