"""Stairway to Hell's perk jingles/stings as a small sound bank (zmb_sth_perks.all).

TranZit's banks have no audio for Deadshot, Mule Kick, PhD, Electric Cherry or Vulture Aid, so their
machines would be silent. The audio is BO1's own: Deadshot/Mule Kick/PhD from BO1's iw_37.iwd,
Cherry/Vulture from STH's sth.iwd (BO2 rips its mod shipped), decoded from BO1's MS-ADPCM with
tools/bo1snd.py. Aliases are named mus_sth_<perk>_jingle/_sting (stock banks already define
the mus_perks_* names and would win); zm_transit.gsc sth_perk_jingles() points the triggers at them.
Rows copy Origins' own Deadshot jingle/sting alias settings. Writes sth-build/zone_raw/zm_transit/
soundbank/zmb_sth_perks.all.aliases.csv and sound/mus/sth/*.wav.
"""
import csv, os, sys, wave, zipfile
import mapcfg as C

ROOT = C.ROOT
import bo1snd  # noqa: E402  (tools/bo1snd.py)

RAW = os.path.join(C.BUILD, "zone_raw/zm_transit")
TEMPLATES = os.path.join(ROOT, "scratch-ai/snd_zm_tomb/soundbank/zmb_tomb.all.aliases.csv")
BANK = "zmb_sth_perks.all"
BO1 = os.path.join(C.BO1_DIR, "main/iw_37.iwd")
STH = os.path.expandvars(r"%LOCALAPPDATA%/Plutonium/storage/t5/mods/Stairway_to_hell_bo1/sth.iwd")
PERKSACOLA = "sound/mus/zombie/perksacola/"
SOURCES = {  # perk: (iwd, jingle, sting)
    "deadshot": (BO1, PERKSACOLA + "mus_deadshot_jingle.wav", PERKSACOLA + "mus_deadshot_sting.wav"),
    "mulekick": (BO1, PERKSACOLA + "mus_mulekick_jingle.wav", PERKSACOLA + "mus_mulekick_sting.wav"),
    "phd": (BO1, PERKSACOLA + "mus_phd_jingle.wav", PERKSACOLA + "mus_phd_sting.wav"),
    "cherry": (STH, "sound/bo2/cherry/jingle.wav", "sound/bo2/cherry/sting.wav"),
    "vulture": (STH, "sound/bo2/vulture/jingle.wav", "sound/bo2/vulture/sting.wav"),
}


# Other tracks: alias -> (PCM wav under <map>-extract/snd, template alias from Origins' bank).
# mus_sth_egg: the bottle easter-egg song (user-supplied, converted from MP3 to 48 kHz PCM with
# Windows' Media Foundation transcoder); played through the client EGG music state.
EXTRA = {"mus_sth_egg": ("egg_song_src.wav", "mus_zmb_secret_song")}
# Public (GitHub) release: STH_RELEASE=1 swaps the user's song (copyrighted, not ours to share) for
# Kino's BO1 "115", which the port already ships in zmb_kino_music.all.
RELEASE = os.environ.get("STH_RELEASE") == "1"
if RELEASE:
    EXTRA = {"mus_sth_egg": (os.path.join(C.BUILD, "zone_raw/zm_transit/sound/mus/kino/mus_kino_egg.wav"),
                             "mus_zmb_secret_song")}
GSC = os.path.join(C.BUILD, "zone_raw/zm_transit_patch/maps/mp/zm_transit.gsc")


def set_egg_length(secs):
    """Point the GSC's egg-song wait (marked STH_EGG_LEN) at the song's real length."""
    import math, re
    src = open(GSC, encoding="utf-8").read()
    new = re.sub(r"wait \d+; // STH_EGG_LEN", f"wait {math.ceil(secs)}; // STH_EGG_LEN", src)
    if new != src:
        open(GSC, "w", encoding="utf-8").write(new)


# Ported BO1 weapons (tools/build_sth_weapons.py): their sounds come from the BO1 mod's own bank,
# decoded and mapped to BO2 alias rows by tools/bo1_weapon_sounds.py.


def copy_pcm(src, dst):
    """Rewrite a PCM wav cleanly (drops JUNK/LIST chunks the transcoder adds)."""
    with wave.open(src) as w:
        params, frames = w.getparams(), w.readframes(w.getnframes())
    with wave.open(dst, "wb") as o:
        o.setparams(params)
        o.writeframes(frames)
    return params.nchannels, params.nframes / params.framerate


def decode(iwd, member, dst):
    """BO1 iwd wav (custom header + MS-ADPCM) -> PCM wav; BO1 headers carry odd rates (47995 Hz...)."""
    tmp = dst + ".bo1"
    open(tmp, "wb").write(zipfile.ZipFile(iwd).read(member))
    bo1snd.convert(tmp, dst)
    os.remove(tmp)
    with wave.open(dst) as w:
        params, frames = w.getparams(), w.readframes(w.getnframes())
    if abs(params.framerate - 48000) < 100:
        rate = 48000  # BO1 headers carry odd rates (47995 Hz...): just relabel
    else:
        # e.g. 44.1 kHz foley: BO2 wants 48 kHz, so resample (linear) instead of relabelling (pitch shift)
        import numpy as np
        a = np.frombuffer(frames, "<i2").reshape(-1, params.nchannels).astype(np.float32)
        n = int(round(len(a) * 48000 / params.framerate))
        x = np.linspace(0, len(a) - 1, n)
        a = np.stack([np.interp(x, np.arange(len(a)), a[:, c]) for c in range(params.nchannels)], 1)
        frames = np.clip(np.rint(a), -32768, 32767).astype("<i2").tobytes()
        rate = 48000
    with wave.open(dst, "wb") as o:
        o.setparams(params._replace(framerate=rate, nframes=0))
        o.writeframes(frames)
    return params.nchannels, params.nframes / params.framerate


def main():
    with open(TEMPLATES, encoding="latin1", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        rows = list(reader)
    col = {h: i for i, h in enumerate(header)}
    first = {}
    for r in rows:
        first.setdefault(r[col["Name"]], r)
    out = []
    for perk, (iwd, jingle, sting) in SOURCES.items():
        for kind, member in (("jingle", jingle), ("sting", sting)):
            alias = f"mus_sth_{perk}_{kind}"
            rel = f"sound/mus/sth/{alias}.wav"
            dst = os.path.join(RAW, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            ch, secs = decode(iwd, member, dst)
            r = list(first[f"mus_perks_deadshot_{kind}"])
            r[col["Name"]] = alias
            r[col["FileSource"]] = "raw\\" + rel.replace("/", "\\")
            r[col["Secondary"]] = ""
            r[col["Storage"]] = "streamed"
            out.append(r)
            print(f"{alias}: {ch}ch {secs:.1f}s")
    import bo1_weapon_sounds, build_sth_weapons
    wrows, _ = bo1_weapon_sounds.rows(build_sth_weapons.bo1_fields())
    for alias, template, wav, secondary in wrows:
        rel = f"sound/wpn/bo1/{os.path.basename(wav)}"
        dst = os.path.join(RAW, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        copy_pcm(wav, dst)
        r = list(first[template])
        r[col["Name"]] = alias
        r[col["FileSource"]] = "raw\\" + rel.replace("/", "\\")
        r[col["Secondary"]] = secondary
        out.append(r)
    print(f"BO1 weapon sounds: {len(wrows)} rows, {len({r[0] for r in wrows})} aliases")
    for alias, (src, template) in EXTRA.items():
        rel = f"sound/mus/sth/{alias}.wav"
        dst = os.path.join(RAW, rel)
        ch, secs = copy_pcm(src if os.path.isabs(src) else os.path.join(C.EXTRACT, "snd", src), dst)
        if alias == "mus_sth_egg":
            set_egg_length(secs)
        r = list(first[template])
        r[col["Name"]] = alias
        r[col["FileSource"]] = "raw\\" + rel.replace("/", "\\")
        r[col["Secondary"]] = ""
        out.append(r)
        print(f"{alias}: {ch}ch {secs:.1f}s")
    os.makedirs(os.path.join(RAW, "soundbank"), exist_ok=True)
    with open(os.path.join(RAW, "soundbank", BANK + ".aliases.csv"), "w", encoding="latin1", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(out)


if __name__ == "__main__":
    main()
