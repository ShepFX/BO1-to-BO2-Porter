"""Create BO2 (T6) world materials + IWI images for every Kino surface material.

Each BO1 technique (e.g. wc_l_sm_r0c0n0s0x0) is mapped to a stock T6 world material from
zm_transit that uses the equivalent T6 technique; that material's JSON is used as a template
and its textures are swapped for Kino's (embedded in the fastfile as '*'-named DDS images).

Writes:
  kino-build/zone_raw/zm_transit/materials/kino/<name>.json
  kino-build/zone_raw/zm_transit/images/_k_<image>.dds   (embedded '*k_' images)
  kino-extract/material_map.json      {obj material name: t6 material name}
"""
import glob, json, os, re, shutil
import mapcfg as C
import dds_normal
from collections import defaultdict

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
MTL = C.HUSKY + ".mtl"
KINO_MATS = os.path.join(C.DUMP, "out/materials")
KINO_IMGS = os.path.join(C.DUMP, "out/images")
T6_MATS = os.path.join(ROOT, "transit-dump/out/materials/wpc")
RAW = os.path.join(C.BUILD, f"zone_raw/{C.T6}")
IDENTITY_NORMAL = "$identitynormalmap"
WHITE = "*k_white"
BLACK = "*k_black"


def write_white():
    """4x4 white/black DXT1 textures used where Kino referenced images from BO1's shared zones."""
    import struct
    hdr = struct.pack("<4sIIIIIII44sII4sIIIIIIIIII", b"DDS ", 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000, 4, 4, 8, 0, 1,
                      bytes(44), 32, 0x4, b"DXT1", 0, 0, 0, 0, 0, 0x1000, 0, 0, 0, 0)
    open(os.path.join(RAW, "images", "_k_white.dds"), "wb").write(hdr + bytes([255, 255, 255, 255, 0, 0, 0, 0]))
    open(os.path.join(RAW, "images", "_k_black.dds"), "wb").write(hdr + bytes(8))


# (sort, has_normal, has_spec) -> T6 technique set. Missing combos fall back to one that
# needs more maps; missing maps are filled with the identity normal map / Kino's color map.
T6_LIT = {
    ("r", True, True): "wpc_lit_sm_r0c0n0s0_1zzj1138",
    ("r", True, False): "wpc_lit_sm_r0c0n0_80fe30wz",
    ("r", False, True): "wpc_lit_sm_r0c0s0_qfqz7850",
    ("r", False, False): "wpc_lit_sm_r0c0_73z9fq5w",
    ("b", True, True): "wpc_lit_sm_b0c0n0s0_8q6j695j",
    ("b", True, False): "wpc_lit_sm_b0c0n0_19f3588f",
    ("b", False, True): "wpc_lit_sm_b0c0s0_33e5549e",
    ("b", False, False): "wpc_lit_sm_b0c0_6j30z67q",
    ("t", True, True): "wpc_lit_sm_t0c0n0s0_weef63f3",
    ("t", True, False): "wpc_lit_sm_t0c0n0_9ew0jz24",
    ("t", False, True): "wpc_lit_sm_t0c0n0s0_weef63f3",
    ("t", False, False): "wpc_lit_sm_t0c0_2w3887e6",
}
T6_UNLIT = {
    "wc_unlitdecalblend_multiply": "wpc_unlitdecalblend_multiply_35079164",
    "wc_unlitdecalblend_add": "wpc_unlit_add_j6335w1q",
    "wc_unlit_replace": "wpc_unlit_replace_4688792e",
    "wc_unlit": "wpc_unlit_replace_4688792e",
}


def copy_image(src, dst, is_normal):
    """Embed a BO1 image; normal maps are converted from DXT5 (X in alpha) to BO2's BC5."""
    if not (is_normal and dds_normal.convert(src, dst)):
        shutil.copyfile(src, dst)


BLOOD_DARKEN = 0.45
BOARD_DARKEN = 0.45
T6_IMAGES = os.path.join(ROOT, "scratch-t6img/out/images")
T6_MC = os.path.join(ROOT, "transit-dump/xm/materials/mc")


BOARD_MATERIALS = ("mtl_p6_wood_plank_rustic01", "mtl_p6_wood_plank_rustic01_2x8x108")


def override_barrier_boards():
    """BO2's window boards (zm_transit mc/mtl_p6_wood_plank_rustic01*, boards 2-3 use the 2x8x108
    one) aren't lit by the baked lighting; override them with darkened colour maps."""
    os.makedirs(os.path.join(RAW, "materials", "mc"), exist_ok=True)
    for name in BOARD_MATERIALS:
        j = json.load(open(os.path.join(T6_MC, name + ".json")))
        for t in j["textures"]:
            if t["semantic"] == "colorMap":
                dark = "*kd_" + name[4:]
                src = os.path.join(T6_IMAGES, t["image"] + ".dds")
                if dds_normal.darken(src, os.path.join(RAW, "images", dark.replace("*", "_") + ".dds"), BOARD_DARKEN):
                    t["image"] = dark
        json.dump(j, open(os.path.join(RAW, "materials", "mc", name + ".json"), "w"), indent=2)


# BO1 surface materials that can't be rebuilt from their own textures.
SUBSTITUTES = {
    "blockout_test_wood": "wpc/wood_floor_planks_rustic01",  # its colour map isn't shipped in any BO1 archive
    # Derberg: BO1 water draws with its water shader over a placeholder blue grid (k_case64blue) -> Origins water
    "zombie_water_dynamic": "wpc/zm_tm_water_slow",
    "water_puddle": "wpc/zm_tm_water_slow",
}
WATER_RGB = (22, 44, 48)  # BO1 cod7water is shader-only (no colour map): dark still water


def solid_dds(path, rgb):
    """4x4 single-colour DXT1."""
    import struct
    c = ((rgb[0] >> 3) << 11) | ((rgb[1] >> 2) << 5) | (rgb[2] >> 3)
    hdr = struct.pack("<4sIIIIIII44sII4sIIIIIIIIII", b"DDS ", 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000, 4, 4, 8, 0, 1,
                      bytes(44), 32, 0x4, b"DXT1", 0, 0, 0, 0, 0, 0x1000, 0, 0, 0, 0)
    open(path, "wb").write(hdr + struct.pack("<HHI", c, c, 0))


def substitute_materials(templates, mat_map, surface_map):
    top_map = {}
    for idx, key, name, bo1_tech, src, top in surface_material_sources():
        if name in SUBSTITUTES:
            mat_map[name] = surface_map[idx] = SUBSTITUTES[name]
        elif bo1_tech.endswith("cod7water"):
            out = straight_alpha(json.loads(json.dumps(templates[T6_LIT[("r", True, False)]])))
            solid_dds(os.path.join(RAW, "images", "_k_water.dds"), WATER_RGB)
            normal = src.get("normalMap")
            dds = os.path.join(KINO_IMGS, f"{normal}.dds") if normal else ""
            nimg = IDENTITY_NORMAL
            if os.path.exists(dds):
                nimg = "*k_" + re.sub(r"[^A-Za-z0-9_]", "_", normal)[:48]
                copy_image(dds, os.path.join(RAW, "images", nimg.replace("*", "_") + ".dds"), True)
            for t in out["textures"]:
                t["image"] = nimg if t["semantic"] == "normalMap" else "*k_water"
            t6_name = f"kino/{key}"
            json.dump(out, open(os.path.join(RAW, "materials", t6_name + ".json"), "w"), indent=2)
            mat_map[name] = surface_map[idx] = t6_name


def load_templates():
    by_tech = {}
    for f in sorted(glob.glob(os.path.join(T6_MATS, "*.json"))):
        j = json.load(open(f))
        by_tech.setdefault(j.get("techniqueSet"), j)
    return by_tech


def kino_material(name):
    hits = glob.glob(os.path.join(KINO_MATS, "**", f"{name}.json"), recursive=True)
    return json.load(open(hits[0])) if hits else None


def t6_technique(tech, opaque=False):
    if tech in T6_UNLIT:
        return T6_UNLIT[tech]
    t = tech or ""
    if "chainlink" in t:
        return T6_LIT[("t", True, False)]   # see-through wire fence: alpha-tested
    if "water" in t:
        return T6_LIT[("b", True, False)]   # puddles / streams: blended over the ground
    if re.fullmatch(r"(?:wc|mc)_l_r0c0", t):
        return T6_LIT[("r", False, False)]
    m = re.match(r"(?:wc|mc)_l_sm_([rbt])0(c0)?(n0)?(s0)?", tech or "")
    if not m or not m.group(2):
        return None
    sort = "r" if opaque and m.group(1) == "b" else m.group(1)
    return T6_LIT[(sort, bool(m.group(3)), bool(m.group(4)))]


def straight_alpha(material):
    """The stock T6 blend templates use premultiplied alpha (src=one); Kino's decals and glass
    are straight alpha (BO1 and BO2's own decals use src=srcalpha)."""
    for sb in material.get("stateBits", []):
        if sb.get("srcBlendRgb") == "one" and sb.get("dstBlendRgb") == "invsrcalpha":
            sb["srcBlendRgb"] = "srcalpha"
    return material


def match_culling(material, bo1):
    """Many Kino materials are two-sided in BO1 (cullFace none); T6 templates cull back faces,
    which made single-sided ceilings/floors/walls vanish from behind."""
    if bo1.get("_name") == "global_black":
        return material  # backing sheets sit flush behind panels; two-sided they cover them
    if any(sb.get("cullFace") == "none" for sb in bo1.get("stateBits", [])):
        for sb in material.get("stateBits", []):
            sb["cullFace"] = "none"
    return material


_packed_cache = {}


def is_packed_spec(image):
    """BO1 channel-packed spec composites (e.g. '~$black-r&$white-r&$black-r&...') aren't
    colour specular maps; BO2 reads them as a green specular colour. Caught by name, or by
    content: green far above red/blue in the colour endpoints."""
    if image.startswith("~$") or "-r&" in image:
        return True
    if image in _packed_cache:
        return _packed_cache[image]
    import numpy as np
    packed = False
    p = os.path.join(KINO_IMGS, image + ".dds")
    if os.path.exists(p):
        raw = open(p, "rb").read()
        four = raw[84:88]
        stride, off = (8, 0) if four == b"DXT1" else (16, 8) if four in (b"DXT5", b"DXT3") else (0, 0)
        if stride:
            d = np.frombuffer(raw[128:], np.uint8)
            d = d[:len(d) // stride * stride].reshape(-1, stride)[:8192]
            c = d[:, off].astype(np.uint16) | (d[:, off + 1].astype(np.uint16) << 8)
            r, g, b = ((c >> 11) & 31) * 8.2, ((c >> 5) & 63) * 4.05, (c & 31) * 8.2
            packed = g.mean() > 90 and g.mean() > 1.8 * max(r.mean(), b.mean())
    _packed_cache[image] = packed
    return packed


SURFACE_MATERIALS = C.ex("kino_surface_materials.json")
SKIP_BASE = ("caulk", "shadow", "sky", "extracam", "hdrportal")
SEMANTIC_NAMES = {2: "colorMap", 5: "normalMap", 8: "specularMap"}


def surface_material_sources():
    """(key, base name, BO1 technique, {semantic: image}) for every material BO1 actually draws
    world surfaces with. Layered materials ('*..(wc/base:wc/decal..)') use their base layer."""
    d = json.load(open(SURFACE_MATERIALS))
    for idx, mt in enumerate(d["materials"]):
        name, tech = mt["name"], mt["techniqueSet"]
        if "(" in name:
            base = name[name.index("(") + 1:].rstrip(")").split(":")[0].split("/")[-1]
            tech = "wc_" + tech
            key = f"L{idx}_{base}"[:60]
        else:
            base = name.split("/")[-1]
            key = base
        src, top = {}, {}
        for t in mt["textures"]:
            sem = SEMANTIC_NAMES.get(t["semantic"])
            if sem and not t["end"].isdigit() and sem not in src:  # base layer
                src[sem] = t["image"]
            elif sem and t["end"] == "1" and sem not in top:      # second layer (snow, dirt...)
                top[sem] = t["image"]
        yield idx, key, base, tech, src, (top if "(" in name else {})


def main():
    templates = load_templates()
    mat_map, images, normal_images, skipped = {}, set(), set(), defaultdict(list)
    surface_map = {}
    os.makedirs(os.path.join(RAW, "materials/kino"), exist_ok=True)
    os.makedirs(os.path.join(RAW, "images"), exist_ok=True)

    top_map = {}
    for idx, key, name, bo1_tech, src, top in surface_material_sources():
        if any(sk in name for sk in SKIP_BASE):
            skipped["tool/sky/shadow"].append(name)
            continue
        # BO1 terrain blends (e.g. eb_ter_trashpile_blend) are often the only floor surface: draw opaque.
        # Der Berg: blended with BO1's vertex alpha instead (build_kino.py), which fades their edges.
        tech = t6_technique(bo1_tech, opaque="_ter_" in name and C.MAP != "derberg")
        if name == "global_black":
            tech = T6_UNLIT["wc_unlit"]  # BO1's void filler: flat black, no reflections
        if not tech or tech not in templates:
            skipped[f"technique {bo1_tech}"].append(name)
            continue
        if "colorMap" not in src and "water" in (bo1_tech or ""):
            src = dict(src, colorMap="case64blue")
        if "colorMap" not in src:
            skipped["no color map"].append(name)
            continue
        out = straight_alpha(json.loads(json.dumps(templates[tech])))
        if name != "global_black" and "_b0" not in tech and "unlit" not in tech:
            # BO1 draws most world surfaces two-sided; single-sided sheets vanish from behind otherwise.
            for sb in out.get("stateBits", []):
                sb["cullFace"] = "none"
        else:
            bo1 = kino_material(name)
            if bo1 and name != "global_black":
                out = match_culling(out, dict(bo1, _name=name))
        for t in out["textures"]:
            sem = t["semantic"]
            if sem == "specularMap" and is_packed_spec(src.get(sem, "")):
                t["image"] = BLACK
            elif sem in src:
                t["image"] = src[sem]
            elif sem == "normalMap":
                t["image"] = IDENTITY_NORMAL
            else:
                t["image"] = src["colorMap"]
        for t in out["textures"]:
            if t["image"] != IDENTITY_NORMAL and not t["image"].startswith("*"):
                images.add(t["image"])
                if t["semantic"] == "normalMap":
                    normal_images.add(t["image"])
        t6_name = f"kino/{key}"
        json.dump(out, open(os.path.join(RAW, "materials", t6_name + ".json"), "w"), indent=2)
        mat_map[name if key == name else key] = t6_name
        surface_map[idx] = t6_name
        if C.MAP == "derberg" and "colorMap" in top:
            # BO1 layered world material: BO2 has no two-layer world technique, so the top layer is a
            # second, vertex-alpha-blended copy of the surface (build_kino.py, blend from BO1's vertex colour).
            tt = T6_LIT[("b", "normalMap" in top, "specularMap" in top and not is_packed_spec(top.get("specularMap", "")))]
            if tt in templates:
                o2 = straight_alpha(json.loads(json.dumps(templates[tt])))
                for t in o2["textures"]:
                    sem = t["semantic"]
                    if sem == "specularMap" and is_packed_spec(top.get(sem, "")):
                        t["image"] = BLACK
                    elif sem in top:
                        t["image"] = top[sem]
                    elif sem == "normalMap":
                        t["image"] = IDENTITY_NORMAL
                    else:
                        t["image"] = top["colorMap"]
                    if t["image"] != IDENTITY_NORMAL and not t["image"].startswith("*"):
                        images.add(t["image"])
                        if sem == "normalMap":
                            normal_images.add(t["image"])
                top_name = f"kino/{key[:52]}_top"
                json.dump(o2, open(os.path.join(RAW, "materials", top_name + ".json"), "w"), indent=2)
                top_map[idx] = top_name
                mat_map[f"TOP_{key}"] = top_name  # same image embedding / missing-image fixes as base materials

    # Embed the images in the fastfile: OAT only embeds pixel data for image names starting
    # with '*' (loaded from images/_name.dds); other names would stream from an .ipak.
    missing, converted, renamed = [], 0, {}
    for img in sorted(images):
        san = "*k_" + re.sub(r"[^A-Za-z0-9_]", "_", img.lstrip("~-"))[:48]
        while san in renamed.values():
            san += "_"
        dds = os.path.join(KINO_IMGS, img + ".dds")
        if not os.path.exists(dds):
            missing.append(img)
            continue
        renamed[img] = san
        dst = os.path.join(RAW, "images", san.replace("*", "_") + ".dds")
        if not os.path.exists(dst):
            copy_image(dds, dst, img in normal_images)
            converted += 1
    write_white()
    for t6_name in mat_map.values():
        p = os.path.join(RAW, "materials", t6_name + ".json")
        j = json.load(open(p))
        for t in j["textures"]:
            if t["image"] in renamed:
                t["image"] = renamed[t["image"]]
        json.dump(j, open(p, "w"), indent=2)

    # Images that live in BO1's shared zones (not in the map zone): normal -> identity,
    # specular -> black, color -> black/white when that's what it was, otherwise drop the
    # material so the map builder falls back to a placeholder (or skips a decal).
    gone = set(missing)
    for name, t6_name in list(mat_map.items()):
        p = os.path.join(RAW, "materials", t6_name + ".json")
        j = json.load(open(p))
        changed = False
        for t in j["textures"]:
            if t["image"] not in gone:
                continue
            changed = True
            if t["semantic"] == "normalMap":
                t["image"] = IDENTITY_NORMAL
            elif t["semantic"] == "colorMap":
                low = (t["image"] + name).lower()
                t["image"] = BLACK if "black" in low else WHITE if t["image"] == "$white" else None
            else:
                t["image"] = BLACK
        if any(t["image"] is None for t in j["textures"]):
            os.remove(p)
            del mat_map[name]
            continue
        if "uvAnimParms" in {c["name"] for c in j.get("constants", [])}:
            # The only T6 additive template is a scrolling glow; make it a still, unscaled decal.
            for c in j["constants"]:
                c["literal"] = {"uvAnimParms": [0, 0, 0, 0], "scaleRGB": [1, 1, 1, 1], "falloffParms": [0, 0, 0, 0]}.get(
                    c["name"], [1, 1, 1, 1])
            changed = True
        if changed:
            json.dump(j, open(p, "w"), indent=2)

    # Blood decals read far too bright/saturated in BO2: darkened colour copies.
    for t6_name in set(mat_map.values()):
        if "blood" not in t6_name:
            continue
        p = os.path.join(RAW, "materials", t6_name + ".json")
        j = json.load(open(p))
        for t in j["textures"]:
            if t["semantic"] == "colorMap" and t["image"].startswith("*k_"):
                src = os.path.join(RAW, "images", t["image"].replace("*", "_") + ".dds")
                dark = t["image"].replace("*k_", "*kd_", 1)
                dst = os.path.join(RAW, "images", dark.replace("*", "_") + ".dds")
                if dds_normal.darken(src, dst, BLOOD_DARKEN):
                    t["image"] = dark
        json.dump(j, open(p, "w"), indent=2)
    override_barrier_boards()
    substitute_materials(templates, mat_map, surface_map)

    valid = set(mat_map.values())
    surface_map = {k: v for k, v in surface_map.items() if v in valid}
    json.dump(mat_map, open(C.ex("material_map.json"), "w"), indent=1)
    json.dump(surface_map, open(C.ex("surface_material_map.json"), "w"), indent=1)
    top_map = {k: v for k, v in top_map.items() if v in valid}
    json.dump(top_map, open(C.ex("surface_material_map_top.json"), "w"), indent=1)
    print(f"layered top materials: {len(top_map)}")
    print(f"materials: {len(mat_map)} for {len(surface_map)} BO1 surface materials; images needed {len(images)}, converted {converted}, missing {len(missing)}")
    for why, lst in skipped.items():
        print(f"  skipped ({why}): {len(lst)} e.g. {lst[:4]}")
    if missing:
        print("  missing images e.g.", missing[:8])


if __name__ == "__main__":
    main()
