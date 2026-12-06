"""Kino gameplay entities for the BO2 collision glb: zones, spawn structs, player respawns,
window barriers (zbarriers + climb nodes) and traversal nodes, converted from BO1's ents.

BO2's zone manager (maps/mp/zombies/_zm_zonemgr.gsc) reads:
  info_volume (targetname=zone, target=<spawn struct group>, script_noteworthy=player_volume)
  script_struct spawn spots in that group, typed by script_noteworthy tokens
    spawn_location / riser_location / dog_location / screecher_location / brutus_location
  exterior_goal structs -> target -> zbarrier + attack struct + node_negotiation_begin
"""
import json, os, re
import mapcfg as C
import numpy as np

ROOT = os.path.join(os.path.dirname(__file__), "..")
SPECIAL_SPAWNERS = [
    {"classname": "actor_zombie_dog", "script_noteworthy": "zombie_dog_spawner", "spawnflags": "17", "model": "zombie_wolf"},
    {"classname": "actor_zm_highrise_leaper", "script_noteworthy": "leaper_zombie_spawner", "spawnflags": "1",
     "model": "c_zom_leaper_body"},
    {"classname": "actor_zm_tomb_mech_zombie", "script_noteworthy": "mechz_spawner", "spawnflags": "1",
     "model": "c_zom_mech_body"},
]
if C.MAP == "sth":
    # Stairway to Hell: Brutus (Mob of the Dead, matching its MotD zombies) replaces the dogs.
    SPECIAL_SPAWNERS = [k for k in SPECIAL_SPAWNERS if k["classname"] != "actor_zombie_dog"] + [
        {"classname": "actor_zm_alcatraz_brutus", "script_noteworthy": "brutus_zombie_spawner", "spawnflags": "1",
         "model": "c_zom_cellbreaker_fb"}]
if C.MAP == "derberg":
    # Derberg: Nuketown's German soldier zombies + hellhounds (aitypes zm_nuked_basic_02 / zm_nuked_dog are
    # linked into zm_derberg.zone from zm_nuked.ff). Actors without their aitype crash the server at spawn.
    SPECIAL_SPAWNERS = [
        {"classname": "actor_zm_nuked_basic_02", "model": "c_zom_dlc0_zom_sol_body1", "export": "2", "spawnflags": "3",
         "script_noteworthy": "zombie_spawner", "script_disable_bleeder": "1", "script_forcespawn": "1", "count": "9999"},
        {"classname": "actor_zm_nuked_dog", "model": "zombie_wolf", "export": "4", "spawnflags": "17",
         "script_noteworthy": "zombie_dog_spawner"},
    ]
SPECIAL_TAGS = "dog_location leaper_location mechz_location" + (" brutus_location" if C.MAP == "sth" else "")
ZBARRIER_TEMPLATE = C.ex("zbarrier_template.json")
# {window target: True if its opening has no ledge} from tools/derberg window survey (window_flat.json).
WINDOW_FLAT = json.load(open(C.ex("window_flat.json"))) if os.path.exists(C.ex("window_flat.json")) else {}

# BO1 traversal animscripts -> BO2 equivalents available in zm_transit's anim set.
BO2_DROPS = [48, 96, 127, 190, 222]
if C.MAP == "derberg":
    # Derberg's zombies are Nuketown soldiers: their ASD (zm_nuked_basic) only has these jump-downs
    # (48/190/222 are commented out there -> those traversals failed and zombies stood at ledges). 6 Dec
    BO2_DROPS = [40, 72, 96, 127, 176]
ZOMBIE_SPAWNER_CLASSES = ("actor_zombie_ger_zombie", "actor_char_zombie_motd")
# Stairway to Hell parks its riser spawners off-map (risers come from the *_rise structs only).
RISER_SPAWNERS_AS_SPOTS = C.MAP != "sth"
# Walker spawners that stand inside the playable area on their "window's" wall line (Kino's theater
# rubble mounds, ~10 units from the window plane): BO2 would send them to that window's exterior,
# which they can't reach. They go straight for players instead.
FIND_FLESH_WALKER_GROUPS = {"zombie_spawner_theater"} if C.MAP == "kino" else set()
# Kino's theater spawns sit in pockets beside the rubble mounds and seat rows, off the working path
# network (traversals out of them never fire): move them to the nearest node on the open central
# aisle instead, walkers included (as risers). THEATER_AISLE = (max |x|, y range, max node z).
# Disabled: zombies should rise in the stands as in BO1 (user); kino_unstick in zm_transit.gsc gets them out.
THEATER_GROUP = None
THEATER_AISLE = (90, (80, 760), 60)
NODE_FLOOR = json.load(open(C.ex("node_floor.json")))["floor"] if os.path.exists(C.ex("node_floor.json")) else {}


BO2_UPS = [72, 96, 127, 154, 222]  # zm_nuked soldier zombie jump-ups


def bo2_animscript(bo1, drop=None):
    """drop: the begin->end height. BO2 traversals run noclip and restore gravity at the end, so an
    animation that drops further than the ledge leaves the zombie inside the floor: use the tallest
    one that fits (a short fall afterwards is harmless)."""
    if bo1 == "zombie_mantle_over_40":
        return "zm_mantle_over_40"
    if bo1 == "zombie_jump_up_to_climb" and C.MAP == "derberg":
        # Der Berg's climb-ups are all 96 high. BO2's zm_jump_up_to_climb doesn't reach the ledge (zombies
        # jumped up and fell back down, 6 Dec); Nuketown's soldier ASD has exact jump-ups: smallest that clears it.
        # Round UP with margin: BO1's node heights understate the climb (Der Berg's teleporter room: nodes
        # say 96, ground to floor is ~104), and a jump that ends short leaves the zombie inside the floor
        # (stuck under the tiles, 6 Dec); one that ends high just drops onto the ledge.
        h = -drop if drop is not None else 96
        ups = [u for u in BO2_UPS if u >= h + 8]
        return f"zm_jump_up_{min(ups) if ups else max(BO2_UPS)}"
    m = re.match(r"zombie_jump_down_(\d+)", bo1 or "")
    if m:
        h = drop if drop is not None else int(m.group(1))
        fits = [d for d in BO2_DROPS if d <= h + 8]
        return f"zm_jump_down_{max(fits) if fits else min(BO2_DROPS)}"
    # zombie_wall_crawl_drop*: 650-800 unit ceiling-crawl drops used by BO1 crawlers; BO2 has no
    # matching traversal, and a short jump leaves zombies walking in mid-air, so they're dropped.
    return None


def snap_to_pathnode(origin, nodes, max_xy=150, below=80, above=100):
    """Kino's theater risers sit between the seat rows, 16-45 units off the path network that runs
    over the seats: a zombie that rises there stands boxed in by seats. Move each riser onto its
    nearest path node at a similar height (ignoring e.g. ceiling-crawl nodes far above); None if
    there is no such node."""
    d = nodes - origin
    ok = (np.hypot(d[:, 0], d[:, 1]) <= max_xy) & (d[:, 2] >= -below) & (d[:, 2] <= above)
    if not ok.any():
        return None
    cand = nodes[ok]
    return cand[np.linalg.norm(cand - origin, axis=1).argmin()].copy()


def floor_under(node):
    """Riser spot on the floor under a path node: Kino's nodes float ~30-60 above the floor, and a zombie
    rising at node height plays its rise in mid-air, then drops."""
    key = " ".join(f"{v:g}" for v in node)
    z = NODE_FLOOR.get(key)
    return np.array([node[0], node[1], z if z is not None else node[2] - 32])


def aisle_node(origin, nodes):
    """Nearest path node on Kino's theater centre aisle."""
    mx, (y0, y1), zmax = THEATER_AISLE
    ok = (np.abs(nodes[:, 0]) <= mx) & (nodes[:, 1] >= y0) & (nodes[:, 1] <= y1) & (nodes[:, 2] <= zmax)
    cand = nodes[ok]
    return cand[np.linalg.norm(cand[:, :2] - origin[:2], axis=1).argmin()].copy()


def vec(s):
    return np.array([float(x) for x in s.split()], float)


def pathdata_compiled():
    """BO1's compiled path network goes into the map (tools/pathdata.py): every window keeps its BO1 climb."""
    import pathdata
    return pathdata.available()


# Window climb edits for tools/pathdata.py (compiled path network), filled by build().
PATH_WINDOWS = []


def build(ents, add_entity, add_volume, add_solid=None, zone_at=None):
    """add_entity(keys, origin, angles); add_volume(keys, submodel_index) for brush entities."""
    by_target = {}
    for e in ents:
        if "targetname" in e:
            by_target.setdefault(e["targetname"], []).append(e)
    stats = {}

    # --- Zones: BO1 info_volumes -> BO2 info_volumes targeting '<zone>_spawns' ---------------
    zone_of_group = {}

    def is_zone_volume(e):
        # BO1's zone manager finds volumes by targetname alone; some maps (Derberg) leave
        # script_noteworthy unset on part of them.
        if e.get("classname") != "info_volume" or "model" not in e:
            return False
        return e.get("script_noteworthy") == "player_volume" or (C.MAP == "derberg" and e.get("targetname", "").endswith("_zone"))
    for e in ents:
        if is_zone_volume(e):
            zone = e["targetname"]
            zone_of_group[e.get("target", "")] = zone
            add_volume({"classname": "info_volume", "targetname": zone, "target": f"{zone}_spawns",
                        "script_noteworthy": "player_volume"}, int(e["model"][1:]))
    stats["zone volumes"] = sum(1 for e in ents if is_zone_volume(e))

    # --- Windows: exterior_goal -> zbarrier + repair struct + climb nodes ------------------------
    # Rebuilt to zm_transit's exact layout along the barrier's inward direction d. The zbarrier
    # origin is where zombies stand outside: its board/collision models sit ~30 units in front of
    # it (p6_anim_zm_barricade_board_collision spans x 26..34). So origin = boards - 30d, with the
    # climb begin node on it, repair struct +44, climb end +80, exterior_goal -3 (floor + 4).
    template = json.load(open(ZBARRIER_TEMPLATE))
    goals = [e for e in ents if e.get("targetname") == "exterior_goal"]
    begins_all = [e for e in ents if e.get("classname") == "node_negotiation_begin"
                  and e.get("animscript") == "zombie_mantle_over_40"]
    ends_by_name = {e["targetname"]: e for e in ents if e.get("classname") == "node_negotiation_end"}
    used_begins, goal_pos, inside_pos = set(), [], {}
    for g in goals:
        bid = f"kino_{g['target']}"
        parts = by_target.get(g["target"], [])
        clip = next((p for p in parts if p.get("script_noteworthy") == "clip"), None)
        floor = next((p for p in parts if p.get("classname") == "script_struct"), None)
        gpos = vec(g["origin"])
        begin = min(begins_all, key=lambda n: np.linalg.norm(vec(n["origin"]) - gpos))
        end = ends_by_name.get(begin.get("target"))
        used_begins.add(id(begin))
        d = (vec(end["origin"]) - vec(begin["origin"])) if end else np.array([np.cos(np.radians(vec(g.get("angles", "0 0 0"))[1])), np.sin(np.radians(vec(g.get("angles", "0 0 0"))[1])), 0])
        d[2] = 0
        d /= np.linalg.norm(d)
        yaw = np.degrees(np.arctan2(d[1], d[0]))
        board = vec(clip["origin"]) if clip else gpos
        floor_z = vec(floor["origin"])[2] if floor else gpos[2]
        # The zbarrier (boards) goes at the BO1 board height, the climb nodes / repair spot at the
        # height zombies walk at. Kino's are the same (repair struct on the floor, 8 below the climb
        # node); Stairway to Hell's windows have a 32-36 unit sill with the repair struct on it, so
        # its boards stay up there while the nodes drop to the climb node's level.
        B_board = np.array([board[0], board[1], floor_z + 4]) - 30 * d
        B = np.array([board[0], board[1], min(floor_z, vec(begin["origin"])[2] - 8) + 4]) - 30 * d
        ang = np.array([0, yaw, 0])
        goal_keys = {"classname": "script_struct", "targetname": "exterior_goal", "target": g["target"], "script_string": bid}
        if WINDOW_FLAT.get(g["target"], False) and not pathdata_compiled():
            goal_keys["script_parameters"] = "walk_in"  # patched _zm_spawner: open the clip, no climb anim
        add_entity(goal_keys, B - 3 * d - [0, 0, 4], ang)
        if add_solid and clip is not None and C.MAP == "derberg" and clip.get("model", "").startswith("*"):
            # BO2 finds the window clip among the goal's targets (script_noteworthy "clip").
            # spawnflags 1 = DYNAMIC_PATH: without it connectpaths() does nothing, the path network stays cut
            # at every window and zombies that got in stand still until a player is close (6 Dec).
            if add_solid({"classname": "script_brushmodel", "targetname": g["target"], "script_noteworthy": "clip",
                          "spawnflags": "1"},
                         int(clip["model"][1:])):
                stats["window clips"] = stats.get("window clips", 0) + 1
        add_entity(dict(template, targetname=g["target"], script_string=bid), B_board, ang)
        add_entity({"classname": "script_struct", "targetname": g["target"], "script_string": bid,
                    "radius": "36", "height": "64"}, B + 44 * d - [0, 0, 8], ang)
        end_name = f"{g['target']}_climb_end"
        if not WINDOW_FLAT.get(g["target"], False):
            # Ledged window: BO2 climb traversal. Flat (floor-level) windows get none: zombies walk in
            # once the boards are down and BO2 connects the clip's paths (a 40-unit mantle there floats them).
            add_entity({"classname": "node_negotiation_begin", "targetname": g["target"], "target": end_name,
                        "animscript": "zm_mantle_over_40", "script_string": bid}, B, ang)
            add_entity({"classname": "node_negotiation_end", "targetname": end_name}, B + 80 * d, ang)
        PATH_WINDOWS.append({"name": g["target"], "begin": begin, "end": end, "B": B, "E": B + 80 * d,
                             "flat": bool(WINDOW_FLAT.get(g["target"], False))})
        goal_pos.append((B, g["target"], bid))
        inside_pos[bid] = B + 100 * d + np.array([0, 0, 32])
    stats["windows"] = len(goals)

    # Derberg: the Pack-a-Punch door's clip (the teleporter script deletes it on the third link).
    if add_solid and C.MAP == "derberg":
        for e in ents:
            if e.get("targetname") == "pack_door_clip" and e.get("model", "").startswith("*"):
                if add_solid({"classname": "script_brushmodel", "targetname": "pack_door_clip"}, int(e["model"][1:])):
                    stats["pack door clip"] = 1

    # --- Traversal nodes (window climbs, jump-downs) -----------------------------------------------
    begins = [e for e in ents if e.get("classname") == "node_negotiation_begin"]
    ends = [e for e in ents if e.get("classname") == "node_negotiation_end"]
    kept = 0
    skip_ends = set()
    if os.environ.get("PORT_NO_TRAVERSALS"):  # diagnostics: window climbs only
        begins, ends = [b for b in begins if id(b) in used_begins], []
    for b in begins:
        if id(b) in used_begins:
            skip_ends.add(b.get("target"))
            continue
        end = next((n for n in ends if n.get("targetname") == b.get("target")), None)
        drop = vec(b["origin"])[2] - vec(end["origin"])[2] if end else None
        anim = bo2_animscript(b.get("animscript"), drop)
        if not anim:
            continue
        keys = {"classname": "node_negotiation_begin", "animscript": anim, "target": b["target"]}
        name = b.get("targetname")
        if name:
            keys["targetname"] = name
        add_entity(keys, vec(b["origin"]), vec(b.get("angles", "0 0 0")))
        kept += 1
        # BO1's vaults over the theater seat rows / rubble are one-way; zombies rising at the sides
        # need to vault the other way to reach players, so mantles also get a reverse traversal.
        if anim == "zm_mantle_over_40" and end is not None:
            rev_end = f"{b['target']}_rev_end"
            yaw = vec(b.get("angles", "0 0 0"))[1] + 180
            add_entity({"classname": "node_negotiation_begin", "animscript": anim, "target": rev_end},
                       vec(end["origin"]), np.array([0, yaw, 0]))
            add_entity({"classname": "node_negotiation_end", "targetname": rev_end},
                       vec(b["origin"]), np.array([0, yaw, 0]))
            kept += 1
    for n in ends:
        if n["targetname"] in skip_ends:
            continue
        add_entity({"classname": "node_negotiation_end", "targetname": n["targetname"]},
                   vec(n["origin"]), vec(n.get("angles", "0 0 0")))
    stats["traversals"] = kept

    # --- Zombie spawn spots per zone ------------------------------------------------------------
    # Each window belongs to the zone whose walker spawners are nearest to it.
    window_zone = {}
    zone_spawner_pos = {}
    for e in ents:
        if e.get("classname", "") in ZOMBIE_SPAWNER_CLASSES and e.get("targetname") in zone_of_group \
                and e.get("script_string") != "riser":
            zone_spawner_pos.setdefault(zone_of_group[e["targetname"]], []).append(vec(e["origin"]))
    by_volume = 0
    for gp, _t, bid in goal_pos:
        # The room the window opens into (BO1 zone volume around a point inside it). Nearest
        # walker spawners only as a fallback: they put windows of locked rooms into the start zone (6 Dec).
        z = zone_at(inside_pos[bid]) if zone_at else None
        if z in zone_spawner_pos:
            window_zone[bid] = z
            by_volume += 1
            continue
        best = min(((min(np.linalg.norm(gp - q) for q in qs), z) for z, qs in zone_spawner_pos.items()),
                   default=(None, None), key=lambda x: x[0] if x[0] is not None else 1e9)
        if best[1] is not None:
            window_zone[bid] = best[1]
    stats["windows zoned by volume"] = by_volume
    spots = dropped = theater_moved = 0
    special_spot = None
    has_dog_spots = any(e.get("classname") == "script_struct" and e.get("targetname", "").endswith("_dog") for e in ents)
    pathnodes = np.array([vec(e["origin"]) for e in ents if e.get("classname") == "node_pathnode"])
    for e in ents:
        cls, tn = e.get("classname", ""), e.get("targetname", "")
        zone = None
        if cls in ZOMBIE_SPAWNER_CLASSES and tn in zone_of_group:
            riser = e.get("script_string") == "riser"
            if riser and not RISER_SPAWNERS_AS_SPOTS:
                continue
            zone = zone_of_group[tn]
            keys = {"script_noteworthy": "riser_location" if riser else "spawn_location"}
            if riser:
                # Riser spawners used as spots (Kino's theater) go straight for players too.
                keys["script_string"] = "find_flesh"
            if not riser and tn in FIND_FLESH_WALKER_GROUPS:
                keys["script_string"] = "find_flesh"
                if tn == THEATER_GROUP:
                    keys["script_noteworthy"] = "riser_location"
            elif not riser and goal_pos:
                # Walkers spawn behind a window and path to its barrier. Derberg (6 Dec): every
                # walker gets a window OF ITS OWN ZONE (no 400-unit cap), else BO2 sends it to the
                # closest window anywhere, often one in a closed area, where it just stands.
                p = vec(e["origin"])
                own = [g for g in goal_pos if window_zone.get(g[2]) == zone_of_group[tn]] or goal_pos
                d, tgt, bid = min(((np.linalg.norm(gp - p), t, i) for gp, t, i in own), key=lambda x: x[0])
                if d < 400 or C.MAP == "derberg":
                    keys["script_string"] = bid
        elif cls == "script_struct" and tn.endswith("_rise") and tn[:-5] in zone_of_group:
            zone = zone_of_group[tn[:-5]]
            keys = {"script_noteworthy": "riser_location"}
            if e.get("script_noteworthy") == "find_flesh":
                # As on every stock TranZit riser: go straight for players after rising. Without it
                # BO2 sends the riser to a window entrance and STH's risers just stood there.
                keys["script_string"] = "find_flesh"
        elif cls == "script_struct" and tn.endswith("_dog") and tn[:-4] in zone_of_group:
            zone = zone_of_group[tn[:-4]]
            # Special-round enemies share Kino's dog spawn points.
            keys = {"script_noteworthy": SPECIAL_TAGS}
            special_spot = special_spot if special_spot is not None else vec(e["origin"])
        if zone:
            keys.update({"classname": "script_struct", "targetname": f"{zone}_spawns"})
            origin = vec(e["origin"])
            group = tn[:-5] if tn.endswith("_rise") else tn[:-4] if tn.endswith("_dog") else tn
            if THEATER_GROUP and group == THEATER_GROUP:
                origin = floor_under(aisle_node(origin, pathnodes))
                theater_moved += 1
            elif keys["script_noteworthy"] == "riser_location":
                # Kino only: its theater risers sit between seat rows. STH's are on the floor and
                # its path nodes 28 units up, so snapping made zombies rise from mid-air.
                # (Kino's risers stay at their BO1 spots in the stands: snapping them onto the floating
                # path nodes made them rise in mid-air. snap_to_pathnode / floor_under kept for reference.)
                if origin is None:
                    dropped += 1
                    continue
                if not has_dog_spots:
                    # No dog structs (Stairway to Hell): special-round enemies share the riser spots.
                    keys["script_noteworthy"] += " " + SPECIAL_TAGS
                    special_spot = special_spot if special_spot is not None else origin
            add_entity(keys, origin, vec(e.get("angles", "0 0 0")))
            spots += 1
    stats["spawn spots"] = spots
    stats["risers dropped (no floor node)"] = dropped
    if THEATER_GROUP:
        stats["theater spawns moved to the aisle"] = theater_moved

    # Special-round spawners (AI copied from other maps' zones by tools/ai_assets.py). The scripts
    # move each spawned AI to a *_location struct, so the spawner itself just needs to be in the map.
    for keys in SPECIAL_SPAWNERS:
        add_entity(dict(keys), special_spot, np.zeros(3))
    stats["special spawners"] = len(SPECIAL_SPAWNERS)

    # --- Player respawn points (bleed-out / spectator respawn), copied as-is ------------------------
    resp = 0
    for e in ents:
        tn = e.get("targetname", "")
        if tn == "player_respawn_point" or tn.startswith("player_respawn_point_"):
            keys = {k: v for k, v in e.items() if k not in ("origin", "angles")}
            add_entity(keys, vec(e["origin"]), vec(e.get("angles", "0 0 0")))
            resp += 1
    stats["respawn structs"] = resp
    return stats


# --- Economy: power switch, perks, mystery box, wall buys ------------------------------------------
# Stairway to Hell's BO1 mod reused spare perk ids for its BO2 perks.
BO1_PERK_IDS = {"specialty_bulletaccuracy": "specialty_grenadepulldeath",  # Electric Cherry
                "specialty_bulletdamage": "specialty_nomotionsensor"}      # Vulture Aid
PERK_MODELS = {  # Kino perk -> BO2 machine model (zm_transit set)
    "specialty_armorvest": "zombie_vending_jugg",
    "specialty_fastreload": "zombie_vending_sleight",
    "specialty_quickrevive": "zombie_vending_revive",
    "specialty_rof": "zombie_vending_doubletap2",
    "specialty_weapupgrade": "p6_anim_zm_buildable_pap",
    "specialty_longersprint": "zombie_vending_marathon",
    "specialty_deadshot": "zombie_vending_ads",                   # STH-converted model (build_props EXACT_NAMES)
    "specialty_additionalprimaryweapon": "zombie_vending_three_gun",  # from zm_highrise
    "specialty_flakjacket": "zombie_vending_nuke",                # PhD, STH-converted model
    "specialty_grenadepulldeath": "p6_zm_vending_electric_cherry_off",  # from zm_prison
    "specialty_nomotionsensor": "p6_zm_vending_vultureaid",       # from zm_buried  # (Kino has none; its Stamin-Up is an EXTRA_PERK)
}
# Kino wall weapon -> (BO2 weapon, world model). Kino's own chalk outlines stay on the walls.
WALL_WEAPONS = {
    "ithaca_zm": ("870mcs_zm", "t6_wpn_shotty_870mcs_world"),
    "mp5k_zm": ("mp5k_zm", "t6_wpn_smg_mp5_world"),
    "m14_zm": ("m14_zm", "t6_wpn_ar_m14_world"),
    "mp40_zm": ("qcw05_zm", "t6_wpn_smg_chicom_world"),
    "m16_zm": ("m16_zm", "t6_wpn_ar_m16a2_world"),
    "frag_grenade_zm": ("frag_grenade_zm", "t6_wpn_grenade_frag_world"),
    "rottweil72_zm": ("rottweil72_zm", "t6_wpn_shotty_olympia_world"),
    "pm63_zm": ("beretta93r_zm", "t6_wpn_pistol_b2023r_world"),
    "ak74u_zm": ("ak74u_zm", "t6_wpn_smg_ak74u_world"),
    "mpl_zm": ("mp5k_zm", "t6_wpn_smg_mp5_world"),
    "ppsh_zm": ("ppsh_zm", "weapon_zombie_ppsh_smg"),  # Stairway to Hell's secret-room wall gun: the real BO1 PPSh
}
if C.MAP == "derberg":
    # Real BO1 guns (tools/build_derberg_weapons.py): the wall buy keeps the BO1 weapon name and shows
    # its BO1 world model (converted under its exact name by build_props.py).
    def _bo1_world_model(w):
        p = os.path.join(C.DUMP, "out/weapons", w)
        if not os.path.exists(p):
            return None
        parts = open(p, encoding="latin1").read().split("\\")
        f = dict(zip(parts[1::2], parts[2::2]))
        return f.get("worldModel") or None
    _costs = os.path.join(C.BUILD, "derberg_wall_costs.json")
    _ported = json.load(open(_costs))["wall"] if os.path.exists(_costs) else {}
    WALL_WEAPONS = {w: (w, _bo1_world_model(w)) for w in _ported if _bo1_world_model(w)}
    WALL_WEAPONS["stg44_zm"] = ("mp44_zm", "t6_wpn_ar_stg44_world")  # BO1 has no STG-44: Origins' MP44
    WALL_WEAPONS["ks23_zm"] = ("870mcs_zm", "t6_wpn_shotty_870mcs_world")  # KS-23 is BO1 campaign-only: BO2 Remington 870 MCS (owner 6 Dec)
EXTRA_PERKS = [
    ("specialty_longersprint", "zombie_vending_marathon", (1491.0, 143.7, -16.0), 180),  # Stamin-Up, dining room (Speed Cola's wall)
    ("specialty_scavenger", "zombie_vending_tombstone", (-1279.0, 486.0, -8.0), 0),      # Tombstone, alleyway
]
if C.MAP != "kino":
    EXTRA_PERKS = []  # Kino-only additions (coordinates are Kino's)
MAGICBOX_TEMPLATE = C.ex("magicbox_template.json")


SCRIPT_TRIGGERS = {"sth": ("enable_gravity", "end_game") + tuple(f"bear{i}" for i in range(1, 9)),
                   # Derberg: bridge zone trigger, the two turret buy triggers (BO1 auto-named).
                   "derberg": ("trig_bridge_zone", "auto113984", "auto114031")}
COIL_TIP_DROP = 36  # tesla coils hang upside down from their origin


def _coils():
    p = C.ex("props.json")
    if not os.path.exists(p):
        return []
    return [pl["origin"] for pl in json.load(open(p))["placements"] if "tesla_coil" in pl["model"]]


COILS = _coils()


def build_economy(ents, add_entity, add_trigger):
    """add_trigger(keys, bo1_trigger_entity) adds a trigger_use with the BO1 trigger's brushes."""
    by_target = {}
    for e in ents:
        if "targetname" in e:
            by_target.setdefault(e["targetname"], []).append(e)
    stats = {}

    # Power: Kino's lever trigger; the lever model is already placed as scenery (elec_switch).
    for t in by_target.get("use_elec_switch", []):
        add_trigger({"classname": "trigger_use", "targetname": "use_elec_switch"}, t)
    stats["power switch"] = len(by_target.get("use_elec_switch", []))

    # Perks + Pack-a-Punch: one zm_perk_machine struct per Kino machine (BO2 spawns trigger/clip).
    perks = 0
    for t in ents:
        if t.get("targetname") in ("zombie_vending", "zombie_vending_upgrade"):
            perk = t.get("script_noteworthy")
            perk = BO1_PERK_IDS.get(perk, perk)
            machine = next((m for m in by_target.get(t.get("target"), []) if m.get("classname") == "script_model"), None)
            if machine is None:  # some machines have no targetname: nearest vending model
                tpos = vec(t["origin"])
                near = [m for m in ents if m.get("classname") == "script_model" and "vending" in m.get("model", "")
                        and np.linalg.norm(vec(m["origin"])[:2] - tpos[:2]) < 64]
                machine = near[0] if near else None
            if perk in PERK_MODELS and machine:
                # BO1 and BO2 machine models share an orientation: Kino's angles carry over as-is.
                keys = {"classname": "script_struct", "targetname": "zm_perk_machine",
                        "script_noteworthy": perk, "model": PERK_MODELS[perk]}
                mo, ma = vec(machine["origin"]), vec(machine.get("angles", "0 0 0"))
                if perk == "specialty_weapupgrade":
                    # BO2 spawns Pack-a-Punch's "please wait" sign from the struct it targets
                    # (getstruct(target) with no target is a script error). Offset as on zm_transit.
                    keys["target"] = "pap_flag_struct"
                    y = np.radians(ma[1])
                    lx, ly, lz = 29.0, 13.5, 49.5
                    fo = np.array([mo[0] + lx * np.cos(y) - ly * np.sin(y), mo[1] + lx * np.sin(y) + ly * np.cos(y), mo[2] + lz])
                    add_entity({"classname": "script_struct", "targetname": "pap_flag_struct", "model": "zombie_sign_please_wait"},
                               fo, np.array([0, ma[1] + 180, -180]))
                add_entity(keys, mo, ma)
                perks += 1
    # Extra BO2 perks from the zm_transit set, using the same angle convention as Kino's machines
    # (the wall sits at yaw + 90).
    for perk, model, origin, yaw in EXTRA_PERKS:
        add_entity({"classname": "script_struct", "targetname": "zm_perk_machine",
                    "script_noteworthy": perk, "model": model}, np.array(origin, float), np.array([0, yaw, 0]))
        perks += 1
    stats["perk machines"] = perks

    # Mystery box: treasure_chest_use struct + zmcore_MagicBox zbarrier at each Kino box model.
    box_tmpl = json.load(open(MAGICBOX_TEMPLATE))
    boxes = 0
    for t in by_target.get("treasure_chest_use", []):
        name = t["script_noteworthy"]
        box = next((m for m in by_target.get(name + "_box", []) if m.get("classname") == "script_model"), None)
        if box:
            o, a = vec(box["origin"]), vec(box.get("angles", "0 0 0"))
        else:
            # trigger -> lid -> script_origin; the box sits 3 below that origin, yawed -90 from it
            lid = next(iter(by_target.get(t.get("target"), [])), {})
            org = next((m for m in by_target.get(lid.get("target"), []) if m.get("classname") == "script_origin"), None)
            if not org:
                continue
            o, a = vec(org["origin"]) - [0, 0, 3], vec(org.get("angles", "0 0 0")) - [0, 90, 0]
        keys = {"classname": "script_struct", "targetname": "treasure_chest_use", "script_noteworthy": name,
                "zombie_cost": t.get("zombie_cost", "950")}
        if "start_exclude" in t:
            keys["start_exclude"] = t["start_exclude"]
        add_entity(keys, o, a)
        add_entity(dict(box_tmpl, script_noteworthy=name + "_zbarrier"), o, a)
        boxes += 1
    stats["box locations"] = boxes

    # Wall buys: Kino's trigger brush + a script_model showing the BO2 weapon.
    walls = 0
    for t in by_target.get("weapon_upgrade", []):
        bo2 = WALL_WEAPONS.get(t.get("zombie_weapon_upgrade"))
        target = next((m for m in by_target.get(t.get("target"), []) if m.get("classname") == "script_model"), None)
        if not bo2 or not target:
            continue
        add_trigger({"classname": "trigger_use", "targetname": "weapon_upgrade", "target": t["target"],
                     "zombie_weapon_upgrade": bo2[0]}, t)
        add_entity({"classname": "script_model", "targetname": t["target"], "model": bo2[1]},
                   vec(target["origin"]), vec(target.get("angles", "0 0 0")))
        walls += 1
    stats["wall buys"] = walls

    # Map-script triggers kept as-is for the level GSC (Stairway to Hell: gravity lever, buyable
    # ending, easter-egg bottles).
    passthrough = 0
    for t in ents:
        tn = t.get("targetname", "")
        if tn in SCRIPT_TRIGGERS.get(C.MAP, ()) and t.get("model", "").startswith("*"):
            add_trigger({"classname": t["classname"], "targetname": tn}, t)
            passthrough += 1
    stats["script triggers"] = passthrough

    # Traps: zombie_trap kill volume -> target group of pull switches (trigger_use), handle/light
    # script_models (already placed as scenery) and fx/sound structs. All run as electric zappers:
    # zm_transit has the electric effects but no fire ones.
    traps = 0
    if C.MAP == "derberg":
        # Derberg's bridge zapper (BO1 _berg_elec_trap) as a stock BO2 electric trap: kill volume
        # "bridge_trap" -> zombie_trap, pull switch, fx structs; handle + light join the group in
        # build_props (TRAP_GROUP). Usable once the bridge is down, as in BO1.
        grp = "bridge_trap_grp"
        for t in ents:
            tn = t.get("targetname", "")
            if tn == "bridge_trap" and t.get("classname") == "trigger_multiple" and t.get("model", "").startswith("*"):
                add_trigger({"classname": "trigger_multiple", "targetname": "zombie_trap", "target": grp,
                             "script_noteworthy": "electric", "script_flag_wait": "bridge_down",
                             "zombie_cost": "1000", "spawnflags": t.get("spawnflags", "1")}, t)
                traps += 1
            elif tn == "bridge_electric_trap" and t.get("model", "").startswith("*"):
                add_trigger({"classname": "trigger_use", "targetname": grp}, t)
            elif tn == "bridge_trap" and t.get("classname") == "script_struct":
                add_entity({"classname": "script_struct", "targetname": grp}, vec(t["origin"]), vec(t.get("angles", "0 0 0")))
        # Turrets (BO1 misc_turret, spawned by the level script with spawnturret) and their buy triggers.
        for t in ents:
            if t.get("classname") == "misc_turret" and t.get("targetname") == "bergturret":
                add_entity({"classname": "script_struct", "targetname": "bergturret", "target": t.get("target", "")},
                           vec(t["origin"]), vec(t.get("angles", "0 0 0")))
        # Script-only points: box location lights (map board), dog-round sky fx, bridge sound.
        for t in ents:
            tn = t.get("targetname", "")
            if tn in ("magic_box_loc_light", "dogroundfxstruct", "bridge_audio"):
                keys = {"classname": "script_struct", "targetname": tn}
                if "script_noteworthy" in t:
                    keys["script_noteworthy"] = t["script_noteworthy"]
                add_entity(keys, vec(t["origin"]), vec(t.get("angles", "0 0 0")))
        stats["turrets"] = sum(1 for t in ents if t.get("classname") == "misc_turret")
    for t in ents:
        if t.get("targetname") != "zombie_trap":
            continue
        add_trigger({"classname": "trigger_multiple", "targetname": "zombie_trap", "target": t["target"],
                     "script_noteworthy": "electric", "script_string": t.get("script_string", ""),
                     "spawnflags": t.get("spawnflags", "1")}, t)
        for part in by_target.get(t["target"], []):
            if part.get("classname") == "trigger_use":
                add_trigger({"classname": "trigger_use", "targetname": t["target"]}, part)
            elif part.get("classname") == "script_struct":
                # Emit from the tesla coil hanging above this point (BO1 put the fx struct on the floor).
                o = vec(part["origin"])
                coil = next((c for c in COILS if np.linalg.norm(np.array(c[:2]) - o[:2]) < 12), None)
                if coil is not None:
                    o = np.array([o[0], o[1], coil[2] - COIL_TIP_DROP])
                add_entity({"classname": "script_struct", "targetname": t["target"]}, o, vec(part.get("angles", "0 0 0")))
        traps += 1
    if traps:
        # The client registers the electrified overlay from zm_traps structs; the server registers
        # it from the traps themselves. Without this the client disconnects (EXE_CLIENT_FIELD_MISMATCH).
        add_entity({"classname": "script_struct", "targetname": "zm_traps", "script_noteworthy": "electric"},
                   np.zeros(3), np.zeros(3))
    stats["traps"] = traps

    # Teleporter: stage mainframe ("core") trigger, foyer pad trigger, and destination origins.
    tele = 0
    for t in ents:
        tn = t.get("targetname", "")
        if C.MAP == "derberg" and t.get("classname") == "trigger_use" and (tn.startswith("trigger_teleport_pad_") or tn == "trigger_teleport_core"):
            # Der Riese-style: three pad triggers + the mainframe ("core") trigger, linked by the level script.
            keys = {"classname": "trigger_use", "targetname": tn}
            for k in ("target", "script_noteworthy"):
                if k in t:
                    keys[k] = t[k]
            add_trigger(keys, t)
            tele += 1
        elif tn == "trigger_teleport_pad_0":
            add_trigger({"classname": "trigger_use", "targetname": "trigger_teleport_pad_0", "target": t["target"]}, t)
            pad = next((p for p in by_target.get(t["target"], []) if p.get("classname") == "trigger_use"), None)
            if pad:
                add_trigger({"classname": "trigger_use", "targetname": t["target"]}, pad)
            tele += 1
    for e in ents:
        tn = e.get("targetname", "")
        if e.get("classname") == "script_origin" and tn.startswith(("projroom_teleport_player", "theater_teleport_player", "ee_teleport_player",
                                                                      "origin_teleport_player_", "teleport_room_")):
            add_entity({"classname": "script_origin", "targetname": tn}, vec(e["origin"]), vec(e.get("angles", "0 0 0")))
            tele += 1
    stats["teleporter ents"] = tele

    # Music easter egg: the three meteor rocks (zombie_meteor_chunk_* props) each have a use trigger.
    meteors = 0
    for t in ents:
        if t.get("targetname") == "meteor_egg_trigger":
            add_trigger({"classname": "trigger_use", "targetname": "meteor_egg_trigger"}, t)
            meteors += 1
    stats["meteor egg triggers"] = meteors
    return stats


def densify_pathnodes(P, clip, max_pair=256, step=96, low=12, merge=72, avoid=(), avoid_margin=160):
    """Extra path nodes between BO1 nodes that are too far apart for BO2 to link at load.

    Stairway to Hell's nodes are ~120 units apart (Kino's ~65); BO2 leaves most of them unlinked
    and zombies can't path to players. For every pair within max_pair with a clear line (tested
    `low` units below node height, which is under the window sills, so windows stay traversal-only)
    and floor all the way along, nodes are added every `step` units. Returns the new points.
    Kept sparse (step 96, merge 72: ~1200 nodes total): BO2 links every node pair at load, and
    ~3300 nodes left the game stuck at "awaiting challenge". No fill-ins within avoid_margin of
    the `avoid` boxes (door parts): closed doors disconnect every link through them, and STH's
    full-width doors hit "Max number of disconnected paths exceeded" with fill-ins next to them."""
    solid = np.array([np.r_[b["mins"], b["maxs"]] for b in clip["brushes"] if b["submodel"] == 0 and b["contents"] & 1])
    mins, maxs = solid[:, :3] + 0.5, solid[:, 3:] - 0.5

    def blocked(a, b):
        d = b - a
        with np.errstate(divide="ignore", invalid="ignore"):
            t1, t2 = (mins - a) / d, (maxs - a) / d
        inside = (a >= mins) & (a <= maxs)
        lo = np.where(d == 0, np.where(inside, -np.inf, np.inf), np.minimum(t1, t2))
        hi = np.where(d == 0, np.where(inside, np.inf, -np.inf), np.maximum(t1, t2))
        tn, tf = lo.max(1), hi.min(1)
        return bool(((tn <= tf) & (tf >= 0) & (tn <= 1)).any())

    def has_floor(p):
        s = (solid[:, 0] <= p[0]) & (p[0] <= solid[:, 3]) & (solid[:, 1] <= p[1]) & (p[1] <= solid[:, 4])
        tops = solid[s, 5]
        return bool(((tops <= p[2]) & (tops >= p[2] - 60)).any())

    added = []
    for i in range(len(P)):
        for j in range(i + 1, len(P)):
            a, b = P[i], P[j]
            dist = np.linalg.norm((b - a)[:2])
            if dist > max_pair or dist < step or abs(b[2] - a[2]) > 0.7 * dist + 8:
                continue
            if blocked(a - [0, 0, low], b - [0, 0, low]):
                continue
            n = int(np.ceil(dist / step))
            pts = [a + (b - a) * k / n for k in range(1, n)]
            if not all(has_floor(p) for p in pts):
                continue
            added.extend(pts)
    out = []
    allp = list(P)
    for p in added:
        if any(((p >= mn - avoid_margin) & (p <= mx + avoid_margin)).all() for mn, mx in avoid):
            continue
        if min(np.linalg.norm(np.array(allp) - p, axis=1)) >= merge:
            out.append(p)
            allp.append(p)
    return out
