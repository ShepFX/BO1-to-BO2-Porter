"""BO1 lightmaps + per-surface lightmap index, read from the map's decompressed fastfile.

The .ff is zlib after a 12-byte header. Each '*lightmapN_secondary' image (D3DFMT 23, RGB565) has
its width/height as u16s 32 bytes before the name and its pixels 12 bytes after the name's NUL.
The surface table (0x50 per surface, lightmap index at +0x34) is found by matching the first
surfaces read from memory (read_t5_brushmodels.py). Writes <map>-extract/lightmapN_secondary.npy
and surface_lightmap.json.
"""
import json, os, re, struct, sys, zlib
import numpy as np
import mapcfg as C

FF = {"kino": os.path.join(C.BO1_DIR, "zone/Common/zombie_theater.ff"),
      "sth": os.path.expandvars(r"%LOCALAPPDATA%/Plutonium/storage/t5/mods/Stairway_to_hell_bo1/zombie_sth.ff"),
      "derberg": os.path.expandvars(r"%LOCALAPPDATA%/Plutonium/storage/t5/mods/Derberg/zombie_derberg.ff")}


def main():
    zone_path = C.ex(f"{C.BO1}.zone")
    if not os.path.exists(zone_path):
        open(zone_path, "wb").write(zlib.decompress(open(FF[C.MAP], "rb").read()[12:]))
    z = open(zone_path, "rb").read()
    for m in re.finditer(rb"\*(lightmap\d+_secondary)\x00", z):
        w, h = struct.unpack_from("<HH", z, m.start() - 32)
        p = m.end() + 12
        px = np.frombuffer(z[p:p + w * h * 2], "<u2").reshape(h, w)
        rgb = np.stack([((px >> 11) & 31) * 255 // 31, ((px >> 5) & 63) * 255 // 63, (px & 31) * 255 // 31], -1).astype(np.uint8)
        np.save(C.ex(m.group(1).decode() + ".npy"), rgb)
        print(m.group(1).decode(), f"{w}x{h}", rgb.reshape(-1, 3).mean(0).round(1))

    bm_path = C.ex("kino_brushmodels.json")
    if not os.path.exists(bm_path):
        sys.exit("no brushmodels json yet (run read_t5_brushmodels.py in-game) - surface table skipped")
    S = json.load(open(bm_path))["surfaces"]
    key = lambda s: struct.pack("<IHHI", s["vertexIndex"], s["vertexCount"], s["faceCount"], s["faceIndex"])
    pos = z.find(key(S[0]))
    while pos != -1:
        base = pos - 0x1C
        if z[base + 0x50 + 0x1C:base + 0x50 + 0x28] == key(S[1]):
            break
        pos = z.find(key(S[0]), pos + 1)
    else:
        sys.exit("surface table not found in zone")
    lm = [z[base + i * 0x50 + 0x34] for i in range(len(S))]
    assert all(z[base + i * 0x50 + 0x1C:base + i * 0x50 + 0x28] == key(S[i]) for i in range(0, len(S), 53))
    json.dump(lm, open(C.ex("surface_lightmap.json"), "w"))
    print("surface lightmaps:", dict(zip(*np.unique(lm, return_counts=True))))


if __name__ == "__main__":
    main()
