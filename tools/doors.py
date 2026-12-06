"""Kino's buyable doors: zombie_door triggers and the brush-model parts they open.

BO2's _zm_blockers door_init/door_classify read the same keys BO1 uses (script_angles ->
rotate, script_vector -> move, script_noteworthy clip, script_flag, zombie_cost), so the
entities carry over as-is. Each part becomes a script_brushmodel: its BO1 surfaces go in the
gfx glb, its brushes in the col glb, joined by GfxAndColLinkNumber. Geometry stays
entity-local (BO1 stores brush models relative to their entity origin).
"""
import re
import numpy as np
import mapcfg as C

TRIGGER_NAMES = ("zombie_door", "zombie_debris")
# Other scripted brush models that must stay movable entities (removed/moved by GSC).
EXTRA_PARTS = {
    "kino": ("theater_curtains_clip", "teleporter_link_cable_off", "teleporter_link_cable_on"),
    "sth": ("auto666", "auto555"),  # teddy-bottle easter egg: secret wall (moves up) + its clip
    # Derberg: drawbridge (raised at start, lowered on power) + its clip, Mule Kick elevator floor,
    # the swinging window shutter.
    "derberg": ("berg_bridge_top", "berg_bridge_left", "berg_bridge_right", "bridge_clip", "elevator_chunk",
                "shutter_right"),
}.get(C.MAP, ())
PART_KEYS = ("targetname", "script_angles", "script_vector", "script_noteworthy", "script_string",
             "script_transition_time", "spawnflags")
TRIGGER_KEYS = ("targetname", "target", "zombie_cost", "script_flag", "script_noteworthy")


def vec(s):
    return np.array([float(x) for x in s.split()], float)


def collect(ents):
    """(triggers, parts): triggers are BO1 trigger entities, parts are {submodel: entity}."""
    triggers = [e for e in ents if e.get("targetname") in TRIGGER_NAMES and e.get("model", "").startswith("*")]
    targets = {t["target"] for t in triggers} | set(EXTRA_PARTS)
    parts = {}
    for e in ents:
        if e.get("targetname") in targets and e.get("classname") == "script_brushmodel" and e.get("model", "").startswith("*"):
            parts[int(e["model"][1:])] = e
    return triggers, parts


# {submodel: game-space offset added to that door part's entity-local geometry} (see rebase).
SHIFT = {}


def rebase(ents, max_dist=400):
    """BO2 plays a door's purchase and opening sounds at the door part's origin. Stairway to Hell's
    doors are full-height walls whose BO1 origin sits ~1700 units up, so the sounds were inaudible
    on the lower floors. Parts more than max_dist from their buy trigger get an origin at the
    trigger's height, and their entity-local geometry is offset to match (unrotated parts only).
    Mutates the part entities' origins; build_kino applies SHIFT to the local geometry."""
    triggers, parts = collect(ents)
    for t in triggers:
        tpos = vec(t["origin"])
        for sub, e in parts.items():
            if e.get("targetname") != t.get("target") or sub in SHIFT:
                continue
            if np.abs(vec(e.get("angles", "0 0 0"))).max() > 0.01:
                continue
            old = vec(e.get("origin", "0 0 0"))
            if np.linalg.norm(old - tpos) <= max_dist:
                continue
            new = np.array([old[0], old[1], tpos[2]])
            SHIFT[sub] = old - new
            e["origin"] = " ".join(f"{x:g}" for x in new)
    return SHIFT


def link_number(sub):
    return 100000 + sub


def placement(e, prop_matrix):
    return prop_matrix(vec(e.get("origin", "0 0 0")), vec(e.get("angles", "0 0 0")), 1.0)
