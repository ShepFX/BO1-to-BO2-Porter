"""BO1 compiled path network -> BO2 BSP/pathdata.json (read by the OAT fork's GameWorldMp linker).

Why: OAT's BSP compiler ships 0 path nodes, so BO2 builds the network from node entities at load
(g_connectpaths) and drops every node_negotiation_begin ("cannot find animscript"): no window
climbs, jump-downs or climb-ups. Instead we take the network BO1's map compiler built (dumped with
the fork's T5 path dumper: Unlinker --include-assets gameworldsp) and compile it into the map.

Node i of the dump is node entity i of the BO1 .ents (same order and origins, checked 6 Dec), so
the porter's window edits are applied by index:
  - ledged windows: climb begin/end move to the rebuilt zbarrier layout (B, B + 80d)
  - flat (walk-in) windows: the 40-unit mantle floats zombies in BO2, so begin/end become plain
    nodes and their link a normal walk link (the window clip, DYNAMIC_PATH, blocks it until the
    boards are down)
  - other traversals: BO1 animscript -> BO2 one (gameplay.bo2_animscript); unsupported ones lose
    their traversal link
Node count is unchanged, so BO1's path visibility (n*(n-1) bits in both games) is copied as is.
BO2 extras: per-link flags and node spawnflags bits 20/21. Stock maps (zm_nuked) set both on open
ground (link flags 40 = 8|32), so every link/node gets them.
"""
import json
import math
import os

import mapcfg as C

SRC = C.ex("bo1_pathdata.json")
LINK_FLAGS = 40
NODE_FLAGS = 0x300000
LEAF_MAX = 12


def available():
    return C.MAP == "derberg" and os.path.exists(SRC)


def _tree(nodes):
    """kd-tree like stock maps: split on x/y at the median, child[0] = coord < dist."""
    out = []

    def build(idx):
        me = len(out)
        out.append(None)
        if len(idx) <= LEAF_MAX:
            out[me] = {"axis": -1, "dist": 0.0, "nodes": idx}
            return me
        ext = [max(nodes[i]["origin"][a] for i in idx) - min(nodes[i]["origin"][a] for i in idx) for a in (0, 1)]
        axis = 0 if ext[0] >= ext[1] else 1
        vals = sorted(nodes[i]["origin"][axis] for i in idx)
        dist = vals[len(vals) // 2]
        lo = [i for i in idx if nodes[i]["origin"][axis] < dist]
        hi = [i for i in idx if nodes[i]["origin"][axis] >= dist]
        if not lo or not hi:  # all on one coordinate: stop splitting
            out[me] = {"axis": -1, "dist": 0.0, "nodes": idx}
            return me
        out[me] = {"axis": axis, "dist": dist, "child": [build(lo), build(hi)]}
        return me

    build(list(range(len(nodes))))
    return out


def build(ents, windows, bo2_animscript, out_path):
    """ents: BO1 entities (gameplay input). windows: gameplay.PATH_WINDOWS entries
    {"begin": ent, "end": ent or None, "B": xyz, "E": xyz, "flat": bool}."""
    src = json.load(open(SRC))
    node_ents = [e for e in ents if e.get("classname", "").startswith("node_")]
    nodes = src["nodes"]
    assert len(node_ents) == len(nodes), (len(node_ents), len(nodes))
    index = {id(e): i for i, e in enumerate(node_ents)}
    out = []
    for n in nodes:
        out.append({"type": n["type"], "spawnflags": NODE_FLAGS | (n["spawnflags"] & 0x8000),
                    "targetname": n["targetname"], "script_linkName": n["script_linkName"],
                    "script_noteworthy": n["script_noteworthy"], "target": n["target"],
                    "animscript": n["animscript"], "origin": list(n["origin"]), "angle": n["angle"],
                    "forward": list(n["forward"]), "radius": n["radius"], "minUseDistSq": n["minUseDistSq"],
                    "links": [[l[0], l[1], 0, l[3], LINK_FLAGS] for l in n["links"]]})

    def plain(i):
        out[i]["type"] = 1
        out[i]["animscript"] = ""
        out[i]["spawnflags"] = NODE_FLAGS
        for l in out[i]["links"]:
            l[3] = 0

    moved, flat, window_begins = set(), 0, set()
    for w in windows:
        b = index.get(id(w["begin"]))
        e = index.get(id(w["end"])) if w.get("end") is not None else None
        if b is None:
            continue
        window_begins.add(b)
        # Named after the window (goal.target): the map script cuts begin<->end while boards are up.
        # BO2's blocker_disconnect_paths is an empty stub, so without this zombies path through
        # boarded windows on their way elsewhere.
        out[b]["targetname"] = w["name"]
        if e is not None:
            out[b]["target"] = w["name"] + "_end"
            out[e]["targetname"] = w["name"] + "_end"
        if w["flat"]:
            plain(b)
            if e is not None:
                plain(e)
            flat += 1
            continue
        out[b]["origin"] = [float(x) for x in w["B"]]
        moved.add(b)
        if e is not None:
            out[e]["origin"] = [float(x) for x in w["E"]]
            moved.add(e)
        out[b]["animscript"] = "zm_mantle_over_40"

    renamed, dropped = {}, 0
    for i, n in enumerate(out):
        if n["type"] != 17 or i in window_begins:
            continue
        end = next((l[1] for l in n["links"] if l[3]), None)
        drop = n["origin"][2] - out[end]["origin"][2] if end is not None else None
        anim = bo2_animscript(n["animscript"], drop)
        if anim:
            renamed[f'{n["animscript"]}->{anim}'] = renamed.get(f'{n["animscript"]}->{anim}', 0) + 1
            n["animscript"] = anim
        else:
            n["links"] = [l for l in n["links"] if not l[3]]
            plain(i)
            if end is not None and not any(l[3] for m in out for l in m["links"] if l[1] == end):
                plain(end)
            dropped += 1

    for i, n in enumerate(out):  # moved nodes: link lengths both ways
        for l in n["links"]:
            if i in moved or l[1] in moved:
                l[0] = math.dist(n["origin"], out[l[1]]["origin"])

    js = {"nodes": out, "pathVis": src["pathVis"], "tree": _tree(out)}
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    json.dump(js, open(out_path, "w"))
    trav = sum(1 for n in out if n["type"] == 17)
    print(f"pathdata: {len(out)} nodes, {sum(len(n['links']) for n in out)} links, {trav} traversals "
          f"({len(moved) // 2} window climbs moved, {flat} flat windows walk-in, {dropped} dropped), "
          f"{len(js['tree'])} tree nodes; {renamed}")
    return js
