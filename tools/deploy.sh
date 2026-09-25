#!/bin/sh
# Copy the built Kino zones into the Plutonium mod folder (game must be closed).
set -e
HERE="$(cd "$(dirname "$0")/.." && pwd)"
B="$HERE/${PORT_MAP:-kino}-build"
case "${PORT_MAP:-kino}" in sth) MODNAME=zm_StairwayToHell ;; *) MODNAME=zm_ShepsKino ;; esac
MOD="$LOCALAPPDATA/Plutonium/storage/t6/mods/$MODNAME"
mkdir -p "$MOD"
cp "$B/zone_out/mod/mod.ff" "$MOD/mod.ff"
cp "$B/zone_out/zm_transit/zm_transit.ff" "$MOD/zm_transit.ff"
cp "$B/zone_out/zm_transit_patch/zm_transit_patch.ff" "$MOD/zm_transit_patch.ff"
# Custom sound bank data (tools/build_ai_sounds.py): in the mod root and sound/, wherever the game looks.
mkdir -p "$MOD/sound"
for f in "$B"/zone_out/zm_transit/*.sab[ls]; do
  [ -f "$f" ] && cp "$f" "$MOD/" && cp "$f" "$MOD/sound/"
done
# Loading music bank from mod.ff (Kino theatre underscore)
for f in "$HERE"/kino-build/zone_out/mod/*.sab[ls]; do
  [ -f "$f" ] && cp "$f" "$MOD/" && cp "$f" "$MOD/sound/"
done
ls -la "$MOD"
