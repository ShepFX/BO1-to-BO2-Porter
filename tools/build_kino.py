"""Build map_gfx.glb + map_col.glb for Kino der Toten (stage 1: placeholder materials, open map).

Inputs (paths relative to the t6-custom-map folder):
  husky-cli/exported_maps/black_ops/sp/zombie_theater/zombie_theater.obj   world geometry (Husky)
  kino-extract/kino_clipmap.json                                          collision (read_t5_clipmap.py)
  kino-dump/out/maps/zombie_theater.d3dbsp.ents                           entities (OAT Unlinker)
"""
import collections
import json, os, re, sys
import mapcfg as C
import numpy as np
import obj_load
import gameplay
import pathdata
import reflection_probe
import dog_asd
import doors
from glb import GlbWriter, to_gltf, yaw_matrix

ROOT = os.path.join(os.path.dirname(__file__), "..")
OBJ = C.HUSKY + ".obj"
CLIP = C.ex("kino_clipmap.json")
ENTS = C.ENTS
OUT = os.path.join(C.BUILD, f"zone_raw/{C.T6}/bsp")

# Collision terrain cap. The real linker limit is 0xFFFF AABB-tree entries (about two tris each), so
# this can go higher than 65535; PORT_MAX_TERRAIN overrides it for testing.
MAX_TERRAIN_TRIS = int(os.environ.get("PORT_MAX_TERRAIN", 65535))
SPAWN_GROUP, SPAWNER_GROUP, ZONE = "initial_spawn_points", "zone_start_spawners", "zone_start"

# Stage 1 placeholders: Kino material keyword -> stock BO2 world material in zm_transit.
PLACEHOLDERS = [
    (("black",), "wpc/global_black"),
    (("carpet", "velvet", "curtain", "cloth"), "wpc/cloth_carpet_red"),
    (("brick",), "wpc/brick_wall_clean_plain"),
    (("concrete", "cement", "rock", "stone", "rubble", "trashpile", "ter_"), "wpc/ch_concrete_base_01"),
    (("wood", "door", "floor", "reel", "chair"), "wpc/core_wood_dark"),
    (("plaster", "wallpaper", "ceiling"), "wpc/plaster_wall_wallpaper07_base"),
    (("tile",), "wpc/ceramic_floor_tile_large_tan"),
    (("metal", "rebar", "beam", "gantry", "pipe", "chain", "fence", "trim"), "wpc/metal_wall_painted_grey"),
]
DEFAULT_PLACEHOLDER = "wpc/plaster_wall_wallpaper07_base"
# Surfaces with no usable material yet (tools/shadow/sky, or decals whose BO1 material wasn't in the map zone).
SKIP_GFX = ("caulk", "shadow", "sky", "extracam", "hdrportal")
GLOW_CARDS = {"incandescent_white"}
MATERIAL_MAP = C.ex("material_map.json")
MATERIALS_DIR = os.path.join(C.BUILD, f"zone_raw/{C.T6}/materials")
PROPS = C.ex("props.json")
MOON_COLOR = (0.55, 0.62, 0.78)
MOON_INTENSITY = 0.6
SURFACE_MATERIALS = C.ex("kino_surface_materials.json")
SURFACE_MAP = C.ex("surface_material_map.json")
BRUSHMODELS = C.ex("kino_brushmodels.json")
# Brush models that stay out for now: buyable doors, window barrier boards (pfNN_auto1) and the
# teleporter cable's "on" state. Everything else (exploder chunks, roof sections...) is static.
# quad_roof_crumble_fx_origin_*: roof chunks BO1 deletes at load (zombie_theater_quad.gsc);
# theater_extracam_screen: hidden at load in BO1.
DYNAMIC_BMODEL = re.compile(r"(door|^pf\d+_auto\d+$|link_cable_o(n|ff)|curtains_clip|^quad_roof_crumble_fx_origin_|^theater_extracam_screen$)")


def surface_type(t6_material):
    """BO2 gfx surface type from the technique the material ended up with."""
    p = os.path.join(MATERIALS_DIR, t6_material + ".json")
    tech = json.load(open(p))["techniqueSet"] if os.path.exists(p) else ""
    if "unlitdecal" in tech or "unlit_add" in tech:
        return "emissive_transparent"
    if "unlit" in tech:
        return "emissive_opaque"
    if "_b0" in tech:
        return "lit_transparent"
    return "lit_opaque"


def placeholder_for(mat):
    low = mat.lower()
    for keys, t6 in PLACEHOLDERS:
        if any(k in low for k in keys):
            return t6
    return DEFAULT_PLACEHOLDER


def load_ents():
    txt = open(ENTS, encoding="latin-1").read()
    return [dict(re.findall(r'"([^"]*)" "([^"]*)"', b)) for b in re.findall(r"\{([^{}]*)\}", txt)]


def vec(s):
    return [float(x) for x in s.split()]


def flag_names(value, table):
    return [name for bit, name in table if value & bit]


CONTENT_BITS = [(1, "solid"), (2, "foliage"), (0x10, "transparent"), (0x20, "water"), (0x40, "canshootclip"),
                (0x80, "clipmissile"), (0x200, "vehicleclip"), (0x400, "itemclip"), (0x800, "sky"),
                (0x1000, "ainosight"), (0x2000, "clipshot"), (0x10000, "playerclip"), (0x20000, "monsterclip"),
                (0x1000000, "interactible"), (0x8000000, "detail"), (0x10000000, "structural"), (0x80000000, "nodrop")]
SURFACE_BITS = [(1, "nodamage"), (2, "slick"), (4, "sky"), (8, "ladder"), (0x10, "noimpact"), (0x20, "nomarks"),
                (0x80, "nodraw"), (0x100, "nopenetrate"), (0x1000, "caulk"), (0x2000, "nosteps"), (0x4000, "nonsolid"),
                (0x4000000, "mantleon"), (0x8000000, "mantleover"), (0x10000000, "mount")]
SURFACE_TYPES = ["", "bark", "brick", "carpet", "cloth", "concrete", "dirt", "flesh", "foliage", "glass", "grass",
                 "gravel", "ice", "metal", "mud", "paper", "plaster", "rock", "sand", "snow", "water", "wood",
                 "asphalt", "ceramic", "plastic", "rubber", "cushion", "fruit", "paintedmetal", "player",
                 "tallgrass", "riotshield"]


def hull_faces(H):
    """Outward triangles of the convex hull of points H (a BO1 brush's corners), via qhull."""
    from scipy.spatial import ConvexHull
    H = np.unique(np.round(np.asarray(H, np.float64), 3), axis=0)
    try:
        hull = ConvexHull(H, qhull_options="Qt")
    except Exception:
        return []  # flat or degenerate brush: nothing to collide with
    c = H.mean(0)
    tris = []
    for simplex, eq in zip(hull.simplices, hull.equations):
        a, b, d = H[simplex]
        if np.cross(b - a, d - a) @ eq[:3] < 0:
            b, d = d, b
        tris.append((a, b, d))
    return tris


def aabb_excess(H):
    """How much thicker (units) a brush's axis-aligned bounds are than the brush itself."""
    from scipy.spatial import ConvexHull
    H = np.unique(np.round(np.asarray(H, np.float64), 3), axis=0)
    try:
        vol = ConvexHull(H).volume
    except Exception:
        return 0.0
    d = np.sort(H.max(0) - H.min(0))
    return (np.prod(np.maximum(d, 1e-3)) - vol) / max(d[1] * d[2], 1.0)


# Rotated brushes collide as their bounds in BO2; ones whose bounds add more than this many units become exact
# collision triangles. Collision vertices are capped at 65535 (16-bit), so only the bad ones fit (12 Dec).
ROT_EXCESS = float(os.environ.get("PORT_ROT_EXCESS", 32))


def is_axial_box(H, tol=0.6):
    lo, hi = H.min(0), H.max(0)
    return bool(np.all((np.abs(H - lo) < tol) | (np.abs(H - hi) < tol)))


def col_material(w, contents, sflags):
    key = (contents, sflags)
    surf = flag_names(sflags, SURFACE_BITS)
    stype = (sflags >> 20) & 0x1F
    if stype:
        surf.append(SURFACE_TYPES[stype])
    extras = {"contentflags": ", ".join(flag_names(contents, CONTENT_BITS)) or "solid"}
    if surf:
        extras["surfaceflags"] = ", ".join(surf)
    return w.material(key, f"col_{contents:08x}_{sflags:08x}", extras)


def angles_matrix(angles):
    """CoD (pitch, yaw, roll) -> 3x3 matrix whose columns are the forward/left/up axes."""
    p, y, r = np.radians(angles)
    sp, cp, sy, cy, sr, cr = np.sin(p), np.cos(p), np.sin(y), np.cos(y), np.sin(r), np.cos(r)
    forward = np.array([cp * cy, cp * sy, -sp])
    right = np.array([-sr * sp * cy + cr * sy, -sr * sp * sy - cr * cy, -sr * cp])
    up = np.array([cr * sp * cy + sr * sy, cr * sp * sy - sr * cy, cr * cp])
    return np.stack([forward, -right, up], axis=1)


def brushmodel_placements(ents):
    """{submodel index: (R, origin) or None if left out}. Brush model geometry is stored
    relative to its entity, so it has to be moved into place."""
    by_model = {e["model"]: e for e in ents if e.get("model", "").startswith("*")}
    _, door_parts = doors.collect(ents)
    out = {}
    for key, e in by_model.items():
        idx = int(key[1:])
        if (e.get("classname") != "script_brushmodel" or DYNAMIC_BMODEL.search(e.get("targetname", ""))
                or idx in door_parts):
            out[idx] = None
        else:
            out[idx] = (angles_matrix(vec(e.get("angles", "0 0 0"))), np.array(vec(e.get("origin", "0 0 0"))))
    return out


def build_gfx(ents):
    V, N, T, G = obj_load.load(OBJ)
    V = np.array(V, np.float64) / 2.54  # Husky exports in cm (x2.54) for Maya
    N = np.array(N, np.float64)
    # Move brush-model surfaces (stored relative to their entity) into place; drop the dynamic ones.
    keep_vertex = np.ones(len(V), bool)
    V_local = V.copy()                      # brush-model verts are entity-local in BO1
    vert_sub = np.zeros(len(V), np.int64)   # owning brush model per vertex
    if os.path.exists(BRUSHMODELS):
        bm = json.load(open(BRUSHMODELS))
        place = brushmodel_placements(ents)
        for model in bm["models"][1:]:
            for si in range(model["startSurfIndex"], model["startSurfIndex"] + model["surfaceCount"]):
                surf = bm["surfaces"][si]
                vs = slice(surf["vertexIndex"], surf["vertexIndex"] + surf["vertexCount"])
                vert_sub[vs] = model["index"]
                pl = place.get(model["index"])
                if pl is None:
                    keep_vertex[vs] = False
                else:
                    R, o = pl
                    V[vs] = V[vs] @ R.T + o
                    N[vs] = N[vs] @ R.T
    V_game = V.copy()
    if C.MAP == "sth":
        # World positions for door parts too (drawn from entity-local geometry): local + BO1 origin.
        _, parts = doors.collect(ents)
        for sub, e in parts.items():
            sel = vert_sub == sub
            if sel.any():
                V_game[sel] = V_local[sel] + vec(e.get("origin", "0 0 0")) + doors.SHIFT.get(sub, 0)
    V = to_gltf(V.astype(np.float32))
    N = to_gltf(N.astype(np.float32))
    T = np.array(T, np.float32)
    T[:, 1] = 1.0 - T[:, 1]  # Husky writes 1-v
    # Baked BO1 lighting as vertex colour (tools/bake_lighting.py); plain white if not baked.
    lp = C.ex("vertex_light.npy")
    L = np.load(lp) if os.path.exists(lp) else np.ones(len(V), np.float32)
    COL = np.stack([L, L, L, np.ones_like(L)], axis=1).astype(np.float32)
    vbin_a = C.ex("kino_gfx_vertices.bin")
    if C.MAP == "derberg" and os.path.exists(vbin_a):
        # BO1 vertex alpha (4th colour byte): fades blend surfaces (terrain *_blend overlays, snow decals)
        # into the ground. Without it they end in hard straight edges (6 Dec). Opaque techniques ignore it.
        raw_a = np.fromfile(vbin_a, np.uint8)
        va = raw_a[:len(raw_a) // 44 * 44].reshape(-1, 44)[:, 19].astype(np.float32) / 255.0
        COL[:len(va), 3] = va[:len(COL)]
    if C.MAP == "sth":
        import sth_lighting
        COL = sth_lighting.tint(V_game, L, ents)
    mat_map = json.load(open(MATERIAL_MAP)) if os.path.exists(MATERIAL_MAP) else {}
    # Group faces by the material BO1 really draws each surface with (Husky's OBJ groups are
    # named after decals for BO1's layered materials). Face -> surface via vertex ranges.
    groups = {}
    top_groups = {}
    top_alpha = None
    skipped = 0
    if os.path.exists(SURFACE_MATERIALS) and os.path.exists(SURFACE_MAP):
        bm = json.load(open(BRUSHMODELS))
        surf_mat = json.load(open(SURFACE_MATERIALS))["surfaceMaterial"]
        smap = json.load(open(SURFACE_MAP))
        vert_t6 = np.full(len(V), "", dtype=object)
        for si, surf in enumerate(bm["surfaces"]):
            vert_t6[surf["vertexIndex"]:surf["vertexIndex"] + surf["vertexCount"]] = smap.get(str(surf_mat[si]), "")
        F_all = np.concatenate([np.array(f, np.int64) for f in G.values()])
        t6_of_face = vert_t6[F_all[:, 0]]
        for t6 in set(t6_of_face):
            sel = t6_of_face == t6
            if t6:
                groups[t6] = F_all[sel]
            else:
                skipped += int(sel.sum())
        # Second layer of BO1 layered surfaces (build_materials.py *_top): same faces, alpha-blended
        # by BO1's per-vertex blend weight (green byte of the GfxWorldVertex colour, 255 = base only).
        top_path = C.ex("surface_material_map_top.json")
        vbin = C.ex("kino_gfx_vertices.bin")
        if os.path.exists(top_path) and os.path.exists(vbin):
            tmap = json.load(open(top_path))
            vert_top = np.full(len(V), "", dtype=object)
            for si, surf in enumerate(bm["surfaces"]):
                tn = tmap.get(str(surf_mat[si]))
                if tn:
                    vert_top[surf["vertexIndex"]:surf["vertexIndex"] + surf["vertexCount"]] = tn
            raw = np.fromfile(vbin, np.uint8)
            vc = raw[:len(raw) // 44 * 44].reshape(-1, 44)[:, 17].astype(np.float32) / 255.0
            invert = os.environ.get("PORT_TOP_INVERT") == "1"
            top_alpha = np.ones(len(V), np.float32)
            top_alpha[:len(vc)] = vc if invert else 1.0 - vc
            top_of_face = vert_top[F_all[:, 0]]
            for tn in set(top_of_face):
                if not tn:
                    continue
                Ft = F_all[top_of_face == tn]
                Ft = Ft[top_alpha[Ft].max(axis=1) > 0.02]   # fully base-only faces need no top layer
                if len(Ft):
                    top_groups[tn] = Ft
    else:
        for mat, faces in G.items():
            if any(s in mat.lower() for s in SKIP_GFX) or mat not in mat_map:
                skipped += len(faces)
                continue
            groups[mat_map[mat]] = np.array(faces, np.int64)
    w = GlbWriter()
    children, tri_total, placeholders = [], 0, 0
    passes = [(t6, F, COL) for t6, F in sorted(groups.items())]
    if top_groups:
        COL_TOP = COL.copy()
        COL_TOP[:, 3] = top_alpha
        passes += [(t6, F, COL_TOP) for t6, F in sorted(top_groups.items())]
        print(f"layered top passes: {len(top_groups)} materials, {sum(len(F) for F in top_groups.values())} tris")
    for t6, F, COLP in passes:
        mat = t6.split("/")[-1]
        stype = surface_type(t6)
        mi = w.material(t6, mat, {"name": t6})
        F = F[keep_vertex[F].all(axis=1)]
        if any(g in mat for g in GLOW_CARDS):
            # BO1 darkens these with lighting; keep bulb-sized ones only.
            Pf = V[F]
            A = 0.5 * np.linalg.norm(np.cross(Pf[:, 1] - Pf[:, 0], Pf[:, 2] - Pf[:, 0]), axis=1)
            F = F[A < 64]
        if not len(F):
            continue
        # Split into chunks that stay under 65535 vertices and triangles each.
        start = 0
        while start < len(F):
            end = min(len(F), start + 20000)
            while True:
                uniq, inv = np.unique(F[start:end].reshape(-1), return_inverse=True)
                if len(uniq) <= 65535 or end - start <= 1:
                    break
                end = start + (end - start) // 2
            local = inv.reshape(-1, 3)
            m = w.mesh(V[uniq], N[uniq], local, mi, T[uniq], COLP[uniq])
            children.append(w.node(f"{mat}_{start}", {"type": stype}, mesh=m))
            tri_total += end - start
            start = end
    # Kino's night sky: a cube of six unlit faces (tools/build_sky.py) around the whole map, so
    # doorways and roof holes show sky instead of zm_transit's skybox.
    sky_path = C.ex("sky.json")
    if os.path.exists(sky_path):
        sky = json.load(open(sky_path))
        center = (V.min(axis=0) + V.max(axis=0)) / 2
        R = float(np.max(V.max(axis=0) - V.min(axis=0))) / 2 + 2000
        for face, info in sky.items():
            c, u, v = (np.array(x, float) for x in info["axes"])
            corners, uvs = [], []
            for tu, tv in ((0, 0), (1, 0), (1, 1), (0, 1)):
                d = c + (2 * tu - 1) * u + (2 * tv - 1) * v          # game-space direction
                corners.append(to_gltf(d * R))
                uvs.append((tu, tv))
            P = np.array(corners, np.float32) + center
            tris = [(0, 1, 2), (0, 2, 3), (0, 2, 1), (0, 3, 2)]
            mi = w.material(info["material"], info["material"].split("/")[-1], {"name": info["material"]})
            normals = np.tile(-to_gltf(c), (4, 1))
            children.append(w.node(f"sky_{face}", {"type": "emissive_opaque"},
                                   mesh=w.mesh(P, normals, tris, mi, np.array(uvs, np.float32), np.ones((4, 4), np.float32))))
        mat_map_extra = [info["material"] for info in sky.values()]
    else:
        mat_map_extra = []

    # Buyable doors: one gfx script_brushmodel per door part, linked to its collision entity.
    _, door_parts = doors.collect(ents)
    door_nodes = []
    if door_parts and groups:
        F_all = np.concatenate(list(groups.values()))
        mat_of = np.concatenate([[t6] * len(f) for t6, f in groups.items()])
        owner = vert_sub[F_all[:, 0]]
        for sub, s in doors.SHIFT.items():   # doors.rebase moved these parts' origins
            V_local[vert_sub == sub] += s
        VL = to_gltf(V_local.astype(np.float32))
        for sub, e in sorted(door_parts.items()):
            sel = owner == sub
            if not sel.any():
                continue
            kids = []
            for t6 in sorted(set(mat_of[sel])):
                Fp = F_all[sel & (mat_of == t6)]
                uniq, inv = np.unique(Fp.reshape(-1), return_inverse=True)
                mi = w.material(t6, t6.split("/")[-1], {"name": t6})
                m = w.mesh(VL[uniq], N[uniq], inv.reshape(-1, 3), mi, T[uniq], COL[uniq])
                kids.append(w.node(f"door_{sub}_{len(kids)}", {"model": "terrain"}, mesh=m))
            extras = {"classname": "script_brushmodel", "model": "*", "GfxAndColLinkNumber": doors.link_number(sub)}
            door_nodes.append(w.node(f"door_gfx_{sub}", extras, matrix=doors.placement(e, prop_matrix), children=kids))
        children.append(w.node("Doors", children=door_nodes))
    doors.GFX_LINKED = {int(w.nodes[i]["name"].split("_")[-1]) for i in door_nodes}

    # Moonlight as the map's sun (lights characters/props). Without one the compiler writes a white
    # sun at intensity 1000, far outside BO2's 0..32 range, which blows out zombies.
    moon_color = MOON_COLOR
    if C.MAP != "kino":
        ws = next(e for e in ents if e.get("classname") == "worldspawn")
        moon_color = tuple(vec(ws.get("suncolor", " ".join(map(str, MOON_COLOR)))))
        if C.MAP == "derberg":
            # The sun is the ONLY light on props here (uniform light grid), while BO1 also baked its lamps
            # into them; Der Berg's deep-blue suncolor (0.2 0.4 0.7) turned grey rocks blue (6 Dec).
            # Keep its brightness, 30% of its saturation.
            c = np.array(moon_color, float)
            lum = float(c @ [0.2126, 0.7152, 0.0722])
            moon_color = tuple(0.3 * c + 0.7 * lum)
            print(f"moonlight: {tuple(round(x, 3) for x in moon_color)}")
    moon = w.light("directional", moon_color, {"intensity": str(MOON_INTENSITY)})
    tilt = np.radians(60)
    Rm = np.array([[1, 0, 0], [0, np.cos(tilt), np.sin(tilt)], [0, -np.sin(tilt), np.cos(tilt)]])
    children.append(w.node("moonlight", {"sunlight": True}, light=moon,
                           matrix=[*Rm[:, 0], 0, *Rm[:, 1], 0, *Rm[:, 2], 0, 0, 2000, 0, 1]))

    # Static props (T6 xmodels from build_props.py).
    props = json.load(open(PROPS)) if os.path.exists(PROPS) else {"models": {}, "placements": []}
    prop_nodes = [w.node(f"prop_{i}", {"xmodel": p["xmodel"]}, matrix=prop_matrix(p["origin"], p["angles"], p["scale"]))
                  for i, p in enumerate(props["placements"])]
    children.append(w.node("Props", children=prop_nodes))

    w.save(os.path.join(OUT, "map_gfx.glb"), children)
    print(f"gfx: {tri_total} tris in {len(children) - 1} meshes, {len(w.materials)} materials "
          f"({placeholders} placeholder), skipped {skipped} tris, {len(prop_nodes)} props")
    # The zone must list the new materials and xmodels so the linker loads them from zone_raw.
    zone = os.path.join(C.BUILD, f"zone_source/{C.T6}.zone")
    prop_lines = {f"xmodel,{m}" for m in props["models"].values()}
    lines = [l for l in open(zone).read().splitlines()
             if not l.startswith("material,kino/") and not l.startswith("xmodel,kino_") and l not in prop_lines]
    lines += [f"material,{m}" for m in sorted(set(mat_map.values()) | set(mat_map_extra) | set(top_groups))]
    lines += [f"xmodel,{m}" for m in sorted(set(props["models"].values()))]
    open(zone, "w").write("\n".join(lines) + "\n")


def convex_clusters(T, tol=8.0):
    """Greedy convex decomposition of a triangle soup (n,3,3; wound to face out): grow clusters of nearby
    triangles while every point stays within tol of the cluster's face planes. Radius and tolerance scale
    with the piece (cliff faces are 400-600 units). Returns point arrays; a flat cluster is pushed 2 units
    back behind its face so the brush has volume."""
    flat = T.reshape(-1, 3)
    diag = float(np.linalg.norm(flat.max(0) - flat.min(0)))
    radius, tol = max(96.0, 0.3 * diag), max(tol, 0.03 * diag)
    N = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
    Dd = (N * T[:, 0]).sum(1)
    Cn = T.mean(1)
    used = np.zeros(len(T), bool)
    out = []
    for seed in range(len(T)):
        if used[seed]:
            continue
        members, pts = [seed], T[seed].copy()
        used[seed] = True
        dist = np.linalg.norm(Cn - Cn[seed], axis=1)
        for j in np.argsort(dist):
            if dist[j] > radius:
                break
            if used[j]:
                continue
            cand = np.vstack([pts, T[j]])
            idx = members + [j]
            if (cand @ N[idx].T - Dd[idx]).max() <= tol:
                members.append(j)
                used[j] = True
                pts = cand
        c = pts - pts.mean(0)
        if np.linalg.svd(c, compute_uv=False)[-1] < 0.5:  # flat: give it thickness behind the face
            nrm = N[members].mean(0)
            nrm /= max(np.linalg.norm(nrm), 1e-9)
            pts = np.vstack([pts, pts - 2.0 * nrm])
        out.append(np.unique(np.round(pts, 3), axis=0))
    return out


def prop_coll_pieces(js, max_depth=8.0):
    """A BO1 xmodel's solid collSurfs -> brush point sets, model space. Each XModelCollTri_s is plane +
    svec/tvec: s = svec.p - svec.w, t likewise; corners (s,t) = (0,0),(1,0),(0,1). BO1 collides with these
    triangles and many pieces are open or concave (a roller door's shutter over an open gap, a teleporter
    pad's dish): one hull would fill them (6 Dec). Nearly convex pieces (faces stuck out past by <= max_depth)
    become one brush; the rest are split by convex_clusters. (Terrain triangles can't be used: the clipmap's
    terrain vertex indices are 16-bit and BO1's own terrain already uses ~62.5k vertices.)"""
    hulls = []
    for surf in js["surfs"]:
        if not surf["contents"] & 1:
            continue
        T = np.array(surf["tris"], float)
        tris = []
        for t in T:
            A = np.array([t[0:3], t[4:7], t[8:11]])
            try:
                tri = np.array([np.linalg.solve(A, [t[3], s0 + t[7], s1 + t[11]]) for s0, s1 in ((0, 0), (1, 0), (0, 1))])
            except np.linalg.LinAlgError:
                continue
            if np.cross(tri[1] - tri[0], tri[2] - tri[0]) @ A[0] < 0:
                tri = tri[::-1]
            tris.append(tri)
        if not tris:
            continue
        P = np.array(tris)
        flat = P.reshape(-1, 3)
        d = flat @ T[:, 0:3].T - T[:, 3]
        depth = min(np.median(d.max(axis=0)), np.median(-d.min(axis=0)))
        thin = (flat.max(0) - flat.min(0)).min() < 1
        if (thin or depth > max_depth) and len(P) <= 3000:
            hulls += convex_clusters(P)
        elif len(flat) >= 4:
            hulls.append(np.unique(np.round(flat, 3), axis=0))
    return hulls


def prop_matrix(origin, angles, scale):
    """Column-major glTF matrix for a CoD (pitch, yaw, roll) placement."""
    R = angles_matrix(angles)                              # model X/Y/Z -> game space
    M = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float)  # game -> glTF
    A = M @ R @ M.T * scale
    t = to_gltf(origin)
    return [*A[:, 0], 0, *A[:, 1], 0, *A[:, 2], 0, *t, 1]


def build_col(ents):
    clip = json.load(open(CLIP))
    w = GlbWriter()
    roots = []

    # World brushes, plus static brush models (exploder chunks, roof sections...) moved into place.
    # Doors, window boards and triggers stay out while the map is fully open.
    place = brushmodel_placements(ents)
    # BO1's window 'clip' pieces (monster clip, removed as boards break) become permanent player
    # clip, so players can't walk out through an unboarded window while zombies still climb in.
    window_clips = {int(e["model"][1:]): (angles_matrix(vec(e.get("angles", "0 0 0"))), np.array(vec(e["origin"])))
                    for e in ents if e.get("script_noteworthy") == "clip" and re.match(r"pf\d+_auto1$", e.get("targetname", ""))}
    # Window approach boxes (window clip origin to its exterior_goal, 48 out each side): the 0x2080 remap
    # below skips them, as each window's sill and frame are 0x2080 bits too, and as zombie clip they held
    # zombies outside the boards where the queue behind them jammed (12 Dec).
    clip_origin = {e["targetname"]: np.array(vec(e["origin"])) for e in ents
                   if e.get("script_noteworthy") == "clip" and re.match(r"pf\d+_auto1$", e.get("targetname", ""))}
    window_boxes = []
    for e in ents:
        if e.get("targetname") == "exterior_goal" and e.get("target") in clip_origin:
            P = np.array([np.array(vec(e["origin"])), clip_origin[e["target"]]])
            window_boxes.append((P.min(0) - [48, 48, 64], P.max(0) + [48, 48, 96]))

    def at_window(H):
        lo, hi = H.min(0), H.max(0)
        return any((lo < bh).all() and (hi > bl).all() for bl, bh in window_boxes)

    print(f"col: {len(window_boxes)} window approaches keep BO1 0x2080 as bullet clip")
    brush_nodes = []
    rot_tris, rot_count = {}, 0
    for b in clip["brushes"]:
        if len(b["hull"]) < 4:
            continue
        H = np.array(b["hull"], np.float64)
        contents = b["contents"]
        if C.MAP == "derberg" and contents & 0x2080 == 0x2080 and not contents & 0x10001 and not at_window(H):
            # BO1's 0x2080 clip brushes stopped players and AI there (stair ramps, door bands, tall clip over
            # railings). As BO2 bullet clip they did the reverse: dogs climbed the raw steps and got stuck,
            # shots couldn't go down stairs or over rails (6 Dec). Player + zombie clip, bullets pass.
            contents = (contents & ~0x2080) | 0x10000 | 0x20000 | 0x8000000
        if b["submodel"] in window_clips:
            R, o = window_clips[b["submodel"]]
            H = H @ R.T + o
            contents = 0x10000 | 0x8000000  # playerclip | detail
        elif b["submodel"] != 0:
            pl = place.get(b["submodel"])
            if pl is None:
                continue
            H = H @ pl[0].T + pl[1]
        mi = col_material(w, contents, b["surfaceFlags"])
        if not is_axial_box(H) and aabb_excess(H) > ROT_EXCESS:
            # Rotated brushes collide in BO2 as their axis-aligned bounds (Der Berg's 25-degree pad stairwell
            # was a solid block up to the landing; 12 Dec): emit their exact hull as collision triangles.
            rot_tris.setdefault((contents, b["surfaceFlags"]), []).extend(hull_faces(H))
            rot_count += 1
            continue
        P = to_gltf(H.astype(np.float32))
        tris = [(0, i, i + 1) for i in range(1, len(P) - 1)]
        m = w.mesh(P, np.tile([0, 1, 0], (len(P), 1)), tris, mi)
        brush_nodes.append(w.node(f"brush_{b['index']}", {"model": "brush"}, mesh=m))
    roots.append(w.node("Brushes", children=brush_nodes))
    rot_nodes = []
    for (cf, sf), T in rot_tris.items():
        mi = col_material(w, cf, sf)
        for gi in range(0, len(T), 20000):
            chunk = np.array(T[gi:gi + 20000], np.float64).reshape(-1, 3)
            P = to_gltf(chunk.astype(np.float32))
            m = w.mesh(P, np.tile([0, 1, 0], (len(P), 1)), np.arange(len(P)).reshape(-1, 3), mi)
            rot_nodes.append(w.node(f"rotbrush_{cf:x}_{gi}", {"model": "terrain"}, mesh=m))
    roots.append(w.node("RotatedBrushes", children=rot_nodes))
    print(f"col: {rot_count} rotated brushes as {sum(len(T) for T in rot_tris.values())} exact collision triangles")

    # Terrain triangles grouped by clipmap material, trimmed to the engine limit by dropping the smallest.
    # Triangles owned by brush models are entity-local: move static ones into place, drop the rest.
    verts = np.array(clip["verts"], np.float64)
    tris = np.array(clip["tris"], np.int64)
    tmat = np.array(clip["triMaterial"], np.int64)
    tsub = np.array(clip.get("triSubmodel", [0] * len(tris)), np.int64)
    P3 = verts[tris]                                   # (n,3,3) per-triangle corners
    usable = np.ones(len(tris), bool)
    for sub in np.unique(tsub[tsub > 0]):
        sel = tsub == sub
        pl = place.get(int(sub))
        if pl is None:
            usable[sel] = False
        else:
            P3[sel] = P3[sel] @ pl[0].T + pl[1]
    a, b_, c = P3[:, 0], P3[:, 1], P3[:, 2]
    area = 0.5 * np.linalg.norm(np.cross(b_ - a, c - a), axis=1)
    area[~usable] = -1
    # Walkable triangles (facing up) always win over wall detail when trimming: a missing floor
    # triangle drops players through the map, a missing sliver of wall trim is never noticed.
    nz = np.cross(b_ - a, c - a)[:, 2] / np.maximum(2 * area, 1e-9)
    score = np.where(area > 1e-4, area + np.where(np.abs(nz) > 0.3, 1e9, 0.0), -1)
    score[~usable] = -1
    keep = np.argsort(-score)[:MAX_TERRAIN_TRIS]
    keep = keep[score[keep] > 0]
    dropped_walk = int(((score > 1e9 - 1) & ~np.isin(np.arange(len(score)), keep)).sum())
    if dropped_walk:
        print(f"WARNING: {dropped_walk} walkable terrain tris dropped by the cap")
    terrain_nodes = []
    mats = clip["materials"]
    # BO1 bakes prop/detail collision as clipshot+clipmissile triangles (0x2080, bullets only); its solid
    # collision came from the models, which BO2 maps built here don't get. Upward/downward faces of those
    # become solid too, so platforms and ledges hold zombies and players (6 Dec: zombies sank into Der
    # Berg's teleporter pads after climbing on). Walls stay bullet-only: no invisible walls.
    flat_face = np.abs(nz) > 0.7
    made_solid = 0
    for mat_idx in np.unique(tmat[keep]):
        sel_all = keep[tmat[keep] == mat_idx]
        cm = mats[mat_idx] if mat_idx >= 0 else {"contentFlags": 1, "surfaceFlags": 0}
        groups = [(sel_all, cm["contentFlags"])]
        if False and C.MAP == "derberg" and cm["contentFlags"] & 0x2080 == 0x2080 and not cm["contentFlags"] & 0x10001:
            # (build 8 hack, off since build 14: real prop collision replaced it, and it turned BO1's
            # walk-through snow lips at doorways into steps)
            groups = [(sel_all[~flat_face[sel_all]], cm["contentFlags"]), (sel_all[flat_face[sel_all]], cm["contentFlags"] | 1)]
            made_solid += int(flat_face[sel_all].sum())
        for gi, (sel, flags) in enumerate(groups):
            if not len(sel):
                continue
            mi = col_material(w, flags, cm["surfaceFlags"])
            P = to_gltf(P3[sel][:, ::-1].reshape(-1, 3).astype(np.float32))  # compiler reverses winding again
            m = w.mesh(P, np.tile([0, 1, 0], (len(P), 1)), np.arange(len(P)).reshape(-1, 3), mi)
            terrain_nodes.append(w.node(f"terrain_{mat_idx}_{gi}", {"model": "terrain"}, mesh=m))
    if made_solid:
        print(f"col: {made_solid} flat bullet-only terrain tris made solid")
    # Static props' own solid collision: BO1 xmodel collSurfs (OAT fork dumps them to out/xmodelcoll/),
    # placed like the props. Without it players walk through doors, crates, tanks... (6 Dec).
    coll_dir = os.path.join(C.DUMP, "out", "xmodelcoll")
    sm_path = os.path.join(C.DUMP, "out", "clipmap", "staticmodels.json")
    if os.path.isdir(coll_dir) and os.path.exists(PROPS) and os.path.exists(sm_path):
        # Only the props BO1's clipmap collides with (staticModelList, OAT fork dump): others (snow mounds,
        # far scenery) were never solid and blocked doors when they were (6 Dec).
        sm_key = lambda m, o: (m, round(o[0]), round(o[1]), round(o[2]))
        solid = {sm_key(e["model"], e["origin"]) for e in json.load(open(sm_path))["staticModels"]}
        cache, prop_brushes, prop_tris = {}, [], []
        # Player/zombie clip only: BO1's bullet collision for props is already in the terrain (0x2080 tris),
        # and solid brushes stopped bullets at chain-link fences (6 Dec).
        mi = col_material(w, 0x10000 | 0x20000 | 0x8000000, 0)
        # Steel railings also stop bullets (owner, 12 Dec: shooting through them looked wrong). Only steel:
        # chain-link fences stay shoot-through.
        steel = re.compile(os.environ.get("PORT_BULLET_PROPS", r"^(p_rus_handrail_|static_berlin_railing)"))
        mi_steel = col_material(w, 0x2080 | 0x10000 | 0x20000 | 0x8000000, 0)
        steel_n = 0
        # Props BO1 already gave hand-made player clip (terrain tris with playerclip/solid, e.g. Der Berg's
        # teleporter pad ramp) keep only that: the decomposed model pieces on top left a lip players
        # couldn't walk over onto the pad (6 Dec).
        pblock = np.array([bool(mats[t]["contentFlags"] & 0x10001) for t in tmat[keep]], bool)
        pc = P3[keep][pblock].mean(1)
        pc = pc[np.argsort(pc[:, 0])]
        skipped = 0

        # Floor heights under props: up-facing collision triangles and tops of BO1's blocking brushes.
        up = P3[keep][np.abs(nz[keep]) > 0.7].mean(1)
        btops = np.array([[ (np.min(h, 0)[0] + np.max(h, 0)[0]) / 2, (np.min(h, 0)[1] + np.max(h, 0)[1]) / 2, np.max(h, 0)[2]]
                          for h in (np.array(b["hull"], np.float64) for b in clip["brushes"]
                                    if b["submodel"] == 0 and len(b["hull"]) >= 4 and b["contents"] & 0x10001)])
        floors = np.concatenate([up, btops]) if len(btops) else up
        floors = floors[np.argsort(floors[:, 0])]
        ground_skipped = 0

        def floor_under(lo, hi):
            c = (lo + hi) / 2
            i0, i1 = np.searchsorted(floors[:, 0], [lo[0] - 32, hi[0] + 32])
            q = floors[i0:i1]
            q = q[(np.abs(q[:, 1] - c[1]) <= (hi[1] - lo[1]) / 2 + 32) & (q[:, 2] <= lo[2] + 8)]
            return q[:, 2].max() if len(q) else None

        # Use-trigger volumes players must reach (Pack-a-Punch, teleporter core, perks, switches). Concave
        # props split into convex pieces filled Der Berg's Pack-a-Punch alcove and part of the teleporter
        # (7 Dec): pieces overlapping a use trigger are dropped; BO1's own clip outlines those spots.
        use_boxes = []
        for e in ents:
            if e.get("classname") == "trigger_use" and e.get("model", "").startswith("*"):
                hs = [np.array(b["hull"], np.float64) for b in clip["brushes"]
                      if b["submodel"] == int(e["model"][1:]) and len(b["hull"]) >= 4]
                if hs:
                    Hs = np.concatenate(hs) + np.array(vec(e.get("origin", "0 0 0")))
                    lo_, hi_ = Hs.min(0), Hs.max(0)
                    if (hi_ - lo_)[:2].min() >= 80:
                        # Walk-in triggers (teleporter pads) clear a player's full height: Der Berg's pad
                        # trigger is 64 tall and the cage top's convex pieces sat 60 above the floor, so the
                        # pad was a solid block (12 Dec).
                        hi_ = hi_.copy()
                        hi_[2] = max(hi_[2], lo_[2] + 96)
                    use_boxes.append((lo_, hi_))
        trig_skipped = 0

        def blocks_use(P):
            a, c = P.min(0), P.max(0)
            return any((a < hi_ - 2).all() and (c > lo_ + 2).all() for lo_, hi_ in use_boxes)

        def has_own_clip(lo, hi):
            i0, i1 = np.searchsorted(pc[:, 0], [lo[0] - 4, hi[0] + 4])
            q = pc[i0:i1]
            q = q[((q >= lo - 4) & (q <= hi + 4)).all(1)]
            if len(q) < 8:
                return False
            span, own = hi[:2] - lo[:2], q[:, :2].max(0) - q[:, :2].min(0)
            return bool((own >= 0.7 * span).all())

        for pi, pl in enumerate(json.load(open(PROPS))["placements"]):
            m = pl["model"]
            if sm_key(m, pl["origin"]) not in solid:
                continue
            if m not in cache:
                f = os.path.join(coll_dir, m + ".json")
                cache[m] = prop_coll_pieces(json.load(open(f))) if os.path.exists(f) else []
            hulls = cache[m]
            R = angles_matrix(pl["angles"]) * pl["scale"]
            o = np.array(pl["origin"])
            is_steel = bool(C.MAP == "derberg" and steel.match(m))
            steel_n += bool(is_steel and hulls)
            if hulls and not is_steel:
                allp = np.concatenate(hulls) @ R.T + o
                if has_own_clip(allp.min(0), allp.max(0)):
                    skipped += 1
                    continue
                # Low floor clutter (snow clusters, sandbags, tyres, crates) above step height snagged
                # players running through doorways (7 Dec): walk through it instead.
                fz = floor_under(allp.min(0), allp.max(0))
                if fz is not None and allp[:, 2].max() - fz <= 36:
                    ground_skipped += 1
                    continue
            for hi, H in enumerate(hulls):
                Pw = H @ R.T + o
                if blocks_use(Pw):
                    trig_skipped += 1
                    continue
                P = to_gltf(Pw.astype(np.float32))
                fan = [(0, k, k + 1) for k in range(1, len(P) - 1)]
                mm = w.mesh(P, np.tile([0, 1, 0], (len(P), 1)), fan, mi_steel if is_steel else mi)
                prop_brushes.append(w.node(f"propcol_{pi}_{hi}", {"model": "brush"}, mesh=mm))
        roots.append(w.node("PropBrushes", children=prop_brushes))
        print(f"col: props: {len(prop_brushes)} brushes from {sum(1 for v in cache.values() if v)} models, "
              f"{skipped} placements kept BO1's own clip, {ground_skipped} low floor clutter walk-through, {trig_skipped} pieces cleared from use triggers, {steel_n} steel railings stop bullets")
    roots.append(w.node("Terrain", children=terrain_nodes))
    print(f"col: {len(brush_nodes)} brushes, {len(keep)}/{len(tris)} terrain tris, {len(w.materials)} materials")

    # Entities
    start = next(e for e in ents if e.get("classname") == "info_player_start")
    roots.append(w.node("worldspawn", {"classname": "worldspawn", "skyboxmodel": "skybox_zm_transit", "gravity": "800"},
                        translation=to_gltf(vec(start["origin"]))))
    roots.append(w.node("intermission", {"classname": "mp_global_intermission"},
                        matrix=yaw_matrix(vec(start["origin"]), vec(start.get("angles", "0 0 0"))[1])))

    # Kino starts players on the lobby teleporter pad (the pad's return points), not on initial_spawn_points.
    spawns = sorted((e for e in ents if e.get("targetname", "").startswith("theater_teleport_player")),
                    key=lambda e: e["targetname"])
    if not spawns:
        spawns = [e for e in ents if e.get("targetname") == "initial_spawn_points"]
    sp_nodes = [w.node(f"spawn_{i}", {"spawnpoint": SPAWN_GROUP},
                       matrix=yaw_matrix(vec(e["origin"]), vec(e.get("angles", "0 0 0"))[1]))
                for i, e in enumerate(spawns)]
    roots.append(w.node("Spawnpoints", children=sp_nodes))

    # Scenery script models (curtain, chandeliers, trap lights...), kept as entities for GSC.
    props = json.load(open(PROPS)) if os.path.exists(PROPS) else {}
    sm_nodes = []
    for i, p in enumerate(props.get("script_models", [])):
        extras = {"classname": "script_model", "model": p["xmodel"]}
        for key in ("targetname", "script_noteworthy"):
            if p.get(key):
                extras[key] = p[key]
        if p["model"] == "zombie_coast_bearpile":
            extras["targetname"] = "kino_box_pile"  # hidden at the box's current spot by GSC
        sm_nodes.append(w.node(f"script_model_{i}", extras, matrix=prop_matrix(p["origin"], p["angles"], p["scale"])))
    roots.append(w.node("ScriptModels", children=sm_nodes))

    pn = [e for e in ents if e.get("classname") == "node_pathnode"]
    thin = float(os.environ.get("PORT_NODE_THIN", 0))
    if thin:
        # Drop path nodes closer than `thin` units (3D) to one already kept: dense BO1 node grids
        # can exceed what BO2 builds at load.
        kept = []
        for e in pn:
            o = np.array(vec(e["origin"]))
            if all(np.linalg.norm(o - k) >= thin for k in kept[-400:]) and all(np.linalg.norm(o - k) >= thin for k in kept):
                kept.append(o)
                e["_keep"] = True
        before = len(pn)
        pn = [e for e in pn if e.pop("_keep", False)]
        print(f"pathnodes thinned {before} -> {len(pn)} (min spacing {thin})")
    # Per-node height fixes (keyed by BO1 origin): e.g. Kino's VIP room nodes float 47-60 above the floor.
    zfix = json.load(open(C.ex("node_z_overrides.json")))["z"] if os.path.exists(C.ex("node_z_overrides.json")) else {}

    def node_origin(e):
        o = vec(e["origin"])
        if e["origin"] in zfix:
            o[2] = zfix[e["origin"]]
        return o
    if pathdata.available():
        # Compiled path network: node entities are written after gameplay, in the compiled order
        # (see below). Creating writer nodes here would export them even if dropped from the tree.
        pn_nodes = []
    else:
        pn_nodes = [w.node(f"pathnode_{i}", {"classname": "node_pathnode"}, translation=to_gltf(node_origin(e)))
                    for i, e in enumerate(pn)]
    if zfix:
        print(f"pathnodes: {sum(e['origin'] in zfix for e in pn)} heights corrected")
    if C.MAP == "sth":
        _, parts = doors.collect(ents)
        door_boxes = []
        for sub, e in parts.items():
            hs = [np.array(b["hull"]) for b in clip["brushes"] if b["submodel"] == sub and b["hull"]]
            if hs:
                H = np.vstack(hs) @ angles_matrix(vec(e.get("angles", "0 0 0"))).T + vec(e.get("origin", "0 0 0"))
                door_boxes.append((H.min(0), H.max(0)))
        extra = gameplay.densify_pathnodes(np.array([vec(e["origin"]) for e in pn]), clip, avoid=door_boxes)
        pn_nodes += [w.node(f"pathnode_x{i}", {"classname": "node_pathnode"}, translation=to_gltf(p))
                     for i, p in enumerate(extra)]
        print(f"pathnodes: +{len(extra)} fill-in nodes")
        # Window closets: BO1 only put path nodes in the spawn closets of floors 1-2 (above that, the only
        # node out there is the window's climb node). BO1 zombies walked to the window regardless; BO2
        # zombies with no node near their spawn can't path and stand in the closet. Add one per spawner,
        # 72 units towards its window's node, as BO1 placed them on floors 1-2.
        bo1_nodes = [e for e in ents if e.get("classname", "").startswith("node_") and "origin" in e]
        have = np.array([vec(e["origin"]) for e in pn] + [list(p) for p in extra], float)
        closet = []
        for e in ents:
            if e.get("classname") not in gameplay.ZOMBIE_SPAWNER_CLASSES or "origin" not in e:
                continue
            s = np.array(vec(e["origin"]), float)
            if np.linalg.norm(have - s, axis=1).min() <= 150:
                continue
            near = min(bo1_nodes, key=lambda n: np.linalg.norm(np.array(vec(n["origin"]), float) - s))
            if near.get("classname") != "node_negotiation_begin":
                continue  # not a window-closet spawner (e.g. STH's riser spawners parked outside the map)
            d = (np.array(vec(near["origin"]), float) - s)[:2]
            if not 1 < np.linalg.norm(d) <= 250:
                continue
            p = s.copy()
            p[:2] += d / np.linalg.norm(d) * 72
            p[2] += 5
            closet.append(p)
        pn_nodes += [w.node(f"pathnode_c{i}", {"classname": "node_pathnode"}, translation=to_gltf(p))
                     for i, p in enumerate(closet)]
        print(f"pathnodes: +{len(closet)} window-closet nodes")
    if not pathdata.available():
        roots.append(w.node("Pathnodes", children=pn_nodes))

    # Buyable doors: collision parts (linked to gfx by number) and their buy triggers.
    triggers, door_parts = doors.collect(ents)
    gfx_linked = set(getattr(doors, "GFX_LINKED", set()))
    door_mat = {}
    dnodes = []
    door_bounds = {}
    if os.path.exists(BRUSHMODELS):
        door_bounds = {m["index"]: (m["mins"], m["maxs"]) for m in json.load(open(BRUSHMODELS))["models"]}

    def local_brush_nodes(sub, prefix, solid=False):
        kids = []
        for b in clip["brushes"]:
            if b["submodel"] == sub and len(b["hull"]) >= 4:
                contents = b["contents"]
                if solid and not contents & 0x10001:
                    # Derberg's door brushes are only clipshot+clipmissile (0x2080): players walked
                    # through closed doors. Door parts must block players and zombies (6 Dec), as player +
                    # monster clip so they don't block the use trace to the buy trigger (12 Dec).
                    contents |= 0x10000 | 0x20000
                key = (contents, b["surfaceFlags"])
                if key not in door_mat:
                    door_mat[key] = col_material(w, *key)
                H = to_gltf((np.array(b["hull"]) + doors.SHIFT.get(sub, 0)).astype(np.float32))
                m = w.mesh(H, np.tile([0, 1, 0], (len(H), 1)), [(0, i, i + 1) for i in range(1, len(H) - 1)], door_mat[key])
                kids.append(w.node(f"{prefix}_{b['index']}", {"model": "brush"}, mesh=m))
        bnd = door_bounds.get(sub)
        if solid and bnd is not None:
            # A door panel blocks with its whole slab: Der Berg's first-room doors are 140x240 panels whose
            # BO1 collision is a few bullet-only bits (one has a band plus clip tris), so players walked
            # through them in BO2 (6 Dec). Thin parts only (panels, bars), never big scenery chunks.
            lo, hi = np.array(bnd[0], np.float64), np.array(bnd[1], np.float64)
            if (hi - lo).min() <= 32 and (hi - lo).max() >= 48:
                # Player + monster clip only: a solid (0x1) slab cut through the middle of every buy trigger
                # and blocked the use trace, so no door showed a prompt (12 Dec).
                key = ("doorslab", 0)
                if key not in door_mat:
                    door_mat[key] = col_material(w, 0x10000 | 0x20000 | 0x8000000, 0)
                C8 = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
                H = to_gltf((C8 + doors.SHIFT.get(sub, 0)).astype(np.float32))
                m = w.mesh(H, np.tile([0, 1, 0], (len(H), 1)), [(0, i, i + 1) for i in range(1, len(H) - 1)], door_mat[key])
                kids.append(w.node(f"{prefix}_slab", {"model": "brush"}, mesh=m))
        return kids

    for sub, e in sorted(door_parts.items()):
        extras = {"classname": "script_brushmodel", "model": "*"}
        extras.update({k: e[k] for k in doors.PART_KEYS if k in e})
        kids = local_brush_nodes(sub, f"doorcol_{sub}", solid=True)
        if sub in gfx_linked:
            extras["GfxAndColLinkNumber"] = doors.link_number(sub)
        elif not kids:
            continue
        dnodes.append(w.node(f"door_col_{sub}", extras, matrix=doors.placement(e, prop_matrix), children=kids or None))
    seen = set()
    for t in triggers:
        sub = int(t["model"][1:])
        if sub in seen:
            continue
        seen.add(sub)
        kids = local_brush_nodes(sub, f"doortrig_{sub}")
        if kids:
            extras = {"classname": "trigger_use", "model": "*"}
            extras.update({k: t[k] for k in doors.TRIGGER_KEYS if k in t})
            dnodes.append(w.node(f"door_trig_{sub}", extras, matrix=doors.placement(t, prop_matrix), children=kids))
    roots.append(w.node("Doors", children=dnodes))
    print(f"doors: {len(door_parts)} parts ({len(gfx_linked)} visible), {len(seen)} buy triggers")

    # Gameplay entities: zones, spawn spots, windows, traversals, respawn points (tools/gameplay.py).
    zone_mat = w.material("zone", "zone_volume", {"contentflags": "detail", "surfaceflags": "nodraw, nonsolid"})
    by_model = {e["model"]: e for e in ents if e.get("model", "").startswith("*")}
    gp_nodes = []

    def add_entity(keys, origin, angles):
        if os.environ.get("PORT_NO_NEGOTIATION") and keys.get("classname", "").startswith("node_negotiation"):
            return  # diagnostics only
        if pathdata.available() and keys.get("classname", "").startswith("node_"):
            return  # compiled path network (tools/pathdata.py)
        gp_nodes.append(w.node(f"gp_{len(gp_nodes)}", dict(keys), matrix=prop_matrix(origin, angles, 1.0)))

    def add_volume(keys, sub):
        e = by_model.get(f"*{sub}", {})
        R = angles_matrix(vec(e.get("angles", "0 0 0")))
        o = np.array(vec(e.get("origin", "0 0 0")))
        kids = []
        for b in clip["brushes"]:
            if b["submodel"] == sub and len(b["hull"]) >= 4:
                H = to_gltf((np.array(b["hull"]) @ R.T + o).astype(np.float32))
                m = w.mesh(H, np.tile([0, 1, 0], (len(H), 1)), [(0, i, i + 1) for i in range(1, len(H) - 1)], zone_mat)
                kids.append(w.node(f"vol_{sub}_{b['index']}", {"model": "brush"}, mesh=m))
        if kids:
            gp_nodes.append(w.node(f"gp_{len(gp_nodes)}", dict(keys, model="*"), children=kids))

    def add_solid(keys, sub):
        """Brush entity with the BO1 brushes' own collision flags (window clips: they block zombies
        and players while the boards are up; BO2's _zm_blockers disconnects/connects their paths)."""
        kids = []
        for b in clip["brushes"]:
            if b["submodel"] == sub and len(b["hull"]) >= 4:
                e = by_model.get(f"*{sub}", {})
                R = angles_matrix(vec(e.get("angles", "0 0 0")))
                o = np.array(vec(e.get("origin", "0 0 0")))
                H = to_gltf((np.array(b["hull"]) @ R.T + o).astype(np.float32))
                mi = col_material(w, b["contents"], b["surfaceFlags"])
                m = w.mesh(H, np.tile([0, 1, 0], (len(H), 1)), [(0, i, i + 1) for i in range(1, len(H) - 1)], mi)
                kids.append(w.node(f"solid_{sub}_{b['index']}", {"model": "brush"}, mesh=m))
        if kids:
            gp_nodes.append(w.node(f"gp_{len(gp_nodes)}", dict(keys, model="*"), children=kids))
        return bool(kids)

    def zone_at(point):
        """Zone whose BO1 info_volume contains point (brush AABBs), else None."""
        for e in ents:
            if e.get("classname") != "info_volume" or not e.get("model", "").startswith("*"):
                continue
            sub = int(e["model"][1:])
            R = angles_matrix(vec(e.get("angles", "0 0 0")))
            o = np.array(vec(e.get("origin", "0 0 0")))
            for b in clip["brushes"]:
                if b["submodel"] == sub and len(b["hull"]) >= 4:
                    H = np.array(b["hull"]) @ R.T + o
                    if np.all(point >= H.min(0) - 1) and np.all(point <= H.max(0) + 1):
                        return e.get("targetname")
        return None

    stats = gameplay.build(ents, add_entity, add_volume, add_solid, zone_at)
    # One cube map for the map's reflection probe (the fork used a 2D image: green reflections).
    reflection_probe.write(os.path.join(C.BUILD, f"zone_raw/{C.T6}/images/_reflection_probe0.dds"), dump=C.DUMP)
    if pathdata.available():
        pd = pathdata.build(ents, gameplay.PATH_WINDOWS, gameplay.bo2_animscript, os.path.join(OUT, "pathdata.json"))
        dog_asd.write({n["animscript"] for n in pd["nodes"] if n.get("animscript")},
                      os.path.join(C.BUILD, f"zone_raw/{C.T6}/animstatedefs"))
        # Stock maps list every compiled node again as a node entity, in the same order; the game pairs
        # them by index and keeps only as many compiled nodes as there are node entities (6 Dec: 1520
        # entities cut Der Berg's 1664 nodes and lost 5 window climbs).
        node_cls = {1: "node_pathnode", 17: "node_negotiation_begin", 18: "node_negotiation_end"}
        for i, n in enumerate(pd["nodes"]):
            keys = {"classname": node_cls.get(n["type"], "node_pathnode")}
            for k in ("targetname", "target", "animscript", "script_noteworthy", "script_linkName"):
                if n.get(k):
                    keys[k] = n[k]
            pn_nodes.append(w.node(f"pathnode_{i}", keys, matrix=prop_matrix(np.array(n["origin"]), np.array([0, n["angle"], 0]), 1.0)))
        print(f"pathnodes: {len(pn_nodes)} node entities in compiled order")
        roots.append(w.node("Pathnodes", children=pn_nodes))

    def add_trigger(keys, bo1_trigger):
        sub = int(bo1_trigger["model"][1:])
        kids = local_brush_nodes(sub, f"trig_{sub}")
        bs = [b for b in clip["brushes"] if b["submodel"] == sub and len(b["hull"]) >= 4]
        if keys.get("classname") == "trigger_use" and bs:
            # Tiny BO1 use triggers sit inside their (now solid) switch boxes: Der Berg's zapper handle
            # trigger is 15x21x17 inside zombie_zapper_wall_control, so no prompt ever showed (6 Dec).
            # Grow them to a 48-unit box around their centre.
            Hs = np.concatenate([np.array(b["hull"], np.float64) for b in bs])
            lo, hi = Hs.min(0), Hs.max(0)
            if (hi - lo).min() < 32:
                c, half = (lo + hi) / 2, np.maximum((hi - lo) / 2, 24.0)
                lo, hi = c - half, c + half
                key = (bs[0]["contents"], bs[0]["surfaceFlags"])
                if key not in door_mat:
                    door_mat[key] = col_material(w, *key)
                C8 = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
                H = to_gltf((C8 + doors.SHIFT.get(sub, 0)).astype(np.float32))
                m = w.mesh(H, np.tile([0, 1, 0], (len(H), 1)), [(0, i, i + 1) for i in range(1, len(H) - 1)], door_mat[key])
                kids = [w.node(f"trig_{sub}_grown", {"model": "brush"}, mesh=m)]
        if kids:
            gp_nodes.append(w.node(f"gp_{len(gp_nodes)}", dict(keys, model="*"),
                                   matrix=doors.placement(bo1_trigger, prop_matrix), children=kids))

    stats.update(gameplay.build_economy(ents, add_entity, add_trigger))
    roots.append(w.node("Gameplay", children=gp_nodes))
    print("gameplay:", ", ".join(f"{v} {k}" for k, v in stats.items()))
    print(f"ents: {len(sp_nodes)} player spawns, {len(pn_nodes)} path nodes")

    w.save(os.path.join(OUT, "map_col.glb"), roots)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    ents = load_ents()
    shifted = doors.rebase(ents) if C.MAP == "sth" else {}  # Kino's doors are left as they are
    if shifted:
        print(f"doors: {len(shifted)} part origins moved to their buy triggers' height")
    build_gfx(ents)  # first: the collision build links door parts to their gfx entities
    build_col(ents)
