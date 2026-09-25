"""Make every embedded image something BO2 can create a texture from.

Kino's images were all block-compressed with power-of-two sizes; Stairway to Hell brought in
uncompressed 32-bit RGBA (2048^2) and a 700x700 DXT5, and BO2 died loading the map with a D3D
E_INVALIDARG. Such images are decoded, box-downscaled to a power of two (max 1024) and written as
DXT1 (colour) or BC5 (normal maps, X from alpha when it varies, else red; Y from green).
"""
import glob, os, struct
import numpy as np
import dds_normal

MAX = 1024


def _565(c):
    return np.stack([((c >> 11) & 31) / 31, ((c >> 5) & 63) / 63, (c & 31) / 31], -1)


def _decode_bc1(data, w, h, stride, off):
    n = (w // 4) * (h // 4)
    b = np.frombuffer(data[:n * stride], np.uint8).reshape(n, stride)[:, off:off + 8]
    c0 = b[:, 0].astype(np.uint16) | (b[:, 1].astype(np.uint16) << 8)
    c1 = b[:, 2].astype(np.uint16) | (b[:, 3].astype(np.uint16) << 8)
    p0, p1 = _565(c0), _565(c1)
    four = (c0 > c1)[:, None] | (stride == 16)
    pal = np.stack([p0, p1, np.where(four, (2 * p0 + p1) / 3, (p0 + p1) / 2), np.where(four, (p0 + 2 * p1) / 3, 0)], 1)
    bits = b[:, 4:8].astype(np.uint32)
    word = bits[:, 0] | (bits[:, 1] << 8) | (bits[:, 2] << 16) | (bits[:, 3] << 24)
    idx = (word[:, None] >> (2 * np.arange(16, dtype=np.uint32))) & 3
    px = np.take_along_axis(pal, idx[:, :, None].astype(np.int64).repeat(3, 2), 1)
    rgb = px.reshape(h // 4, w // 4, 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(h, w, 3)
    return np.concatenate([rgb, np.ones((h, w, 1))], -1)


def decode(raw):
    """-> (H, W, 4) floats, or None for formats this doesn't handle."""
    h, w = struct.unpack_from("<II", raw, 12)
    four = raw[84:88]
    data = raw[128:]
    if four == b"DXT1":
        return _decode_bc1(data, w, h, 8, 0)
    if four in (b"DXT3", b"DXT5"):
        return _decode_bc1(data, w, h, 16, 8)
    flags, bits = struct.unpack_from("<II", raw, 80)[0], struct.unpack_from("<I", raw, 88)[0]
    if four == b"\0\0\0\0" and bits == 32:
        masks = struct.unpack_from("<4I", raw, 92)
        px = np.frombuffer(data[:w * h * 4], "<u4").reshape(h, w)
        chans = []
        for m in masks:
            if not m:
                chans.append(np.ones((h, w)))
                continue
            shift = (m & -m).bit_length() - 1
            chans.append(((px & m) >> shift) / (m >> shift))
        return np.stack(chans, -1)
    return None


def pow2_floor(x):
    return 1 << (int(x).bit_length() - 1)


def resize(img, w, h):
    H, W = img.shape[:2]
    if (W, H) == (w, h):
        return img
    ys = (np.arange(h) * H // h)
    xs = (np.arange(w) * W // w)
    fy, fx = max(H // h, 1), max(W // w, 1)
    acc = np.zeros((h, w, img.shape[2]))
    for dy in range(fy):
        for dx in range(fx):
            acc += img[np.minimum(ys + dy, H - 1)][:, np.minimum(xs + dx, W - 1)]
    return acc / (fy * fx)


def encode_bc1(rgb):
    h, w, _ = rgb.shape
    blocks = rgb.reshape(h // 4, 4, w // 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 3)
    lum = blocks @ np.array([0.299, 0.587, 0.114])
    hi, lo = blocks[np.arange(len(blocks)), lum.argmax(1)], blocks[np.arange(len(blocks)), lum.argmin(1)]
    pack = lambda c: (np.rint(c[:, 0] * 31).astype(np.uint16) << 11) | (np.rint(c[:, 1] * 63).astype(np.uint16) << 5) | np.rint(c[:, 2] * 31).astype(np.uint16)
    c0, c1 = pack(hi), pack(lo)
    c0, c1 = np.maximum(c0, c1), np.minimum(c0, c1)
    c0 = np.where((c0 == c1) & (c0 < 0xFFFF), c0 + 1, c0)
    p0, p1 = _565(c0), _565(c1)
    pal = np.stack([p0, p1, (2 * p0 + p1) / 3, (p0 + 2 * p1) / 3], 1)
    idx = ((blocks[:, :, None, :] - pal[:, None, :, :]) ** 2).sum(-1).argmin(-1).astype(np.uint32)
    word = np.zeros(len(blocks), np.uint32)
    for i in range(16):
        word |= idx[:, i] << np.uint32(2 * i)
    out = np.zeros((len(blocks), 8), np.uint8)
    out[:, 0], out[:, 1], out[:, 2], out[:, 3] = c0 & 0xFF, c0 >> 8, c1 & 0xFF, c1 >> 8
    for k in range(4):
        out[:, 4 + k] = (word >> np.uint32(8 * k)) & 0xFF
    return out.tobytes()


def _blocks(ch):
    h, w = ch.shape
    return ch.reshape(h // 4, 4, w // 4, 4).transpose(0, 2, 1, 3).reshape(-1, 16)


def header(w, h, fourcc, linear, dx10=None):
    hdr = struct.pack("<4sIIIIIII44sII4sIIIIIIIIII", b"DDS ", 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000, h, w,
                      linear, 0, 1, bytes(44), 32, 0x4, fourcc, 0, 0, 0, 0, 0, 0x1000, 0, 0, 0, 0)
    return hdr + (struct.pack("<IIIII", dx10, 3, 0, 1, 0) if dx10 else b"")


def fix(path):
    raw = open(path, "rb").read()
    h, w = struct.unpack_from("<II", raw, 12)
    four = raw[84:88]
    ok_fmt = four in (b"DXT1", b"DXT3", b"DXT5", b"DX10")
    if ok_fmt and not (w & (w - 1)) and not (h & (h - 1)) and max(w, h) <= 4096:
        return False
    img = decode(raw)
    if img is None:
        print("  dds_fix: can't decode", os.path.basename(path), four)
        return False
    nw, nh = min(pow2_floor(w), MAX), min(pow2_floor(h), MAX)
    img = resize(img, max(nw, 4), max(nh, 4))
    nh, nw = img.shape[:2]
    if os.path.basename(path).lower().endswith("_n.dds"):
        x = img[..., 3] if np.ptp(img[..., 3]) > 0.05 else img[..., 0]
        red = dds_normal._bc4_encode(_blocks(x * 255))
        green = dds_normal._bc4_encode(_blocks(img[..., 1] * 255))
        data = np.concatenate([red, green], 1).tobytes()
        out = header(nw, nh, b"DX10", nw * nh, dds_normal.DXGI_FORMAT_BC5_UNORM) + data
    else:
        out = header(nw, nh, b"DXT1", nw * nh // 2) + encode_bc1(np.clip(img[..., :3], 0, 1))
    open(path, "wb").write(out)
    print(f"  dds_fix: {os.path.basename(path)} {w}x{h} {four} -> {nw}x{nh}")
    return True


def fix_all(images_dir):
    return sum(fix(p) for p in glob.glob(os.path.join(images_dir, "*.dds")))


if __name__ == "__main__":
    import mapcfg as C
    fix_all(os.path.join(C.BUILD, "zone_raw/zm_transit/images"))
