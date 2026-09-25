"""Per-vertex lighting baked from Kino's BO1 lightmaps (brightness only).

BO1 world vertices carry a lightmap UV (bytes 28..35 of the 44-byte GfxWorldVertex); each surface
names its lightmap (0/1, 31 = none). The secondary lightmap is RGB565; its green channel is used as
brightness because the red/blue channels carry a colour encoding BO2 can't use directly.
Writes kino-extract/vertex_light.npy: (vertex_count,) floats.
"""
import json, os
import mapcfg as C
import numpy as np

ROOT = os.path.join(os.path.dirname(__file__), "..")
EX = C.EXTRACT
GAIN = 0.8          # BO1 lightmaps are stored at ~half intensity (overbright); lower = darker
UNLIT = 0.55        # surfaces with no lightmap (index 31)
FLOOR = 0.2         # never pitch black: vertices sit on chart edges


def dilate(img, passes=6):
    """Fill empty (black) atlas padding with the neighbouring chart's values, so vertices sampled
    right on a chart edge pick up real lighting instead of the black gutter."""
    img = img.copy()
    for _ in range(passes):
        empty = img < 0.02
        if not empty.any():
            break
        best = img.copy()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            best = np.maximum(best, np.roll(np.roll(img, dy, 0), dx, 1))
        img = np.where(empty, best, img)
    return img


def main():
    raw = np.fromfile(C.ex("kino_gfx_vertices.bin"), np.uint8).reshape(-1, 44)
    uv = raw[:, 28:36].copy().view(np.float32).reshape(-1, 2)
    maps = [dilate(np.load(os.path.join(EX, f"lightmap{i}_secondary.npy"))[..., 1].astype(np.float32) / 255) for i in range(4) if os.path.exists(os.path.join(EX, f"lightmap{i}_secondary.npy"))]
    surf_lm = json.load(open(os.path.join(EX, "surface_lightmap.json")))
    surfaces = json.load(open(C.ex("kino_brushmodels.json")))["surfaces"]
    light = np.full(len(raw), UNLIT, np.float32)
    for s, lm in zip(surfaces, surf_lm):
        if lm >= len(maps):
            continue
        sl = slice(s["vertexIndex"], s["vertexIndex"] + s["vertexCount"])
        img = maps[lm]
        h, w = img.shape
        # Each lightmap stacks two layers of the same lighting (top/bottom halves): lightmap UV v
        # addresses one half, so sample both and average.
        x = np.clip((uv[sl, 0] % 1) * w, 0, w - 1).astype(int)
        v = uv[sl, 1] % 1
        y0 = np.clip(v * 0.5 * h, 0, h - 1).astype(int)
        y1 = np.clip((v * 0.5 + 0.5) * h, 0, h - 1).astype(int)
        light[sl] = np.clip((img[y0, x] + img[y1, x]) * 0.5 * GAIN, FLOOR, 1.0)
    # Surfaces without a lightmap (index 31: overlay patches, trims) take the average lighting of
    # lit geometry around them, so they don't show as flat pale patches.
    pos = raw[:, 0:12].copy().view(np.float32).reshape(-1, 3)
    lit = np.zeros(len(raw), bool)
    for s, lm in zip(surfaces, surf_lm):
        if lm < len(maps):
            lit[s["vertexIndex"]:s["vertexIndex"] + s["vertexCount"]] = True
    cell = 48.0
    keys = np.floor(pos / cell).astype(np.int64)
    sums, counts = {}, {}
    for k, v in zip(map(tuple, keys[lit]), light[lit]):
        sums[k] = sums.get(k, 0.0) + v
        counts[k] = counts.get(k, 0) + 1
    fallback = float(np.median(light[lit]))
    offsets = [(dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)]
    for i in np.where(~lit)[0]:
        k = tuple(keys[i])
        if k in counts:
            light[i] = sums[k] / counts[k]
            continue
        t = n = 0
        for o in offsets:
            kk = (k[0] + o[0], k[1] + o[1], k[2] + o[2])
            if kk in counts:
                t += sums[kk]
                n += counts[kk]
        light[i] = t / n if n else fallback
    np.save(os.path.join(EX, "vertex_light.npy"), light)
    print(f"baked {len(light)} vertices: mean {light.mean():.2f}, 5/50/95% {np.percentile(light, [5, 50, 95]).round(2)}")


if __name__ == "__main__":
    main()
