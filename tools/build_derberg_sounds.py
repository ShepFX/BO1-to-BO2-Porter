"""Der Berg's BO1 weapon sounds as a small sound bank (zmb_derberg_wpn.all) in the zm_derberg zone.

The aliases each ported gun's BO1 file names (fire, reload notetracks, Pack-a-Punch layers) come from
Der Berg's mod bank, BO1's zombies bank and BO1 multiplayer's (tools/bo1_weapon_sounds.py), decoded to
48 kHz PCM. Rows copy Origins MP40 alias settings. Run before tools/build_derberg_weapons.py, which
points the weapon files at the "b1_" aliases this bank defines.

Writes derberg-build/zone_raw/zm_derberg/soundbank/zmb_derberg_wpn.all.aliases.csv and
sound/wpn/bo1/*.wav; the zone needs "soundbank,zmb_derberg_wpn.all".
"""
import csv, os
import mapcfg as C
import build_sth_weapons as W
import build_derberg_weapons as D
import bo1_weapon_sounds
import wave
import numpy as np


def copy_pcm_mono(src, dst):
    """PCM wav -> mono 16-bit (stereo averaged). Every sound in this bank is 'loaded' (held in memory): at
    48 kHz stereo it reached 72 MB with the hellhound sounds and then nothing in it played, guns or dogs
    (6 Dec); mono halves it, and 3D sounds are positioned as mono anyway."""
    with wave.open(src) as w:
        p, frames = w.getparams(), w.readframes(w.getnframes())
    a = np.frombuffer(frames, np.int16)
    if p.nchannels > 1:
        a = a[:len(a) // p.nchannels * p.nchannels].reshape(-1, p.nchannels).astype(np.int32).mean(axis=1).astype(np.int16)
    with wave.open(dst, "wb") as o:
        o.setnchannels(1)
        o.setsampwidth(2)
        o.setframerate(p.framerate)
        o.writeframes(a.tobytes())

assert C.MAP == "derberg", "PORT_MAP=derberg"
RAW = D.RAW
BANK = "zmb_derberg_wpn.all"
TEMPLATES = os.path.join(C.ROOT, "scratch-ai/snd_zm_tomb/soundbank/zmb_tomb.all.aliases.csv")


def weapon_fields():
    W.BO1_WEAPONS = os.path.join(C.DUMP, "out/weapons")
    W.BO1_XANIM = os.path.join(C.DUMP, "out/xanim")
    out = []
    for name, *_ in D.pairs():
        f = dict(W.load(os.path.join(W.BO1_WEAPONS, name))[1])
        f["_notetracks"] = " ".join(sorted(W.anim_notetracks(f)))
        f["_sndnt"] = " ".join(sorted(W.anim_sndnt(f)))
        out.append(f)
    for name in D.SOUND_ONLY:  # stock BO2 guns given their BO1 sounds (build_derberg_weapons.sound_only)
        path = os.path.join(W.BO1_WEAPONS, name)
        if os.path.exists(path):
            f = dict(W.load(path)[1])
            f["_notetracks"] = f["_sndnt"] = ""
            out.append(f)
    return out


def dog_template(alias):
    """Origins alias row with suitable settings for a hellhound sound."""
    if alias.startswith("mus_") or alias == "zmb_dog_round_start":
        return "mus_zombie_round_start"
    if "_step_" in alias:
        return "fly_step_crawler"
    if "loop" in alias:
        return "fly_dtp_slide_loop_npc_default"
    return "zmb_ai_mechz_death_explode"


def main():
    with open(TEMPLATES, encoding="latin1", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        rows = list(reader)
    col = {h: i for i, h in enumerate(header)}
    first = {}
    for r in rows:
        first.setdefault(r[col["Name"]], r)
    wrows, _ = bo1_weapon_sounds.rows(weapon_fields())
    # Hellhounds: no stock BO2 bank we load has their sounds (Nuketown's only has the explosion), so the
    # aliases BO2's dog scripts and BO1's dog anims play come from BO1, under their own names (6 Dec).
    b = bo1_weapon_sounds.bank()
    dog = set()
    for bk in b.banks:
        dog |= {n for n in bk.keys() if ("hellhound" in n or "dog" in n) and not n.startswith("mpl_")}
    wrows += bo1_weapon_sounds.alias_rows(dog, dog_template)
    out = []
    for alias, template, wav, secondary in wrows:
        rel = f"sound/wpn/bo1/{os.path.basename(wav)}"
        dst = os.path.join(RAW, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        copy_pcm_mono(wav, dst)
        r = list(first[template])
        r[col["Name"]] = alias
        r[col["FileSource"]] = "raw\\" + rel.replace("/", "\\")
        r[col["Secondary"]] = secondary
        out.append(r)
    os.makedirs(os.path.join(RAW, "soundbank"), exist_ok=True)
    with open(os.path.join(RAW, "soundbank", BANK + ".aliases.csv"), "w", encoding="latin1", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(out)
    print(f"BO1 weapon sounds: {len(out)} rows, {len({r[0] for r in wrows})} aliases -> {BANK}")


if __name__ == "__main__":
    main()
