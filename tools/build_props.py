"""Convert Kino's static props (misc_model placements from Husky's .map) into T6 xmodels.

For every placed model that OAT dumped from zombie_theater.ff:
  - copy its LOD .glb files, renaming their materials to kino_<material> so they can't
    collide with zm_transit's own model materials
  - write a T6 xmodel json  (xmodel/kino_<model>.json)
  - write T6 model materials from the BO1 ones using stock zm_transit mc_ templates
Writes kino-extract/props.json with the placements (game space) for build_kino.py.
"""
import glob, json, os, re, shutil, struct
import numpy as np
import mapcfg as C
import dds_fix
import build_materials as bm
import dds_normal

ROOT = bm.ROOT
MAP = C.HUSKY + ".map"
KINO_XMODELS = os.path.join(C.DUMP, "out/xmodel")
KINO_EXPORT = os.path.join(C.DUMP, "out/model_export")
T6_MC = os.path.join(ROOT, "transit-dump/xm/materials/mc")
RAW = bm.RAW
# Models BO2 scripts look up by their exact BO1 name (_zm_traps swaps these); not in zm_transit.
WEAPON_MODELS = set()
EXACT_NAMES = {"zombie_zapper_cagelight", "zombie_zapper_cagelight_green", "zombie_zapper_cagelight_red",
               "zombie_zapper_handle"}
if C.MAP == "sth":
    # Deadshot / PhD machines: no BO2 zone has TranZit-style ones, BO2's perk scripts ask for these names.
    EXACT_NAMES = {"zombie_vending_ads", "zombie_vending_ads_on", "zombie_vending_nuke", "zombie_vending_nuke_on"}
if C.MAP == "derberg":
    # Power-on / generator swaps done by the Derberg level script (BO1 setmodel names).
    EXACT_NAMES |= {"zombie_generator_on", "lights_indlight_on", "lights_tinhatlamp_on", "zombie_pickup_minigun"}
# Derberg's bridge trap parts join BO2's _zm_traps group (handle had only a script_linkname in BO1).
TRAP_GROUP = {"derberg": {"targetname": {"zapper_light_bridge": "bridge_trap_grp"},
                          "script_linkname": {"31": "bridge_trap_grp"}}}.get(C.MAP, {})
if C.MAP in ("sth", "derberg"):
    # Ported BO1 weapons' view/world models (listed by tools/build_sth_weapons.py; skinned view models
    # are animated by BO1's own xanims).
    _wm = os.path.join(C.BUILD, "bo1_weapon_models.json")
    WEAPON_MODELS = set(json.load(open(_wm))) if os.path.exists(_wm) else set()
    EXACT_NAMES |= WEAPON_MODELS
GREY = "*k_grey"
# Props don't take the baked world lighting (BO2 lights models from the light grid), so their
# colour maps get darkened copies to sit in Kino's shadows.
PROP_DARKEN = 0.5  # static props ignore r_lightGridIntensity; darken their colour maps
# Textures swapped into specific BO1 materials. The zombie PPSh (BO1 multiplayer material) has a flat
# identity normal map, but it shares its colour-map atlas (and so its UVs) with the campaign PPSh,
# whose real normal map then fits it.
NORMAL_OVERRIDES = {"mtl_weapon_mp_ppsh41": {"normalMap": "rus_smg_ppsh41_n"}}
ENTS = C.ENTS
# Weapon materials (view/world models) keep their colour: weapons are lit like characters, not props.
WEAPON_MATERIAL = re.compile(r"weapon|wpn|ppsh|mw2|t5_|_smg|_ar_|_lmg|_sniper|_pistol|_shotgun|deagle|aug|ak47|famas|galil|stoner|hk21|m60|mac11|ks23|l96|wa2000|commando|m4a1", re.I)
# Script models handled by BO2's own systems later (box, perks, wall-buy weapons) or not needed.
GAMEPLAY_SCRIPT_MODELS = re.compile(r"^(zombie_treasure_box.*|p7_zm_der_magic_box.*|zombie_vending_.*|bo2_.*vending.*|tag_origin|t5_weapon_.*|weapon_.*|world_knife_.*|grenade_bag)$")

T6_MC_LIT = {
    ("r", True, True): "mc_lit_sm_r0c0n0s0_zqq1fze7",
    ("r", True, False): "mc_lit_sm_r0c0n0_2z223015",
    ("r", False, True): "mc_lit_sm_r0c0s0_986ezzjq",
    ("r", False, False): "mc_lit_sm_r0c0_77e21qq8",
    ("t", True, True): "mc_lit_sm_t0c0n0s0_47jq982j",
    ("t", True, False): "mc_lit_sm_t0c0n0_9qf6e4qj",
    ("t", False, True): "mc_lit_sm_t0c0n0s0_47jq982j",
    ("t", False, False): "mc_lit_sm_t0c0n0_9qf6e4qj",
    ("b", True, True): "mc_lit_sm_b0c0n0s0_91j5z9q9",
    ("b", True, False): "mc_lit_sm_b0c0n0s0_91j5z9q9",
    ("b", False, True): "mc_lit_sm_b0c0n0s0_91j5z9q9",
    ("b", False, False): "mc_lit_sm_b0c0n0s0_91j5z9q9",
}


def write_grey():
    """4x4 mid-grey DXT1 texture for fallback model materials."""
    hdr = struct.pack("<4sIIIIIII44sII4sIIIIIIIIII", b"DDS ", 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000, 4, 4, 8, 0, 1,
                      bytes(44), 32, 0x4, b"DXT1", 0, 0, 0, 0, 0, 0x1000, 0, 0, 0, 0)
    grey = (15 << 11) | (31 << 5) | 15
    open(os.path.join(RAW, "images", "_k_grey.dds"), "wb").write(hdr + struct.pack("<HH", grey, grey) + bytes(4))


def write_clear():
    """4x4 fully transparent DXT1 texture (3-colour mode, every texel index 3 = transparent black)."""
    hdr = struct.pack("<4sIIIIIII44sII4sIIIIIIIIII", b"DDS ", 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000, 4, 4, 8, 0, 1,
                      bytes(44), 32, 0x4, b"DXT1", 0, 0, 0, 0, 0, 0x1000, 0, 0, 0, 0)
    open(os.path.join(RAW, "images", "_k_clear.dds"), "wb").write(hdr + struct.pack("<HHI", 0, 0, 0xFFFFFFFF))


CLEAR = "*k_clear"


def make_clear_material(name, templates):
    """Invisible stand-in (alpha-tested, fully transparent) for weapon-model materials with BO1-only
    shaders (scope crosshairs, lenses): those meshes are BO1 attachments the weapon file hides anyway."""
    out = json.loads(json.dumps(templates[T6_MC_UNLIT["mc_unlit_alphatest"]]))
    for t in out["textures"]:
        t["image"] = CLEAR
    p = os.path.join(RAW, "materials", "kino_" + name + ".json")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump(out, open(p, "w"), indent=2)


T6_MC_UNLIT = {
    "mc_unlitdecalblend_add": "mc_unlitdecalblend_add_fzw1z66f",
    "mc_unlitdecalblend_multiply": "mc_unlitdecalblend_multiply_34w7q3jw",
    "mc_unlit_add": "mc_unlit_add_ww82zw88",
    "mc_unlit_replace": "mc_unlit_replace_3j970129",
    "mc_unlit": "mc_unlit_replace_3j970129",
    "mc_unlit_alphatest": "mc_unlit_alphatest_z9e9w665",
    "mc_effect": "mc_unlit_replace_3j970129",  # glowing "powered on" perk machine faces
}


def mc_templates():
    by_tech = {}
    for f in sorted(glob.glob(os.path.join(T6_MC, "*.json"))):
        j = json.load(open(f))
        by_tech.setdefault(j.get("techniqueSet"), j)
    return by_tech


def placements():
    txt = open(MAP).read()
    out = []
    for block in re.findall(r"\{([^{}]*)\}", txt):
        e = dict(re.findall(r'"([^"]*)" "([^"]*)"', block))
        if e.get("classname") == "misc_model":
            out.append({"model": e["model"], "origin": [float(x) for x in e["origin"].split()],
                        "angles": [float(x) for x in e.get("angles", "0 0 0").split()],
                        "scale": float(e.get("modelscale", "1"))})
    return out


def scenery_script_models():
    """Kino's scenery script_models (curtain, chandeliers, clock hands, trap lights...)."""
    txt = open(ENTS, encoding="latin-1").read()
    out = []
    for block in re.findall(r"\{([^{}]*)\}", txt):
        e = dict(re.findall(r'"([^"]*)" "([^"]*)"', block))
        if e.get("classname") == "script_model" and not GAMEPLAY_SCRIPT_MODELS.match(e.get("model", "")):
            tn = e.get("targetname", "")
            for key, remap in TRAP_GROUP.items():
                tn = remap.get(e.get(key, ""), tn)
            out.append({"model": e["model"], "targetname": tn,
                        "script_noteworthy": e.get("script_noteworthy", ""),
                        "origin": [float(x) for x in e["origin"].split()],
                        "angles": [float(x) for x in e.get("angles", "0 0 0").split()],
                        "scale": float(e.get("modelscale", "1"))})
    return out


def glb_materials(path):
    b = open(path, "rb").read()
    n = struct.unpack_from("<I", b, 12)[0]
    return json.loads(b[20:20 + n]), b, n


def copy_glb_renamed(src, dst):
    j, b, n = glb_materials(src)
    for m in j.get("materials", []):
        m["name"] = "kino_" + m["name"]
    js = json.dumps(j, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    rest = b[20 + n:]
    total = 12 + 8 + len(js) + len(rest)
    with open(dst, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total))
        f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        f.write(rest)


def fallback_bo1_material(name):
    """Stand-in for model materials that aren't in the dump (teleporter glows, Maya's lambert1):
    the other teleporter glow if there is one, else a plain grey lit material."""
    if "teleporter_glow" in name:
        hits = glob.glob(os.path.join(bm.KINO_MATS, "mc", "mtl_zombie_teleporter_glow*.json"))
        if hits:
            return json.load(open(hits[0]))
    return {"techniqueSet": "mc_l_sm_r0c0", "textures": [{"semantic": "colorMap", "image": GREY}]}


# BO1 weapons carry a clan-tag plate and player-emblem decal filled in at runtime; BO2 draws them black.
HIDDEN_WEAPON_DECALS = re.compile(r"clan_tag|player_icon")
HERO_SPEC_SCALE = 0.4


def hero_weapon_images(color, spec):
    """BO1 "hero" weapon materials (..._wpn_clrdtl_hero) keep a mostly grey detail map as colorMap and the
    real colours (wood, blued metal) in the specular-colour map; BO2 would draw the grey map as the colour
    and the coloured one as a strong shine (washed-out, pale guns). So: colour = colour x spec-colour
    (x2, i.e. the spec map tints the detail), and the shine is the spec-colour map scaled down.
    Written next to the dumped images; returns the replacement image names."""
    out_c, out_s = color + "__hero", spec + "__hero"
    pc, ps = (os.path.join(bm.KINO_IMGS, n + ".dds") for n in (color, spec))
    qc, qs = (os.path.join(bm.KINO_IMGS, n + ".dds") for n in (out_c, out_s))
    if not (os.path.exists(pc) and os.path.exists(ps)):
        return {}
    if not os.path.exists(qc):
        c, sp = dds_fix.decode(open(pc, "rb").read()), dds_fix.decode(open(ps, "rb").read())
        if c is None or sp is None:
            return {}
        if sp.shape != c.shape:
            sp = dds_fix.resize(sp, c.shape[1], c.shape[0])
        rgb = np.clip(c[..., :3] * sp[..., :3] * 2.0, 0, 1)
        h, w = rgb.shape[:2]
        open(qc, "wb").write(dds_fix.header(w, h, b"DXT1", w * h // 2) + dds_fix.encode_bc1(rgb))
    if not os.path.exists(qs) and not dds_normal.darken(ps, qs, HERO_SPEC_SCALE):
        return {"colorMap": out_c}
    return {"colorMap": out_c, "specularMap": out_s}


RED_DOT_RADIUS = 7  # pixels on the 512 reticle texture (BO1's own dot is ~3)
RED_DOT_COLOUR = (1.0, 0.08, 0.04)


def red_dot_image(img):
    """Copy of a dot reticle texture with a bigger, soft-edged red dot at the dot's centre."""
    out = img + "__reddot"
    src, dst = (os.path.join(bm.KINO_IMGS, n + ".dds") for n in (img, out))
    if not os.path.exists(dst) and os.path.exists(src):
        a = dds_fix.decode(open(src, "rb").read())
        h, w = a.shape[:2]
        ys, xs = np.where(a[..., :3].max(2) > 0.15)
        cy, cx = (ys.mean(), xs.mean()) if len(xs) else (h / 2, w / 2)
        yy, xx = np.mgrid[0:h, 0:w]
        d = np.hypot(yy - cy, xx - cx)
        k = np.clip(RED_DOT_RADIUS + 1.5 - d, 0, 1.5) / 1.5  # 1 inside, soft 1.5 px edge
        rgb = k[..., None] * np.array(RED_DOT_COLOUR)
        open(dst, "wb").write(dds_fix.header(w, h, b"DXT1", w * h // 2) + dds_fix.encode_bc1(rgb))
    return out


def make_material(name, templates, embedded, embedded_dark=None):
    """T6 model material kino_<name> from the BO1 material <name>; returns False if unusable."""
    km = bm.kino_material(name.split("/")[-1]) if "/" in name else bm.kino_material(name)
    hits = glob.glob(os.path.join(bm.KINO_MATS, name + ".json"))
    if hits:
        km = json.load(open(hits[0]))
    if not km:
        # Not in Kino's zone but zm_transit has the same material (e.g. mc/mtl_prop_bear): reuse it.
        t6 = os.path.join(T6_MC, name.split("/")[-1] + ".json")
        if os.path.exists(t6):
            p = os.path.join(RAW, "materials", "kino_" + name + ".json")
            os.makedirs(os.path.dirname(p), exist_ok=True)
            shutil.copyfile(t6, p)
            return True
    if not km and "c_" not in name.split("/")[-1][:6]:  # characters stay out (skin shaders)
        km = fallback_bo1_material(name)
    if not km:
        return False
    if HIDDEN_WEAPON_DECALS.search(name):
        make_clear_material(name, templates)
        return True
    bo1_tech = km.get("techniqueSet") or ""
    # (d0 = BO1 detail map, e.g. the PPSh wood's "..._r0c0d0n0s0_hero": BO2 has no slot, so it's dropped)
    m = re.match(r"(?:wc|mc)_l_sm_([rbt])0(c0)?(?:d0)?(n0)?(s0)?", bo1_tech)
    if bo1_tech.startswith("mc_sw4_3d"):
        # BO1 animated Pack-a-Punch camo shaders (burning embers...): no BO2 equivalent, so draw the
        # gun's base colour + normal map as a plain lit material (its first colour map is the base).
        texs = km.get("textures", [])
        base = next((t for t in texs if t.get("semantic") == "colorMap"), None)
        nrm = next((t for t in texs if t.get("semantic") == "normalMap"), None)
        km = dict(km, textures=[t for t in (base, nrm) if t])
        tech = T6_MC_LIT[("r", nrm is not None, False)]
    elif bo1_tech.startswith("mc_sm_treecanopy"):
        # BO1 swaying tree leaves: BO2 has no sway, but its alpha-tested (t0) techniques cut the leaves out.
        sems = {t.get("semantic") for t in km.get("textures", [])}
        tech = T6_MC_LIT[("t", "normalMap" in sems, "specularMap" in sems)]
    elif bo1_tech in T6_MC_UNLIT:
        tech = T6_MC_UNLIT[bo1_tech]
    elif bo1_tech.startswith("mc_effect_adszscale"):
        # BO1 ADS-scaled dot reticle (the AUG's ACOG): BO1's shader tints and enlarges a tiny grey dot;
        # bake that into the texture (a larger red dot) and draw it additive.
        tech = T6_MC_UNLIT["mc_unlit_add"]
        img = next((t["image"] for t in km.get("textures", []) if t.get("semantic") == "colorMap"), None)
        if img:
            km = dict(km, textures=[{"semantic": "colorMap", "image": red_dot_image(img)}])
    elif bo1_tech.startswith(("mc_effect", "mc_reflexsight")):
        # BO1 scope reticles / red dots (ADS-scaled or reflex shaders): glowing additive unlit, which keeps
        # the red-on-black reticle texture visible (BO2 has no reflex-sight shader for models).
        tech = T6_MC_UNLIT["mc_unlit_add"]
    elif not m or not m.group(2):
        return False
    else:
        tech = T6_MC_LIT[(m.group(1), bool(m.group(3)), bool(m.group(4)))]
    src = {}
    for t in km.get("textures", []):  # first wins: BO1 detail maps come later under the same semantic
        src.setdefault(t["semantic"], t["image"])
    src.update(NORMAL_OVERRIDES.get(name.split("/")[-1], {}))
    if "_wpn_clrdtl" in bo1_tech and src.get("colorMap") and src.get("specularMap"):
        src.update(hero_weapon_images(src["colorMap"], src["specularMap"]))
    out =bm.match_culling(bm.straight_alpha(json.loads(json.dumps(templates[tech]))), km)
    for t in out["textures"]:
        sem = t["semantic"]
        img = src.get(sem) or (src.get("colorMap") if sem not in ("normalMap", "specularMap") else None)
        if sem == "specularMap" and img and bm.is_packed_spec(img):
            img = None
        if img == GREY:
            emb = img
        elif img and sem == "colorMap" and PROP_DARKEN < 1.0 and not WEAPON_MATERIAL.search(name):
            emb = embedded_dark(img)
        else:
            emb = embedded(img, sem == "normalMap") if img else None
        if emb:
            t["image"] = emb
        elif sem == "normalMap":
            t["image"] = bm.IDENTITY_NORMAL
        elif sem == "colorMap":
            return False
        else:
            t["image"] = bm.BLACK
    p = os.path.join(RAW, "materials", "kino_" + name + ".json")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump(out, open(p, "w"), indent=2)
    return True


def main():
    templates = mc_templates()
    os.makedirs(os.path.join(RAW, "xmodel"), exist_ok=True)
    os.makedirs(os.path.join(RAW, "model_export"), exist_ok=True)
    os.makedirs(os.path.join(RAW, "images"), exist_ok=True)

    def embedded_dark(img):
        san = "*kp_" + re.sub(r"[^A-Za-z0-9_]", "_", img.lstrip("~-"))[:47]
        dds = os.path.join(bm.KINO_IMGS, img + ".dds")
        dst = os.path.join(RAW, "images", san.replace("*", "_") + ".dds")
        if not os.path.exists(dds):
            return None
        if not os.path.exists(dst) and not dds_normal.darken(dds, dst, PROP_DARKEN):
            return embedded(img)
        return san

    def embedded(img, is_normal=False):
        san = "*k_" + re.sub(r"[^A-Za-z0-9_]", "_", img.lstrip("~-"))[:48]
        dds = os.path.join(bm.KINO_IMGS, img + ".dds")
        dst = os.path.join(RAW, "images", san.replace("*", "_") + ".dds")
        if not os.path.exists(dds):
            return None
        if not os.path.exists(dst):
            bm.copy_image(dds, dst, is_normal)
        return san

    write_grey()
    write_clear()
    places = placements()
    scripted = scenery_script_models()
    models, mats_ok, mats_bad, no_dump = {}, set(), set(), set()
    for name in sorted({p["model"] for p in places} | {p["model"] for p in scripted} | EXACT_NAMES):
        src = os.path.join(KINO_XMODELS, name + ".json")
        if not os.path.exists(src):
            no_dump.add(name)
            continue
        xm = json.load(open(src))
        lods, usable = [], True
        for i, lod in enumerate(xm["lods"]):
            g = os.path.join(os.path.dirname(KINO_XMODELS), lod["file"])
            if not os.path.exists(g):
                usable = False
                break
            j, _, _ = glb_materials(g)
            for mat in (m["name"] for m in j.get("materials", [])):
                if mat not in mats_ok and mat not in mats_bad:
                    (mats_ok if make_material(mat, templates, embedded, embedded_dark) else mats_bad).add(mat)
                if mat in mats_bad and name in WEAPON_MODELS:
                    make_clear_material(mat, templates)
                    mats_bad.discard(mat)
                    mats_ok.add(mat)
            if any(m["name"] in mats_bad for m in j.get("materials", [])):
                usable = False
                break
            out_name = name if name in EXACT_NAMES else f"kino_{name}"
            dst = f"model_export/{out_name}_lod{i}.glb"
            copy_glb_renamed(g, os.path.join(RAW, dst))
            lods.append({"distance": lod["distance"], "file": dst})
        if not usable or not lods:
            continue
        # BO1 culls many props at 500-2000 units, which pops badly in BO2: switch detail levels
        # 1.5x later and never cull closer than 10000.
        for lod in lods:
            lod["distance"] = lod["distance"] * 1.5
        lods[-1]["distance"] = max(lods[-1]["distance"], 10000.0)
        # T6 xmodels need lighting-origin fields; zm_transit's props all use these defaults.
        xm.update({"_game": "t6", "lods": lods, "flags": 2097152,
                   "lightingOriginOffset": {"x": 0.0, "y": 0.0, "z": 0.5}, "lightingOriginRange": 0.5})
        for key in ("physPreset", "physConstraints"):  # BO1 physics assets don't exist in T6; static props don't need them
            xm.pop(key, None)
        out_name = name if name in EXACT_NAMES else f"kino_{name}"
        json.dump(xm, open(os.path.join(RAW, "xmodel", f"{out_name}.json"), "w"), indent=2)
        models[name] = out_name

    placed = [dict(p, xmodel=models[p["model"]]) for p in places if p["model"] in models]
    script_models = [dict(p, xmodel=models[p["model"]]) for p in scripted if p["model"] in models]
    json.dump({"models": models, "placements": placed, "script_models": script_models},
              open(C.ex("props.json"), "w"))
    print(f"script models: {len(script_models)}/{len(scripted)} scenery entities")
    print(f"props: {len(models)} models, {len(placed)}/{len(places)} placements, "
          f"{len(mats_ok)} materials ok, {len(mats_bad)} unusable, {len(no_dump)} not dumped")
    if mats_bad:
        print("  unusable materials e.g.", sorted(mats_bad)[:8])
    # Uncompressed / non-power-of-two images crash BO2's texture creation (E_INVALIDARG).
    dds_fix.fix_all(os.path.join(RAW, "images"))


if __name__ == "__main__":
    main()
