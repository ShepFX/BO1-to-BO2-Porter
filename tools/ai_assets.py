"""Zone lines for special-round AI copied from other maps' fastfiles.

The linker copies any asset listed in the .zone (plus its dependencies) out of a zone passed with
--load, so an enemy needs only its names listed: aitype/character scripts, animtree + animstatedef
rawfiles, every xanim its animtree names (rawfiles don't pull anims in as dependencies), models,
effects and its sound bank. Writes kino-build/zone_source/ai_assets.txt, which build_zone_ai()
splices into zm_transit.zone.
"""
import os, re, sys
import mapcfg as C

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRATCH = os.path.join(ROOT, "scratch-ai")
ZONE = os.path.join(C.BUILD, "zone_source/zm_transit.zone")
BEGIN, END = "// --- special round AI (tools/ai_assets.py) ---", "// --- end special round AI ---"

# name: (source zone listing, dumped folder, animtree, extra assets)
AI = {
    "dog": ("surv.txt", "surv", "zm_transit_dog", [
        "script,aitype/zombie_dog.gsc", "script,aitype/clientscripts/zombie_dog.csc",
        "script,character/character_sp_zombie_dog.gsc", "script,character/clientscripts/character_sp_zombie_dog.csc",
        "rawfile,animstatedefs/zm_transit_dog.asd", "rawfile,shock/dog_bite.shock",
        "xmodel,zombie_wolf",
        "fx,maps/zombie/fx_zombie_dog_lightning_spawn", "fx,maps/zombie/fx_zombie_dog_lightning_buildup",
        "fx,maps/zombie/fx_zombie_dog_eyes", "fx,maps/zombie/fx_zombie_dog_explosion",
        "fx,maps/zombie/fx_zombie_dog_fire_trail", "fx,maps/zombie/fx_zombie_dog_ash_trail",
        # dog sounds come from the small zmb_kino_ai bank (build_ai_sounds.py), not the survival bank
    ]),
    "leaper": ("highrise.txt", "highrise", "zm_highrise_leaper", [
        "script,aitype/zm_highrise_leaper.gsc", "script,aitype/clientscripts/zm_highrise_leaper.csc",
        "script,character/c_zom_leaper.gsc", "script,character/clientscripts/c_zom_leaper.csc",
        "rawfile,animstatedefs/zm_highrise_leaper.asd",
        "xmodel,c_zom_leaper_body", "xmodel,c_zom_leaper_head", "xmodel,c_zom_leaper_body_g_upclean",
        "xmodel,c_zom_leaper_body_g_behead", "xmodel,c_zom_leaper_body_g_lowclean",
        "fx,maps/zombie/fx_zmb_leaper_death", "fx,maps/zombie/fx_zmb_leaper_spawn", "fx,maps/zombie/fx_zmb_leaper_trail",
        "fx,maps/zombie/fx_zmb_leaper_walk", "fx,maps/zombie/fx_zmb_leaper_wall_impact",
        "footstepfxtable,zm_leaper_footstepfxtable",
    ]),
    # Brutus (Mob of the Dead), used by Stairway to Hell's special rounds in place of dogs.
    "brutus": ("prison.txt", "prison", "zm_alcatraz_brutus", [
        "script,aitype/zm_alcatraz_brutus.gsc", "script,aitype/clientscripts/zm_alcatraz_brutus.csc",
        "script,character/c_zom_cellbreaker.gsc", "script,character/clientscripts/c_zom_cellbreaker.csc",
        "rawfile,animstatedefs/zm_alcatraz_brutus.asd", "rawfile,rumble/brutus_footsteps",
        "rawfile,shock/mp_radiation_high.shock", "rawfile,shock/mp_radiation_med.shock",
        "rawfile,shock/mp_radiation_low.shock",
        "xmodel,c_zom_cellbreaker_fb", "xmodel,c_zom_cellbreaker_helmet",
        "footstepfxtable,zm_brutus_footstepfxtable", "footsteptable,fly_step_brutus",
    ] + [f"fx,maps/zombie_alcatraz/fx_alcatraz_{n}" for n in (
        "brut_brk_wood", "brut_gas", "brut_gas_trail", "brut_light", "brut_spawn", "perk_lock", "perk_s_lock",
        "w_bench_lock", "brutus_footstomp")]),
    # The patched animstatedef (zm_tomb_patch) is copied into zone_raw so it wins over zm_tomb's.
    "mechz": ("tomb.txt", "tomb", ["zm_tomb_mechz", "mechz_claw"], [
        "script,aitype/zm_tomb_mech_zombie.gsc", "script,aitype/clientscripts/zm_tomb_mech_zombie.csc",
        "script,character/c_zom_dlc_mech.gsc", "script,character/clientscripts/c_zom_dlc_mech.csc",
        "rawfile,animstatedefs/zm_tomb_mechz.asd", "rawfile,rumble/mechz_footsteps",
        "xmodel,c_zom_mech_body", "xmodel,c_zom_mech_claw", "xmodel,c_zom_mech_faceplate",
        "xmodel,c_zom_mech_powersupply_cap", "xmodel,c_zom_mech_armor_knee_left", "xmodel,c_zom_mech_armor_knee_right",
        "xmodel,c_zom_mech_armor_shoulder_left", "xmodel,c_zom_mech_armor_shoulder_right",
        "footstepfxtable,zm_mechz_footstepfxtable", "footsteptable,fly_step_mechz",
    ] + [f"fx,maps/zombie_tomb/fx_tomb_mech_{n}" for n in (
        "death", "dmg_armor", "dmg_armor_trail", "dmg_armor_face", "dmg_sparks_os3", "dmg_sparks", "dmg_steam_os",
        "dmg_steam", "exhaust_smoke_c", "exhaust_smoke", "jump_booster", "jump_booster_sm", "jump_landing",
        "wpn_claw_c_os", "wpn_claw", "wpn_flamethrower", "wpn_source", "head_light", "foot_step_steam", "foot_step")]),
}


def animtree_anims(path):
    names = []
    for line in open(path, encoding="latin1"):
        line = line.split("//")[0].strip()
        if re.fullmatch(r"[A-Za-z0-9_]+", line) and line != "body":
            names.append(line)
    return names


def lines_for(name):
    listing, dump, trees, extra = AI[name]
    trees = [trees] if isinstance(trees, str) else trees
    have = {l.split(",", 1)[1].strip().lstrip(",") for l in open(os.path.join(SCRATCH, listing), encoding="latin1") if "," in l}
    out = [f"rawfile,animtrees/{t}.atr" for t in trees] + extra
    for t in trees:
        out += [f"xanim,{a}" for a in animtree_anims(os.path.join(SCRATCH, dump, "animtrees", t + ".atr"))
                if f"xanim,{a}" not in out]
    missing = [l for l in out if l.split(",", 1)[1] not in have]
    return out, missing


def main(names):
    body = []
    for n in names:
        lines, missing = lines_for(n)
        print(f"{n}: {len(lines)} assets" + (f", NOT in source zone: {missing}" if missing else ""))
        body += [f"// {n}"] + [l for l in lines if l not in missing]
    # Dog/leaper/panzer sounds: a small bank built by tools/build_ai_sounds.py (the full DLC banks are
    # too big to load alongside TranZit's).
    body += ["// special AI sounds", "soundbank,zmb_kino_ai.all",
             "// Kino's music and room tone (tools/build_music.py)", "soundbank,zmb_kino_music.all"]
    src = open(ZONE, encoding="latin1").read()
    if BEGIN in src:
        src = src[:src.index(BEGIN)] + src[src.index(END) + len(END) + 1:]
    src = src.rstrip("\n") + "\n" + "\n".join([BEGIN] + body + [END]) + "\n"
    open(ZONE, "w", encoding="latin1").write(src)


if __name__ == "__main__":
    main(sys.argv[1:] or list(AI))
