"""Der Berg's animated scenery (BO1 _berg_anim.gsc): tarps, flags, streamers, hanging lights, the power panel.

The props are converted with their bones by tools/build_props.py; this copies their BO1 xanims into the
zone, writes the animtree the level script uses (#using_animtree("zm_derberg_fx"), maps/mp/zm_derberg_anim.gsc)
and lists both in the zone between markers.
"""
import os, shutil
import mapcfg as C

assert C.MAP == "derberg", "PORT_MAP=derberg"
RAW = os.path.join(C.BUILD, f"zone_raw/{C.T6}")
ZONE = os.path.join(C.BUILD, f"zone_source/{C.T6}.zone")
TREE = "zm_derberg_fx"
ANIMS = ["fxanim_derberg_tente_anim", "fxanim_gp_streamer02_anim", "fxanim_mp_os_light_hang_anim",
         "fxanim_derberg_contrl_wire_anim", "fxanim_derberg_tarp_wood_stack_anim", "fxanim_derberg_tarp01_anim",
         "fxanim_gp_tarp_crate_stack_anim", "fxanim_derberg_tarp160_82_anim", "fxanim_derberg_tarp_tarping_anim",
         "power_panel_loop_anim"]
BEGIN, END = "// BO1 fxanims (tools/build_derberg_fxanims.py)", "// BO1 fxanims end"


def main():
    src = os.path.join(C.DUMP, "out/xanim")
    have = [a for a in ANIMS if os.path.exists(os.path.join(src, a))]
    for a in sorted(set(ANIMS) - set(have)):
        print("  missing BO1 xanim", a)
    os.makedirs(os.path.join(RAW, "xanim"), exist_ok=True)
    for a in have:
        shutil.copyfile(os.path.join(src, a), os.path.join(RAW, "xanim", a))
    os.makedirs(os.path.join(RAW, "animtrees"), exist_ok=True)
    with open(os.path.join(RAW, "animtrees", TREE + ".atr"), "w", newline="\n") as f:
        f.write("\n".join(have) + "\n")
    lines = [BEGIN, f"rawfile,animtrees/{TREE}.atr"] + [f"xanim,{a}" for a in have] + [END]
    z = open(ZONE, encoding="latin1").read()
    if BEGIN in z:
        z = z[:z.index(BEGIN)] + z[z.index(END) + len(END) + 1:]
    z = z.rstrip("\n") + "\n" + "\n".join(lines) + "\n"
    open(ZONE, "w", encoding="latin1").write(z)
    print(f"fxanims: {len(have)} xanims, animtree {TREE}")


if __name__ == "__main__":
    main()
