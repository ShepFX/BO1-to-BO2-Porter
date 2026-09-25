"""Procedural midnight sky for Kino: six 1024x1024 DXT1 cube faces around the map.

Deep navy near the horizon fading to near-black overhead, faint cool glow along the horizon,
and a star field. Writes images/_k_sky_<face>.dds, materials kino/sky_<face>.json, and
kino-extract/sky.json (face axes) for build_kino.py.
"""
import json, os, struct
import mapcfg as C
import numpy as np
import build_materials as bm

SIZE = 1024
FACES = ["px", "nx", "py", "ny", "pz", "nz"]
# (center, u axis, v axis) per face in game space (Z up); v runs down the image.
AXES = {
    "px": ((1, 0, 0), (0, 1, 0), (0, 0, -1)),
    "nx": ((-1, 0, 0), (0, -1, 0), (0, 0, -1)),
    "py": ((0, 1, 0), (-1, 0, 0), (0, 0, -1)),
    "ny": ((0, -1, 0), (1, 0, 0), (0, 0, -1)),
    "pz": ((0, 0, 1), (0, 1, 0), (1, 0, 0)),
    "nz": ((0, 0, -1), (0, 1, 0), (-1, 0, 0)),
}
ZENITH = np.array([0.004, 0.006, 0.014])
HORIZON = np.array([0.035, 0.045, 0.075])
GROUND = np.array([0.008, 0.009, 0.012])


def sky_color(d, rng):
    """One smooth curve from horizon to zenith (no mid colour stop, which showed as a ring)."""
    z = d[..., 2]
    t = np.clip(z, 0, 1) ** 0.45
    col = HORIZON + (ZENITH - HORIZON) * t[..., None]
    below = np.clip(1 + z * 5, 0, 1)[..., None]
    col = np.where((z < 0)[..., None], GROUND + (HORIZON - GROUND) * below, col)
    # stars: hashed from the direction so faces line up at their seams
    q = np.floor(d * 700).astype(np.int64)
    h = (q[..., 0] * 73856093) ^ (q[..., 1] * 19349663) ^ (q[..., 2] * 83492791)
    h = (h & 0xFFFFFF) / float(0xFFFFFF)
    star = (h > 0.9965) & (z > 0.05)
    bright = 0.35 + 0.65 * ((h - 0.9965) / 0.0035) ** 2
    col = np.where(star[..., None], np.maximum(col, bright[..., None] * np.array([0.85, 0.9, 1.0])), col)
    # dither by ~1 step of the 5/6-bit channels so the gradient doesn't band after compression
    col = col + (rng.random(col.shape[:-1] + (1,)) - 0.5) * np.array([1 / 31, 1 / 63, 1 / 31])
    return np.clip(col, 0, 1)


def encode_dxt1(img):
    """img: (H, W, 3) floats 0..1 -> DXT1 bytes (endpoints = block min/max along luminance)."""
    h, w, _ = img.shape
    blocks = img.reshape(h // 4, 4, w // 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 3)
    lum = blocks @ np.array([0.299, 0.587, 0.114])
    hi = blocks[np.arange(len(blocks)), lum.argmax(1)]
    lo = blocks[np.arange(len(blocks)), lum.argmin(1)]

    def pack(c):
        r = np.rint(c[:, 0] * 31).astype(np.uint16)
        g = np.rint(c[:, 1] * 63).astype(np.uint16)
        b = np.rint(c[:, 2] * 31).astype(np.uint16)
        return (r << 11) | (g << 5) | b

    c0, c1 = pack(hi), pack(lo)
    swap = c0 < c1
    c0, c1 = np.where(swap, c1, c0), np.where(swap, c0, c1)
    same = c0 == c1
    c0 = np.where(same & (c0 < 0xFFFF), c0 + 1, c0)

    def unpack(c):
        return np.stack([((c >> 11) & 31) / 31, ((c >> 5) & 63) / 63, (c & 31) / 31], -1)

    p0, p1 = unpack(c0), unpack(c1)
    pal = np.stack([p0, p1, (2 * p0 + p1) / 3, (p0 + 2 * p1) / 3], 1)
    dist = ((blocks[:, :, None, :] - pal[:, None, :, :]) ** 2).sum(-1)
    idx = dist.argmin(-1).astype(np.uint32)
    bits = np.zeros(len(blocks), np.uint32)
    for i in range(16):
        bits |= idx[:, i] << np.uint32(2 * i)
    out = np.zeros((len(blocks), 8), np.uint8)
    out[:, 0], out[:, 1] = c0 & 0xFF, c0 >> 8
    out[:, 2], out[:, 3] = c1 & 0xFF, c1 >> 8
    for k in range(4):
        out[:, 4 + k] = (bits >> np.uint32(8 * k)) & 0xFF
    return out.tobytes()


def dds_header(w, h):
    return struct.pack("<4sIIIIIII44sII4sIIIIIIIIII", b"DDS ", 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000, h, w,
                       w * h // 2, 0, 1, bytes(44), 32, 0x4, b"DXT1", 0, 0, 0, 0, 0, 0x1000, 0, 0, 0, 0)


def main():
    rng = np.random.default_rng(7)
    templates = bm.load_templates()
    tmpl = templates[bm.T6_UNLIT["wc_unlit"]]
    t = (np.arange(SIZE) + 0.5) / SIZE * 2 - 1
    uu, vv = np.meshgrid(t, t)
    out = {}
    for face in FACES:
        c, u, v = (np.array(a, float) for a in AXES[face])
        d = c + uu[..., None] * u + vv[..., None] * v
        d /= np.linalg.norm(d, axis=-1, keepdims=True)
        img = sky_color(d, rng)
        open(os.path.join(bm.RAW, "images", f"_k_sky_{face}.dds"), "wb").write(dds_header(SIZE, SIZE) + encode_dxt1(img))
        mat = json.loads(json.dumps(tmpl))
        for tx in mat["textures"]:
            tx["image"] = f"*k_sky_{face}"
            tx["samplerState"].update({"clampU": True, "clampV": True})
        for sb in mat.get("stateBits", []):
            sb["cullFace"] = "none"
        json.dump(mat, open(os.path.join(bm.RAW, "materials", f"kino/sky_{face}.json"), "w"), indent=2)
        out[face] = {"material": f"kino/sky_{face}", "axes": AXES[face]}
    json.dump(out, open(C.ex("sky.json"), "w"), indent=1)
    print(f"sky: procedural midnight, 6 faces {SIZE}x{SIZE}")


if __name__ == "__main__":
    main()
