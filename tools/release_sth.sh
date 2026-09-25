#!/bin/sh
# Public (GitHub) release of Stairway to Hell: no testing aids, Kino's "115" as the bottle easter-egg
# song instead of the server's custom track. Builds, links and packages
#   sth-build/release/zm_StairwayToHell/  and  sth-build/release/zm_StairwayToHell_v<VERSION>.zip
# then restores the normal (server) build, so the local/server mod is unaffected.
# Usage: sh tools/release_sth.sh [version]
set -e
HERE="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="${1:-1.2.3}"
export PORT_MAP=sth
B="$HERE/sth-build"
GSC="$B/zone_raw/zm_transit_patch/maps/mp/zm_transit.gsc"
OUT="$B/release/zm_StairwayToHell"

restore() {
  sed -i 's/level.sth_release = 1; \/\/ STH_RELEASE/level.sth_release = 0; \/\/ STH_RELEASE/' "$GSC"
  (cd "$HERE/tools" && python build_sth_sounds.py > /dev/null)
  sh "$HERE/tools/link.sh" > /dev/null
  echo "restored the normal (server) build"
}
trap restore EXIT

sed -i 's/level.sth_release = 0; \/\/ STH_RELEASE/level.sth_release = 1; \/\/ STH_RELEASE/' "$GSC"
grep -q "level.sth_release = 1; // STH_RELEASE" "$GSC"
(cd "$HERE/tools" && STH_RELEASE=1 python build_sth_sounds.py | tail -1)
sh "$HERE/tools/link.sh"
grep -q "Finished with 0 warnings, 3 errors" "$B/link_main.log"
grep -q "Finished with 0 warnings, 0 errors" "$B/link_patch.log"

rm -rf "$OUT" && mkdir -p "$OUT/sound"
cp "$B/zone_out/mod/mod.ff" "$B/zone_out/zm_transit/zm_transit.ff" "$B/zone_out/zm_transit_patch/zm_transit_patch.ff" "$OUT/"
for f in "$B"/zone_out/zm_transit/*.sab[ls]; do cp "$f" "$OUT/"; cp "$f" "$OUT/sound/"; done
cat > "$OUT/mod.json" <<JSON
{
    "name": "Stairway to Hell",
    "author": "Ping998 (original map), HomerJay42 (BO1 version), Shep (BO2 port)",
    "description": "Ping998's Black Ops custom zombies map Stairway to Hell, ported to BO2 by Shep. 11 floors, 14 real BO1 guns, 11 perks, Mob of the Dead zombies, Brutus / leaper / panzer special rounds.",
    "version": "$VERSION"
}
JSON
cp "$B/CREDITS.txt" "$OUT/CREDITS.txt"
cp "$B/RELEASE_README.md" "$OUT/README.md"
cp "$B/CHANGELOG.md" "$OUT/CHANGELOG.md"
(cd "$B/release" && rm -f "zm_StairwayToHell_v$VERSION.zip" && powershell -NoProfile -Command \
  "Compress-Archive -Path 'zm_StairwayToHell' -DestinationPath 'zm_StairwayToHell_v$VERSION.zip'")
ls -la "$OUT" "$B/release"
