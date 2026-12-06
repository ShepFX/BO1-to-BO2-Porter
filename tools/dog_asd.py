"""Hellhound traversal animations for the map's own traversals.

BO2 dogs run traversals through the same scripts as zombies (dotraverse("zm_traverse", alias)), so the
dog animstatedef needs an entry for every traversal alias the map's path network uses. Nuketown's
zm_nuked_dog.asd only has jump_down_127 / jump_up_127: on Der Berg dogs stopped at mantles and drops
(6 Dec). This writes zone_raw/<map>/animstatedefs/zm_nuked_dog.asd = Nuketown's, with the zm_traverse
block listing each alias used, mapped to the nearest dog animation in zm_nuked_dog.atr.
"""
import os
import re

import mapcfg as C

SRC = os.path.join(C.ROOT, "scratch-ai", "nuked_asd", "zone_dump", "zone_raw", "zm_nuked", "animstatedefs", "zm_nuked_dog.asd")
DOWN = {40: "zombie_dog_traverse_down_40", 96: "zombie_dog_traverse_down_96", 126: "zombie_dog_traverse_down_126",
        190: "zombie_dog_traverse_down_190"}
UP = {40: "zombie_dog_traverse_up_40", 80: "zombie_dog_traverse_up_80"}


def anim_for(alias):
    m = re.fullmatch(r"(jump_down|jump_up|mantle_over|jump_across)_(\d+)", alias)
    if not m:
        return None
    kind, h = m.group(1), int(m.group(2))
    if kind == "mantle_over":
        return "zombie_dog_run_jump_window_40"
    if kind == "jump_across":
        return "ai_zombie_dog_jump_across_120"
    table = DOWN if kind == "jump_down" else UP
    return table[min(table, key=lambda k: abs(k - h))]


def write(animscripts, out_dir):
    """animscripts: BO2 traversal animscript names used (zm_jump_down_96, ...)."""
    if not os.path.exists(SRC):
        print(f"dog asd: {SRC} missing, Nuketown's stays")
        return
    aliases = sorted({a[3:] for a in animscripts if a.startswith("zm_")})
    rows = [(a, anim_for(a)) for a in aliases]
    rows = [(a, n) for a, n in rows if n]
    block = "zm_traverse : aliased restart notify traverse_anim\n{\n" + "".join(f"\t{a}\t\t\t{n}\n" for a, n in rows) + "}\n"
    s = open(SRC).read()
    i = s.index("zm_traverse : aliased")
    j = s.index("}", i) + 1
    s = s[:i] + block + s[j:].lstrip("\n")
    os.makedirs(out_dir, exist_ok=True)
    open(os.path.join(out_dir, "zm_nuked_dog.asd"), "w", newline="\n").write(s)
    print("dog asd: " + ", ".join(f"{a}->{n.replace('zombie_dog_', '')}" for a, n in rows))
