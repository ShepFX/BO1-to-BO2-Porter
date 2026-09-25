"""Stairway to Hell's "hellish climb" colour grade for the baked world lighting (vertex colours).

BO1's lightmap only gives us brightness (tools/bake_lighting.py). This tints it by height, cool
blue-grey on the bottom floors warming through orange to deep red at the top (the map is a climb
towards "Hell"), and adds warm glows around the perk machines and red glows at each floor's door.
Glows are limited vertically so they don't bleed through to the floor above or below.
Positions are game space (Z up). Returns (N, 4) float RGBA in 0..1.
"""
import re
import numpy as np

Z_BOTTOM, Z_TOP = 40.0, 1600.0
# (height fraction, colour); brightness is mostly preserved (see tint()).
STOPS = [
    (0.00, (0.72, 0.82, 1.00)),   # cool blue-grey
    (0.40, (1.00, 0.90, 0.80)),   # warm neutral
    (0.72, (1.00, 0.62, 0.42)),   # orange
    (1.00, (1.00, 0.36, 0.28)),   # deep red
]
PERK_GLOW = ((1.00, 0.55, 0.25), 0.30, 200.0)   # colour, strength, radius
DOOR_GLOW = ((1.00, 0.12, 0.08), 0.35, 260.0)
GLOW_DZ = 110.0


def vec(s):
    return np.array([float(x) for x in s.split()], float)


def gradient(z):
    t = np.clip((z - Z_BOTTOM) / (Z_TOP - Z_BOTTOM), 0, 1)
    xs = [s[0] for s in STOPS]
    return np.stack([np.interp(t, xs, [s[1][c] for s in STOPS]) for c in range(3)], axis=1)


def glow_sources(ents):
    perks = [vec(e["origin"]) + [0, 0, 40] for e in ents
             if e.get("classname") == "script_model" and re.search(r"vending", e.get("model", ""))]
    doors = [vec(e["origin"]) for e in ents if e.get("targetname") == "zombie_door"]
    return [(p, PERK_GLOW) for p in perks] + [(p, DOOR_GLOW) for p in doors]


def tint(P, L, ents):
    """P: (N,3) game-space positions, L: (N,) baked brightness."""
    col = gradient(P[:, 2])
    lum = col @ np.array([0.299, 0.587, 0.114])
    rgb = L[:, None] * col / np.sqrt(lum)[:, None]   # keep most of the brightness, not all
    for src, (colour, strength, radius) in glow_sources(ents):
        d = np.linalg.norm(P - src, axis=1)
        near = (d < radius) & (np.abs(P[:, 2] - src[2]) < GLOW_DZ)
        if near.any():
            f = (1 - d[near] / radius) ** 2 * strength
            rgb[near] += f[:, None] * np.array(colour)
    rgb = np.clip(rgb, 0, 1)
    return np.concatenate([rgb, np.ones((len(rgb), 1))], axis=1).astype(np.float32)
