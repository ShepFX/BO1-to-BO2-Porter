"""Sounds for ported BO1 weapons: every alias a BO1 weapon file names (fire, reload notetracks...),
followed through its secondary layers in the BO1 mod's own sound bank (tools/bo1_sndbank.py), decoded
to 48 kHz PCM and turned into BO2 alias rows.

BO2 alias rows copy an Origins MP40 row chosen by the alias's role (player/NPC fire, distant fire, bass,
ring-off tail, Pack-a-Punch layer, foley). Aliases are renamed with PREFIX so they can't collide with
the stock BO2 banks' names (a stock alias of the same name would win).

rows(weapon_files) -> (list of (alias, template alias, wav path, secondary)), set of BO1 alias names.
"""
import glob, os, re, struct, subprocess, wave, zlib
import mapcfg as C
import bo1_sndbank

MOD_FF = os.path.expandvars(r"%LOCALAPPDATA%/Plutonium/storage/t5/mods/Stairway_to_hell_bo1/mod.ff")
BO1_ZONES = os.path.join(C.BO1_DIR, "zone/Common")
# Searched in order, as BO1 layers them: the mod's own bank, then BO1's common zombies bank (the stock
# guns' sounds: FAMAS, HK21, M60, Mac 10, silenced Commando/AUG/L96A1, Pack-a-Punch layers...).
BANKS = [(MOD_FF, "sth.all"), (os.path.join(BO1_ZONES, "common_zombie.ff"), "zmb_common.all")]
if C.MAP == "derberg":
    # Der Berg's mod bank, BO1's zombies bank, and BO1 multiplayer's (Enfield and Uzi are MP guns).
    BANKS = [(os.path.join(os.path.dirname(C.BO1_DIR), "Derberg", "mod.ff"), "derberg.all"),
             (os.path.join(BO1_ZONES, "common_zombie.ff"), "zmb_common.all"),
             (os.path.join(BO1_ZONES, "common_mp.ff"), "mpl_common.all")]
PREFIX = "b1_"
OUT = os.path.join(C.EXTRACT, "snd", "bo1wpn")
ZONE_CACHE = os.path.join(C.ROOT, "scratch-weapons", "bo1zones")
WMA, PCM16, MSADPCM = 7, 0, 6
BYTES_PER_SEC = (20000, 12000, 24000, 6000)  # not stored: the first that decodes cleanly is the right class

_bank = None


class Layered:
    """Several parsed banks searched in order."""
    def __init__(self, banks):
        self.banks = banks

    def __contains__(self, name):
        return any(name in b for b in self.banks)

    def __getitem__(self, name):
        return next(b[name] for b in self.banks if name in b)

    def get(self, name, default=None):
        return self[name] if name in self else default


def bank():
    global _bank
    if _bank is None:
        os.makedirs(ZONE_CACHE, exist_ok=True)
        parsed = []
        for ff, name in BANKS:
            # (mod.ff names repeat across mods: keep each mod's folder in the cache name)
            stem = os.path.basename(ff) if os.path.basename(ff) != "mod.ff" else os.path.basename(os.path.dirname(ff)) + "_mod.ff"
            cache = os.path.join(ZONE_CACHE, stem + ".bin")
            if not os.path.exists(cache):
                open(cache, "wb").write(zlib.decompress(open(ff, "rb").read()[12:]))
            b, stats = bo1_sndbank.parse(open(cache, "rb").read(), name)
            print(f"  BO1 bank {name}: {stats['resolved']}/{stats['aliases']} alias variants resolved")
            parsed.append(b)
        _bank = Layered(parsed)
    return _bank


def ffmpeg():
    hits = glob.glob(os.path.expandvars(r"%LOCALAPPDATA%/Microsoft/WinGet/Packages/Gyan.FFmpeg*/*/bin/ffmpeg.exe"))
    return hits[0] if hits else "ffmpeg"


def decode(snd, dst):
    """BO1 LoadedSound -> 48 kHz 16-bit PCM wav. Returns True on success."""
    if os.path.exists(dst):
        return True
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if snd.fmt == PCM16:
        src = dst + ".src.wav"
        with wave.open(src, "wb") as w:
            w.setnchannels(snd.channels), w.setsampwidth(2), w.setframerate(snd.rate)
            w.writeframes(snd.data)
        ok = subprocess.run([ffmpeg(), "-v", "error", "-y", "-i", src, "-ar", "48000", "-c:a", "pcm_s16le", dst]).returncode == 0
        os.remove(src)
        return ok
    if snd.fmt == MSADPCM:
        import bo1snd
        B = 262 * snd.channels  # BO1's MS-ADPCM block size (as in its .iwd sounds)
        frames = []
        for k in range(0, len(snd.data) - B + 1, B):
            frames.extend(bo1snd.decode_block(snd.data[k:k + B], snd.channels))
        src = dst + ".src.wav"
        with wave.open(src, "wb") as w:
            w.setnchannels(snd.channels), w.setsampwidth(2), w.setframerate(snd.rate)
            w.writeframes(b"".join(struct.pack(f"<{snd.channels}h", *f) for f in frames))
        ok = subprocess.run([ffmpeg(), "-v", "error", "-y", "-i", src, "-ar", "48000", "-c:a", "pcm_s16le", dst]).returncode == 0
        os.remove(src)
        return ok
    if snd.fmt != WMA:
        print("  unsupported BO1 sound format", snd.fmt, snd.name)
        return False
    seek_n = len(snd.seek) // 4 or 1
    src = dst + ".xwma"
    for bps in BYTES_PER_SEC:
        fmtc = struct.pack("<HHIIHHH", 0x161, snd.channels, snd.rate, bps, len(snd.data) // seek_n, 16, 0)
        body = b"XWMA" + b"fmt " + struct.pack("<I", len(fmtc)) + fmtc
        body += b"dpds" + struct.pack("<I", len(snd.seek)) + snd.seek + b"data" + struct.pack("<I", len(snd.data)) + snd.data
        open(src, "wb").write(b"RIFF" + struct.pack("<I", len(body)) + body)
        r = subprocess.run([ffmpeg(), "-v", "error", "-y", "-i", src, "-ar", "48000", "-c:a", "pcm_s16le", dst],
                           capture_output=True, text=True)
        if r.returncode == 0 and not r.stderr.strip():
            break
    else:
        print("  could not decode", snd.name)
        if os.path.exists(dst):
            os.remove(dst)
    os.remove(src)
    return os.path.exists(dst)


def template_for(alias):
    """Origins MP40 alias row whose settings suit this alias's role."""
    a = alias.lower()
    if "uber" in a or "pap" in a or "flux" in a:
        return "wpn_mp40_fire_plr_pap" if ("_st" in a or "plr" in a) else "wpn_mp40_fire_npc_pap"
    if "dist" in a:
        return "wpn_mp40_fire_npc_dist"
    if "bass" in a or "lfe" in a or "swt" in a:
        return "wpn_mp40_bass_swt"
    if "ring" in a or "decay" in a or "tail" in a:
        return "wpn_mp40_fire_plr_decay"
    if "fire" in a or "shot" in a:
        return "wpn_mp40_fire_plr" if "plr" in a else "wpn_mp40_fire_npc"
    # Reload/foley: a 3D row. BO1 plays the same alias for the viewmodel and for other players' world
    # model, and the 2D fly_mp40_mag_out_plr put every teammate's reload in your ears (6 Dec). On your
    # own player a 3D sound is at distance 0, so it still plays at full volume.
    return "fly_assault_raise_npc"


def weapon_aliases(fields):
    """BO1 alias names a weapon file uses: *Sound* fields and notetrackSoundMap values."""
    names = set()
    for k, v in fields.items():
        if not v:
            continue
        if k in ("_notetracks", "_sndnt"):  # animation notetracks (only those that are aliases get used)
            names |= set(v.split())
        elif k == "notetrackSoundMap":
            toks = v.split()
            names |= set(toks[1::2])
        elif "sound" in k.lower() and "notetrack" not in k.lower():
            names.add(v)
    return names


def rows(weapon_files):
    b = bank()
    want, seen, out, raw = set(), set(), [], set()
    for fields in weapon_files:
        want |= {a for a in weapon_aliases(fields) if a in b}
        raw |= set(fields.get("_sndnt", "").split())  # played by name from "sndnt#" notetracks
    queue = sorted(want)
    while queue:
        alias = queue.pop(0)
        if alias in seen or alias not in b:
            continue
        seen.add(alias)
        for i, var in enumerate(b[alias]):
            if not var.file or var.file[0] != "loaded":
                continue
            snd = var.file[1]
            if not snd.name:
                continue
            wav = os.path.join(OUT, re.sub(r"[^A-Za-z0-9_]+", "_", snd.name.replace("sound\\", "")[:-4]) + ".wav")
            if not decode(snd, wav):
                continue
            sec = var.secondary if var.secondary in b else ""
            if sec and sec not in seen:
                queue.append(sec)
            out.append((PREFIX + alias, template_for(alias), wav, PREFIX + sec if sec else ""))
            if alias in raw:
                out.append((alias, template_for(alias), wav, PREFIX + sec if sec else ""))
    return out, seen


def alias_rows(names, template, prefix=""):
    """BO1 aliases by name (and their secondaries) -> BO2 rows, like rows() but for any sound; template(alias)
    picks the Origins row whose settings to copy."""
    b = bank()
    queue, seen, out = sorted(n for n in names if n in b), set(), []
    while queue:
        alias = queue.pop(0)
        if alias in seen or alias not in b:
            continue
        seen.add(alias)
        for var in b[alias]:
            if not var.file or var.file[0] != "loaded" or not var.file[1].name:
                continue
            snd = var.file[1]
            wav = os.path.join(OUT, re.sub(r"[^A-Za-z0-9_]+", "_", snd.name.replace("sound\\", "")[:-4]) + ".wav")
            if not decode(snd, wav):
                continue
            sec = var.secondary if var.secondary in b else ""
            if sec and sec not in seen:
                queue.append(sec)
            out.append((prefix + alias, template(alias), wav, prefix + sec if sec else ""))
    return out
