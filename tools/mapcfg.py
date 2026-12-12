"""Which BO1 map the port tools work on: PORT_MAP=kino (default), sth, derberg or nacht.

Each map keeps its own <prefix>-dump (OAT Unlinker), <prefix>-extract (memory reads, json) and
<prefix>-build (Linker zone_source/zone_raw/zone_out) folders.
"""
import os

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
MAPS = {
    "kino": dict(bo1="zombie_theater", mod="zm_ShepsKino"),
    "sth": dict(bo1="zombie_sth", mod="zm_StairwayToHell"),
    "derberg": dict(bo1="zombie_derberg", mod="zm_derberg"),
    "nacht": dict(bo1="zombie_cod5_prototype", mod="zm_nacht"),
}
MAP = os.environ.get("PORT_MAP", "kino")
BO1 = MAPS[MAP]["bo1"]
MOD = MAPS[MAP]["mod"]
# BO2 zone / map name the build writes. Kino and Stairway replaced zm_transit; Derberg and Nacht are standalone.
T6 = {"derberg": "zm_derberg", "nacht": "zm_nacht"}.get(MAP, "zm_transit")
DUMP = os.path.join(ROOT, f"{MAP}-dump")
EXTRACT = os.path.join(ROOT, f"{MAP}-extract")
BUILD = os.path.join(ROOT, f"{MAP}-build")
HUSKY = os.path.join(ROOT, f"husky-cli/exported_maps/black_ops/sp/{BO1}/{BO1}")  # + .obj/.mtl/.map
ENTS = os.path.join(DUMP, f"out/maps/{BO1}.d3dbsp.ents")
# Game installs (Plutonium folders with main/ and zone/): set BO1_DIR / BO2_DIR to your own.
BO1_DIR = os.environ.get("BO1_DIR", r"C:/Pluto/pluto_t5_full_game")
BO2_DIR = os.environ.get("BO2_DIR", r"C:/Pluto/pluto_t6_full_game")


def ex(name):
    """Path of an extracted file; 'kino_*' file names take the map's prefix."""
    if name.startswith("kino_"):
        name = f"{MAP}_" + name[5:]
    return os.path.join(EXTRACT, name)
