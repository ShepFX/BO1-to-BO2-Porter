"""Kino's own music and room tone as a small sound bank (zmb_kino_music.all) in the map zone.

The audio is BO1's, decoded from BO1's iwd archives into scratch-music/pcm (see scratch-music/*.py).
Aliases get new mus_kino_* / amb_kino_* names: stock banks already define the TranZit names and win
over a map bank that reuses them. Rows copy the settings of stock alias rows (music bus, 2d, streamed)
from the dumped Origins bank. BO1 headers carry odd rates (47932, 48008 Hz...), rewritten to 48000.

zm_transit.gsc points BO2's music states at these names (setupmusicstate) and
clientscripts/mp/zm_transit_amb.csc declares WAVE / EGG and the room tone.
"""
import csv, os, wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PCM = os.path.join(ROOT, "scratch-music/pcm/sound")
RAW = os.path.join(ROOT, "kino-build/zone_raw/zm_transit")
TEMPLATES = os.path.join(ROOT, "scratch-ai/snd_zm_tomb/soundbank/zmb_tomb.all.aliases.csv")
BANK = "zmb_kino_music.all"

# alias: (BO1 audio under scratch-music/pcm/sound, template alias, looping)
TRACKS = {
    "mus_kino_round_start": ("mus/zombie/zombie_global/mus_zombie_round_start.wav", "mus_zombie_round_start", False),
    "mus_kino_round_over": ("mus/zombie/zombie_global/mus_zombie_round_over.wav", "mus_zombie_round_over", False),
    "mus_kino_game_over": ("mus/zombie/game_over/mus_gameover_abracadavre.wav", "mus_zombie_game_over", False),
    "mus_kino_dog_start": ("mus/zombie/zombie_global/mus_zombie_dog_start.wav", "mus_zombie_dog_start", False),
    "mus_kino_dog_end": ("mus/zombie/zombie_global/mus_doground_end.wav", "mus_zombie_dog_start", False),
    "mus_kino_egg": ("mus/zombie/theater/115.wav", "mus_zmb_secret_song", False),
    "amb_kino_theater_bg": ("evt/zombie_theater/theater_amb_loop_l.wav", "amb_cave_wind_2d", True),
}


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
    for alias, (src, template, looping) in TRACKS.items():
        rel = f"sound/mus/kino/{alias}.wav"
        dst = os.path.join(RAW, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with wave.open(os.path.join(PCM, src)) as w:
            params, frames = w.getparams(), w.readframes(w.getnframes())
        with wave.open(dst, "wb") as o:
            o.setparams(params._replace(framerate=48000))
            o.writeframes(frames)
        r = list(first[template])
        r[col["Name"]] = alias
        r[col["FileSource"]] = "raw\\" + rel.replace("/", "\\")
        r[col["Secondary"]] = ""
        r[col["Storage"]] = "streamed"
        r[col["Looping"]] = "looping" if looping else "nonlooping"
        out.append(r)
        print(f"{alias}: {params.nchannels}ch {params.nframes / params.framerate:.1f}s")
    os.makedirs(os.path.join(RAW, "soundbank"), exist_ok=True)
    with open(os.path.join(RAW, "soundbank", BANK + ".aliases.csv"), "w", encoding="latin1", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(out)


if __name__ == "__main__":
    main()
