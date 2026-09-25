"""Small sound bank with just the special-round AI sounds (dogs, leapers, panzers).

The whole Die Rise / Origins banks are too big to load next to TranZit's, so this copies only the
aliases whose names match each enemy (plus any Secondary aliases they chain to) out of the banks
dumped by the Unlinker (scratch-ai/snd_<zone>), and their audio files into zone_raw. The linker
turns soundbank/<BANK>.aliases.csv into the bank asset plus <BANK>.sabl/.sabs next to the zone,
which deploy.sh copies into the mod folder.
"""
import csv, os, re, shutil, wave
import mapcfg as C

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRATCH = os.path.join(ROOT, "scratch-ai")
RAW = os.path.join(C.BUILD, "zone_raw/zm_transit")
BANK = "zmb_kino_ai.all"
# Streamed survival music we have no audio for: use Kino's own BO1 tracks (decoded in scratch-music).
FALLBACK = {
    "mus_zombie_dog_start": "scratch-music/pcm/sound/mus/zombie/zombie_global/mus_zombie_dog_start.wav",
    "mus_doground_end": "scratch-music/pcm/sound/mus/zombie/zombie_global/mus_doground_end.wav",
}


def copy_wav(src, dst, rate=None):
    """Copy a PCM wav, optionally rewriting its sample rate (BO1 headers say e.g. 48008 Hz)."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if rate is None:
        shutil.copyfile(src, dst)
        return
    with wave.open(src) as w:
        params, frames = w.getparams(), w.readframes(w.getnframes())
    with wave.open(dst, "wb") as o:
        o.setparams(params._replace(framerate=rate))
        o.writeframes(frames)

SOURCES = [  # (dump folder, bank name, alias-name regex)
    # Only the dog sounds: the whole survival bank also redefines every weapon sound (it silenced
    # the Olympia when loaded next to TranZit's bank).
    ("surv", "zmb_survival_transit.all", r"dog|hellhound"),
    ("snd_zm_highrise", "zmb_highrise.all", r"leaper"),
    ("snd_zm_tomb", "zmb_tomb.all", r"mechz|mech_"),
]
if C.MAP == "sth":
    # Stairway to Hell has Brutus (Mob of the Dead) instead of dogs.
    SOURCES = [src for src in SOURCES if src[0] != "surv"] + [("snd_zm_prison", "zmb_alcatraz.all", r"brutus")]
    # BO2 weapons copied in from other maps bring only their weapon defs: their sounds come from here.
    SOURCES += [("snd_zm_tomb", "zmb_tomb.all", r"^(wpn|fly)_mp40")]


def main():
    header, out, files = None, [], 0
    for dump, bank, pat in SOURCES:
        path = os.path.join(SCRATCH, dump, "soundbank", bank + ".aliases.csv")
        with open(path, encoding="latin1", newline="") as f:
            reader = csv.reader(f)
            hdr = next(reader)
            rows = list(reader)
        header = header or hdr
        assert hdr == header, "alias csv columns differ between banks"
        name_i, file_i, sec_i = hdr.index("Name"), hdr.index("FileSource"), hdr.index("Secondary")
        storage_i = hdr.index("Storage")
        by_name = {}
        for r in rows:
            by_name.setdefault(r[name_i], []).append(r)
        want = {n for n in by_name if re.search(pat, n, re.I)}
        todo = list(want)
        while todo:  # follow Secondary links
            for r in by_name.get(todo.pop(), []):
                sec = r[sec_i]
                if sec and sec in by_name and sec not in want:
                    want.add(sec)
                    todo.append(sec)
        for r in rows:
            if r[name_i] not in want:
                continue
            # Streamed, not loaded: ~28 MB of loaded enemy sounds pushed TranZit's own loaded sounds
            # (the Olympia's shots) out of BO2's loaded-sound budget.
            r[storage_i] = "streamed"
            out.append(r)
            src = r[file_i].replace("\\", "/")
            if not src:
                continue
            rel = re.sub(r"^(raw|devraw)/", "", src)
            have = os.path.join(SCRATCH, dump, rel)
            rate = None
            if not os.path.exists(have) and os.path.exists(have + ".wav"):
                rel, have = rel + ".wav", have + ".wav"      # dumps append .wav; the linker needs it
            if not os.path.exists(have):
                key = next((k for k in FALLBACK if k in rel), None)
                if not key:
                    print("  no audio for", r[name_i], src)
                    if C.MAP == "sth":
                        out.pop()  # the linker fails the whole bank on a missing file (Brutus's gas -> smoke flux)
                    continue
                rel, have, rate = f"sound/mus/kino/{key}.wav", os.path.join(ROOT, FALLBACK[key]), 48000
            r[file_i] = "raw\\" + rel.replace("/", "\\")
            dst = os.path.join(RAW, rel)
            if not os.path.exists(dst):
                copy_wav(have, dst, rate)
                files += 1
        print(f"{bank}: {len(want)} aliases")
    os.makedirs(os.path.join(RAW, "soundbank"), exist_ok=True)
    with open(os.path.join(RAW, "soundbank", BANK + ".aliases.csv"), "w", encoding="latin1", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(out)
    print(f"{BANK}: {len(out)} rows, {files} new audio files")


if __name__ == "__main__":
    main()
