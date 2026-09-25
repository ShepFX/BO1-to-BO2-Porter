"""Pull BO1 loaded sounds (xWMA) out of a BO1 fastfile into 48 kHz PCM wavs.

BO1 keeps loaded sounds inside its zones: each is a LoadedSound (name + snd_asset header), its name
string, a seek table (one u32 per 4 KB packet: cumulative decoded bytes) and the WMA packet data, all
inline in the decompressed .ff (the .ff is zlib after a 12-byte header). OAT can't dump BO1 sound banks,
so this finds the sound by name, wraps its packets in an xWMA RIFF (fmt + dpds + data) and decodes it
with FFmpeg (winget Gyan.FFmpeg). Used for STH's PPSh, whose fire aliases play BO1's PM-63 shots, the
Skorpion ring-off tails and the Pack-a-Punch shot layers from the mod's own mod.ff.
Writes <map>-extract/snd/bo1/<folder>_<name>.wav.
"""
import glob, os, re, struct, subprocess, wave, zlib
import mapcfg as C

MOD_FF = os.path.expandvars(r"%LOCALAPPDATA%/Plutonium/storage/t5/mods/Stairway_to_hell_bo1/mod.ff")
SOUNDS = [  # names as stored in the zone (BO1 loaded-sound paths)
    r"sound\wpn\smg\pm63\plr\shot\shot_00.wav", r"sound\wpn\smg\pm63\plr\shot\shot_01.wav",
    r"sound\wpn\smg\pm63\plr\shot\shot_02.wav", r"sound\wpn\smg\pm63\plr\shot\shot_03.wav",
    r"sound\wpn\smg\pm63\plr\shot\shot_04.wav", r"sound\wpn\smg\pm63\lfe\lfe_00.wav",
    r"sound\wpn\smg\skorpion\plr\ringoff\ringoff_f.wav", r"sound\wpn\smg\skorpion\plr\ringoff\ringoff_r.wav",
    r"sound\wpn\pap\pap_shot_m.wav", r"sound\wpn\pap\pap_shot_st.wav",
]
OUT = os.path.join(C.EXTRACT, "snd", "bo1")
WMA_FORMAT = 7
BYTES_PER_SEC = (20000, 12000, 24000, 6000)  # not stored: try each, keep the first that decodes cleanly
# (WMAv2 decodes identically for any rate in the right class; a wrong class errors out)


def ffmpeg():
    hits = glob.glob(os.path.expandvars(r"%LOCALAPPDATA%/Microsoft/WinGet/Packages/Gyan.FFmpeg*/*/bin/ffmpeg.exe"))
    return hits[0] if hits else "ffmpeg"


def out_name(name):
    parts = name[:-4].split("\\")
    return f"{parts[-2]}_{parts[-1]}.wav"


def main():
    zone = zlib.decompress(open(MOD_FF, "rb").read()[12:])
    os.makedirs(OUT, exist_ok=True)
    for name in SOUNDS:
        p = zone.find(name.encode() + b"\x00")
        if p < 0:
            print("  not in zone:", name)
            continue
        # snd_asset: version frames rate channels header block buffer format chflags flags seekN seek* size data*
        _, frames, rate, ch, _, _, _, fmt, _, _, seek_n, _, size, _ = struct.unpack("<14I", zone[p - 56:p])
        if fmt != WMA_FORMAT:
            print("  not xWMA:", name, fmt)
            continue
        q = p + len(name) + 1
        dpds, data = zone[q:q + 4 * seek_n], zone[q + 4 * seek_n:q + 4 * seek_n + size]
        src, dst = os.path.join(OUT, "_tmp.xwma"), os.path.join(OUT, out_name(name))
        for bps in BYTES_PER_SEC:
            fmtc = struct.pack("<HHIIHHH", 0x161, ch, rate, bps, size // seek_n, 16, 0)  # packet size
            body = b"XWMA" + b"fmt " + struct.pack("<I", len(fmtc)) + fmtc
            body += b"dpds" + struct.pack("<I", len(dpds)) + dpds + b"data" + struct.pack("<I", len(data)) + data
            open(src, "wb").write(b"RIFF" + struct.pack("<I", len(body)) + body)
            r = subprocess.run([ffmpeg(), "-v", "error", "-y", "-i", src, "-ar", "48000", "-c:a", "pcm_s16le", dst],
                               capture_output=True, text=True)
            if r.returncode == 0 and not r.stderr.strip():
                break
        os.remove(src)
        with wave.open(dst) as w:
            got = w.getnframes()
        want = round(frames * 48000 / rate)  # (44.1 kHz sounds are resampled to 48 kHz)
        print(f"{out_name(name)}: {ch}ch {got}/{want} frames" + ("" if abs(got - want) < 600 else "  (length differs)"))


if __name__ == "__main__":
    main()
