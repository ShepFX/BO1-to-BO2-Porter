"""Real BO1 weapons for Derberg (zm_derberg): BO1 weapon file -> BO2 weapon file.

Same method as tools/build_sth_weapons.py (whose convert() this reuses): each BO1 gun is laid over a
similar BO2 weapon from Origins (scratch-weapons/tomb/weapons). The BO1 files come from Derberg's own
zone plus BO1's common_zombie.ff (both dumped into derberg-dump/out). Generates:
  * zone_raw/zm_derberg/weapons/<name>, the BO1 xanims, english strings
  * the weapon registration + box/PaP inclusion in maps/mp/zm_derberg.gsc and the client list in
    clientscripts/mp/zm_derberg.csc (between the BO1_PORTS markers, identical on both sides)
  * derberg-build/bo1_weapon_models.json for tools/build_props.py (view/world models)
Sounds: aliases the BO1 bank can't supply keep the template's (BO2) sounds for now.
"""
import json, os, shutil
import mapcfg as C
import build_sth_weapons as W

assert C.MAP == "derberg", "PORT_MAP=derberg"
RAW = os.path.join(C.BUILD, f"zone_raw/{C.T6}")
GSC = os.path.join(RAW, "maps/mp/zm_derberg.gsc")
CSC = os.path.join(RAW, "clientscripts/mp/zm_derberg.csc")
ZONE = os.path.join(C.BUILD, f"zone_source/{C.T6}.zone")
STR_FILE = "derberg_weapons"

# BO1 weapon -> (BO2 template, template token to scrub, name, Pack-a-Punch name, cost, vox type).
# Costs are BO1's wall prices (box-only guns keep BO1's usual numbers).
GUNS = {
    # Derberg's wall buys (STG-44, Enfield, KS-23 and Uzi aren't in Derberg's BO1 files; see EXTRA_SOURCES)
    "ak47_zm": ("galil_zm", "galil", "AK-47", "AK-47u", 1200, "rifle"),
    "dragunov_zm": ("dsr50_zm", "dsr50", "Dragunov", "D115 Disassembler", 2500, "sniper"),
    "commando_zm": ("galil_zm", "galil", "Commando", "Predator", 1500, "rifle"),
    "mp40_zm": ("mp40_zm", "mp40", "MP40", "The Afterburner", 1000, "smg"),
    "galil_zm": ("galil_zm", "galil", "Galil", "Lamentation", 1500, "rifle"),
    "ak74u_zm": ("ak74u_zm", "ak74u", "AK-74u", "AK74fu2", 1200, "smg"),
    "m14_zm": ("m14_zm", "m14", "M14", "Mnesia", 500, "rifle"),
    "rottweil72_zm": ("870mcs_zm", "870mcs", "Olympia", "Hades", 500, "shotgun"),
    "famas_zm": ("galil_zm", "galil", "FAMAS", "G16-GL35", 1200, "rifle"),
    # Mystery box
    "python_zm": ("python_zm", "python", "Python", "Cobra", 2200, "pistol"),
    "cz75_zm": ("fiveseven_zm", "fiveseven", "CZ75", "Calamity", 50, "pistol"),
    "m16_zm": ("galil_zm", "galil", "M16", "Skullcrusher", 1200, "burstrifle"),
    "g11_lps_zm": ("galil_zm", "galil", "G11", "G115 Generator", 900, "rifle"),
    "mp5k_zm": ("mp40_zm", "mp40", "MP5K", "MP115 Kollider", 1000, "smg"),
    "mpl_zm": ("mp40_zm", "mp40", "MPL", "MPL-LF", 1000, "smg"),
    "spectre_zm": ("mp40_zm", "mp40", "Spectre", "Phantom", 1000, "smg"),
    "ithaca_zm": ("870mcs_zm", "870mcs", "Stakeout", "Raid", 1500, "shotgun"),
    "spas_zm": ("870mcs_zm", "870mcs", "SPAS-12", "SPAZ-24", 2000, "shotgun"),
    "aug_acog_zm": ("galil_zm", "galil", "AUG", "AUG-50M3", 1200, "rifle"),
    "fnfal_zm": ("fnfal_zm", "fnfal", "FN FAL", "EPC WN", 1200, "rifle"),
    "l96a1_zm": ("dsr50_zm", "dsr50", "L96A1", "L115 Isolator", 1500, "sniper"),
    "rpk_zm": ("mg08_zm", "mg08", "RPK", "R115 Resonator", 1500, "mg"),
    "hk21_zm": ("mg08_zm", "mg08", "HK21", "H115 Oscillator", 1500, "mg"),
    "china_lake_zm": ("m32_zm", "m32", "China Lake", "China Beach", 2000, "launcher"),
    "m72_law_zm": ("m32_zm", "m32", "M72 LAW", "M72 Anarchy", 2000, "launcher"),
    "hs10_zm": ("870mcs_zm", "870mcs", "HS10", "Typhoid & Mary", 1500, "shotgun"),
    # Scavenger: BO1 fires a bolt that sticks and blows up (a second weapon, sniper_explosive_bolt_zm);
    # here the projectile itself sticks and detonates after the bolt's fuse (see OVERRIDES).
    "sniper_explosive_zm": ("dsr50_zm", "dsr50", "Scavenger", "Hyena Infra-Dead", 1500, "sniper"),
    # Death Machine, for the minigun power-up (BO2's _zm_powerups gives "minigun_zm").
    "minigun_zm": ("mg08_zm", "mg08", "Death Machine", "Death Machine", 0, "mg"),
}
# BO1 Der Berg's own Mystery Box (its include_weapons list, guns that exist in its files); the other
# ported guns stay out of the box. STG-44 (mp44_zm) and the Ray Gun/Monkey are handled in the scripts.
BOX = {"python_zm", "m14_zm", "m16_zm", "famas_zm", "ak74u_zm", "mp40_zm", "uzi_zm", "rottweil72_zm", "hs10_zm",
       "spas_zm", "aug_acog_zm", "galil_zm", "commando_zm", "fnfal_zm", "ak47_zm", "enfield_zm", "dragunov_zm",
       "l96a1_zm", "hk21_zm", "sniper_explosive_zm"}
# Fields set after conversion. BO1 dual-wield upgrades (HS10) become single guns.
_SCAV = {"weaponType": "projectile", "impactType": "grenade_explode", "fuseTime": "3", "aifuseTime": "3",
         "timedDetonation": "1", "stickiness": "Stick to all", "projExplosionType": "grenade",
         "explosionInnerDamage": "10000", "explosionOuterDamage": "10000", "projectileLifetime": "30",
         "projImpactExplode": "0", "explosionTag": ""}
OVERRIDES = {
    "hs10_upgraded_zm": {"dualWield": "0", "DualWieldWeapon": ""},
    "sniper_explosive_zm": dict(_SCAV, explosionRadius="360"),
    "sniper_explosive_upgraded_zm": dict(_SCAV, explosionRadius="480"),
}
# Derberg wall guns that only exist in BO1 multiplayer (common_mp.ff, dumped to derberg-dump/mp):
# zombies gun = the MP file with damage/ammo from a similar BO1 zombies gun (and its Pack-a-Punch values).
MP_SOURCES = {"enfield_zm": ("enfield_mp", "famas_zm"), "uzi_zm": ("uzi_mp", "mp5k_zm")}
ZM_STAT_KEYS = ("damage", "minDamage", "midDamage", "maxDamageRange", "minDamageRange", "meleeDamage", "maxAmmo",
                "startAmmo", "clipSize", "dropAmmoMin", "dropAmmoMax", "playerDamage", "explosionInnerDamage",
                "explosionOuterDamage", "damageHeadMultiplier", "locationDamageMultiplier")
GUNS.update({
    "enfield_zm": ("galil_zm", "galil", "Enfield", "Enfield Destroyer", 1200, "rifle"),
    "uzi_zm": ("mp40_zm", "mp40", "Uzi", "Uncle Gal", 1500, "smg"),
})
WALL_EXTRA = ["enfield_zm", "uzi_zm"]


def build_mp_sources():
    """Write BO1-style zombies weapon files for the MP-only guns, and copy their anims/models."""
    import re
    mp = os.path.join(C.DUMP, "mp")
    out_w = os.path.join(C.DUMP, "out/weapons")
    for zm_name, (mp_name, ref) in MP_SOURCES.items():
        src = os.path.join(mp, "weapons", mp_name)
        if not os.path.exists(src):
            print(f"  skip {zm_name}: {mp_name} not dumped")
            continue
        header, fields = W.load(src)
        for name, refname in ((zm_name, ref), (upgrade_of(zm_name), upgrade_of(ref))):
            rp = os.path.join(out_w, refname)
            refd = dict(W.load(rp)[1]) if os.path.exists(rp) else {}
            rows = [(k, refd[k] if k in ZM_STAT_KEYS and k in refd else v) for k, v in fields]
            with open(os.path.join(out_w, name), "w", encoding="latin1", newline="") as f:
                f.write(header + "".join(f"\\{k}\\{v}" for k, v in rows))
        # animations and models the MP gun uses
        for k, v in fields:
            if not v:
                continue
            for sub, ext in (("xanim", ""), ("xmodel", ".json")):
                a = os.path.join(mp, sub, v + ext)
                if os.path.exists(a) and not os.path.exists(os.path.join(C.DUMP, "out", sub, v + ext)):
                    shutil.copyfile(a, os.path.join(C.DUMP, "out", sub, v + ext))
            me = os.path.join(mp, "model_export")
            if os.path.isdir(me) and ("model" in k.lower()):
                for fn in os.listdir(me):  # <model>_lodN.glb sit flat in model_export
                    if fn.startswith(v + "_lod") and not os.path.exists(os.path.join(C.DUMP, "out/model_export", fn)):
                        shutil.copyfile(os.path.join(me, fn), os.path.join(C.DUMP, "out/model_export", fn))
        print(f"{zm_name}: from BO1 multiplayer {mp_name} (stats from {ref})")
    # The MP guns' materials/images (models are converted by build_props.py from the merged dump).
    for sub in ("materials", "images", "techsets", "techniques"):
        sd = os.path.join(mp, sub)
        if os.path.isdir(sd):
            shutil.copytree(sd, os.path.join(C.DUMP, "out", sub), dirs_exist_ok=True,
                            ignore=lambda d, names: [n for n in names if os.path.exists(os.path.join(C.DUMP, "out", os.path.relpath(d, mp), n)) and not os.path.isdir(os.path.join(d, n))])


# BO1 upgrades that don't follow <gun>_upgraded_zm.
UPGRADE = {"m16_zm": "m16_gl_upgraded_zm", "aug_acog_zm": "aug_acog_mk_upgraded_zm"}
WALL = ["ak47_zm", "dragunov_zm", "commando_zm", "mp40_zm", "galil_zm", "ak74u_zm", "m14_zm", "rottweil72_zm", "famas_zm"]


def upgrade_of(base):
    return UPGRADE.get(base, base.replace("_zm", "_upgraded_zm"))


def pairs():
    out = []
    for base, (tmpl, token, *_rest) in GUNS.items():
        if not os.path.exists(os.path.join(W.BO1_WEAPONS, base)):
            print(f"  skip {base}: not in the BO1 dump")
            continue
        out.append((base, tmpl, token, base))
        up = upgrade_of(base)
        if os.path.exists(os.path.join(W.BO1_WEAPONS, up)):
            tup = tmpl.replace("_zm", "_upgraded_zm")
            if not os.path.exists(os.path.join(W.TEMPLATES, tup)):
                tup = tmpl
            out.append((up, tup, token, base))
    return out


def write_strings(ported):
    strings = {}
    for base, (_, _, nice, pap, _, _) in GUNS.items():
        if base not in ported:
            continue
        strings["ZOMBIE_WEAPON_" + base[:-3].upper()] = f"Hold ^3[{{+activate}}]^7 for {nice} [Cost: &&1]"
        strings["ZOMBIE_WEAPONCOSTAMMO_" + base[:-3].upper()] = f"Hold ^3[{{+activate}}]^7 for {nice} [Cost: &&1] Ammo [Cost: &&2]"
        strings[W.key_name(base)] = nice
        strings[W.key_name(upgrade_of(base))] = pap
    strings.update({"ZOMBIE_WEAPON_STG44": "Hold ^3[{+activate}]^7 for STG-44 [Cost: &&1]",
                    "ZMWEAPON_MP44": "STG-44", "ZMWEAPON_MP44_UPGRADED": "Spatz-447 +"})
    path = os.path.join(RAW, "english", "localizedstrings", STR_FILE + ".str")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="latin1", newline="\r\n") as f:
        f.write('VERSION             "1"\nCONFIG              ""\nFILENOTES           ""\n\n')
        for k, v in strings.items():
            f.write(f'REFERENCE           {k}\nLANG_ENGLISH        "{v}"\n\n')
        f.write("ENDMARKER\n")


def set_block(path, mark, lines):
    src = open(path, encoding="latin1").read()
    b, e = mark
    i, j = src.index(b), src.index(e)
    indent = "    "
    body = "".join(f"{indent}{l}\n" for l in lines)
    src = src[:i] + b + "\n" + body + indent + src[j:]
    open(path, "w", encoding="latin1").write(src)


def write_scripts(ported):
    adds, incs = [], []
    for base, (_, _, _, _, cost, vox) in GUNS.items():
        if base not in ported:
            continue
        up = upgrade_of(base)
        has_up = up in ported
        adds.append(f'add_zombie_weapon( "{base}", {chr(34) + up + chr(34) if has_up else "undefined"}, '
                    f'&"ZOMBIE_WEAPON_{base[:-3].upper()}", {cost}, "{vox}", "", undefined );')
        incs.append(f'include_weapon( "{base}", {1 if base in BOX else 0} );')
        if has_up:
            incs.append(f'include_weapon( "{up}", 0 );')
    # Derberg's STG-44 chalk: BO1 has no STG-44, BO2 Origins' MP44 is the real gun (linked from zm_tomb.ff).
    adds.append('add_zombie_weapon( "mp44_zm", "mp44_upgraded_zm", &"ZOMBIE_WEAPON_STG44", 1200, "rifle", "", undefined );')
    incs += ['include_weapon( "mp44_zm", 1 );', 'include_weapon( "mp44_upgraded_zm", 0 );']
    m = ("// BO1_PORTS_BEGIN (generated by tools/build_derberg_weapons.py)", "// BO1_PORTS_END")
    mi = (m[0] + " includes", m[1] + " includes")
    set_block(GSC, mi, incs)       # includes block first: its markers contain the add block's as a prefix
    set_block_exact(GSC, m, adds)
    set_block_exact(CSC, m, incs)


def set_block_exact(path, mark, lines):
    """Like set_block, but matches the marker only where it isn't followed by ' includes'."""
    src = open(path, encoding="latin1").read()
    b, e = mark
    i = 0
    while True:
        i = src.index(b, i)
        if not src.startswith(" includes", i + len(b)):
            break
        i += len(b)
    j = i
    while True:
        j = src.index(e, j)
        if not src.startswith(" includes", j + len(e)):
            break
        j += len(e)
    body = "".join(f"    {l}\n" for l in lines)
    src = src[:i] + b + "\n" + body + "    " + src[j:]
    open(path, "w", encoding="latin1").write(src)


# Stock BO2 guns that keep their BO2 model/anims but take the BO1 gun's sounds: the BO2 M1911's own aliases
# resolve in the Origins bank we load, where the starting pistol is the Mauser C96 (6 Dec: M1911 fired
# with the Mauser sound). Templates: zm_transit's weapon files.
SOUND_ONLY = ["m1911_zm", "m1911_upgraded_zm", "m1911lh_upgraded_zm"]
SOUND_ONLY_TEMPLATES = os.path.join(C.ROOT, "transit-dump", "out", "weapons")


def sound_only(name, aliases):
    import bo1_weapon_sounds as ws
    src = os.path.join(SOUND_ONLY_TEMPLATES, name)
    if not os.path.exists(src) or not os.path.exists(os.path.join(W.BO1_WEAPONS, name)):
        return False
    header, tmpl = W.load(src)
    bo1 = dict(W.load(os.path.join(W.BO1_WEAPONS, name))[1])
    out, n = [], 0
    for k, v in tmpl:
        low = k.lower()
        if "sound" in low and "notetrack" not in low and bo1.get(k) and ws.PREFIX + bo1[k] in aliases:
            v, n = ws.PREFIX + bo1[k], n + 1
        out.append((k, v))
    os.makedirs(os.path.join(RAW, "weapons"), exist_ok=True)
    with open(os.path.join(RAW, "weapons", name), "w", encoding="latin1", newline="") as f:
        f.write(header + "".join(f"\\{k}\\{v}" for k, v in out))
    print(f"{name}: BO2 gun, {n} BO1 sounds")
    return True


def main():
    W.BO1_WEAPONS = os.path.join(C.DUMP, "out/weapons")
    W.BO1_XANIM = os.path.join(C.DUMP, "out/xanim")
    W.BO1_XMODELS = os.path.join(C.DUMP, "out/xmodel")
    W.RAW = RAW
    build_mp_sources()
    # BO1 sounds: the bank tools/build_derberg_sounds.py writes (run it first).
    W.BANK = os.path.join(RAW, "soundbank", "zmb_derberg_wpn.all.aliases.csv")
    aliases = W.bank_aliases() if os.path.exists(W.BANK) else set()
    print(f"BO1 sound aliases: {len(aliases)}")
    lines, all_anims, models, ported = [], set(), set(), set()
    for name, template, token, base in pairs():
        if not os.path.exists(os.path.join(W.TEMPLATES, template)):
            print(f"  skip {name}: no template {template}")
            continue
        anims = W.convert(name, template, token, base, aliases, models)
        if name in OVERRIDES:
            path = os.path.join(RAW, "weapons", name)
            header, fields = W.load(path)
            fields = [(k, OVERRIDES[name].get(k, v)) for k, v in fields]
            with open(path, "w", encoding="latin1", newline="") as f:
                f.write(header + "".join(f"\\{k}\\{v}" for k, v in fields))
        all_anims |= anims
        ported.add(name)
        lines.append(f"weapon,{name}")
        print(f"{name}: from {template}, {len(anims)} animations")
    for name in SOUND_ONLY:
        sound_only(name, aliases)
    json.dump(sorted(models), open(W.MODELS_JSON, "w"), indent=1)
    write_strings(ported)
    lines += ["weapon,mp44_zm", "weapon,mp44_upgraded_zm", "xmodel,t6_wpn_ar_stg44_world"]
    lines.append(f"localize,{STR_FILE}")
    if aliases:
        lines.append("soundbank,zmb_derberg_wpn.all")
    write_scripts(ported)
    acc = os.path.join(C.DUMP, "out/accuracy")
    if os.path.isdir(acc):
        shutil.copytree(acc, os.path.join(RAW, "accuracy"), dirs_exist_ok=True)
    os.makedirs(os.path.join(RAW, "xanim"), exist_ok=True)
    for a in sorted(all_anims):
        shutil.copyfile(os.path.join(W.BO1_XANIM, a), os.path.join(RAW, "xanim", a))
        lines.append(f"xanim,{a}")
    src = open(ZONE, encoding="latin1").read()
    if W.BEGIN in src:
        src = src[:src.index(W.BEGIN)] + src[src.index(W.END) + len(W.END) + 1:]
    src = src.rstrip("\n") + "\n" + "\n".join([W.BEGIN] + lines + [W.END]) + "\n"
    open(ZONE, "w", encoding="latin1").write(src)
    json.dump({"wall": {b: GUNS[b][4] for b in WALL + WALL_EXTRA if b in ported}}, open(os.path.join(C.BUILD, "derberg_wall_costs.json"), "w"))
    print(f"{len(ported)} weapons, {len(all_anims)} animations, {len(models)} models")


if __name__ == "__main__":
    main()
