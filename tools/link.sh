#!/bin/sh
# Link both Kino zones. The main zone loads the other maps' zones that special-round AI is copied from.
set -e
HERE="$(cd "$(dirname "$0")/.." && pwd)"
BO2="${BO2_DIR:-D:/PlutoAlterware/Plutonium/BO2}/zone/all"
cd "$HERE/${PORT_MAP:-kino}-build"
EXTRA_MAIN=""; EXTRA_PATCH=""
if [ "${PORT_MAP:-kino}" = sth ]; then
  # Stairway to Hell's extra perks: machines/bottles/fx from Mob of the Dead + Buried, scripts from their patch zones.
  EXTRA_MAIN="--load $BO2/zm_prison.ff --load $BO2/zm_buried.ff"
  EXTRA_PATCH="--load $BO2/zm_tomb_patch.ff --load $BO2/zm_buried_patch.ff --load $BO2/zm_prison_patch.ff"
fi
../oat-bsp-2.0/Linker.exe --load "$BO2/zm_transit.ff" --load "$BO2/so_zclassic_zm_transit.ff" \
  --load "$BO2/so_zsurvival_zm_transit.ff" --load "$BO2/zm_highrise.ff" --load "$BO2/zm_tomb.ff" $EXTRA_MAIN zm_transit > link_main.log 2>&1 || true
tail -1 link_main.log   # 3 errors expected (map gsc + fxanim rawfile live in the patch/stock zones)
../oat-bsp-2.0/Linker.exe --load "$BO2/zm_transit.ff" --load "$BO2/zm_transit_patch.ff" $EXTRA_PATCH zm_transit_patch > link_patch.log 2>&1 || true
tail -1 link_patch.log
