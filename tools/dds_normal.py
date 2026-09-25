"""Convert BO1 DXT5 normal maps (X in alpha, Y in green) to BO2's BC5 (X in red, Y in green).

A DXT5 alpha block is bit-identical to a BC4 block, so BC5's red block is copied as-is and
only the green channel (from the BC1 colour block) is decoded and re-encoded as BC4.
"""
import struct
import numpy as np

DXGI_FORMAT_BC5_UNORM = 83


def _bc1_green(blocks):
    """(n,8) BC1 colour blocks -> (n,16) green values 0..255 (4-colour mode, as DXT5 always is)."""
    c0 = blocks[:, 0].astype(np.uint16) | (blocks[:, 1].astype(np.uint16) << 8)
    c1 = blocks[:, 2].astype(np.uint16) | (blocks[:, 3].astype(np.uint16) << 8)
    g0 = ((c0 >> 5) & 63).astype(np.float32) * 255 / 63
    g1 = ((c1 >> 5) & 63).astype(np.float32) * 255 / 63
    palette = np.stack([g0, g1, (2 * g0 + g1) / 3, (g0 + 2 * g1) / 3], axis=1)
    bits = blocks[:, 4:8].astype(np.uint32)
    idx_word = bits[:, 0] | (bits[:, 1] << 8) | (bits[:, 2] << 16) | (bits[:, 3] << 24)
    idx = (idx_word[:, None] >> (2 * np.arange(16, dtype=np.uint32))) & 3
    return np.take_along_axis(palette, idx.astype(np.int64), axis=1)


def _bc4_encode(values):
    """(n,16) values 0..255 -> (n,8) BC4 blocks (8-interpolant mode)."""
    hi = values.max(axis=1)
    lo = values.min(axis=1)
    span = np.maximum(hi - lo, 1e-6)
    level = np.clip(np.rint((hi[:, None] - values) / span[:, None] * 7), 0, 7).astype(np.uint64)
    # level 0 -> index 0 (=hi), 7 -> index 1 (=lo), 1..6 -> 2..7
    index = np.where(level == 0, 0, np.where(level == 7, 1, level + 1)).astype(np.uint64)
    index[hi - lo < 0.5] = 0
    packed = np.zeros(len(values), np.uint64)
    for i in range(16):
        packed |= index[:, i] << np.uint64(3 * i)
    out = np.zeros((len(values), 8), np.uint8)
    out[:, 0] = np.rint(hi).astype(np.uint8)
    out[:, 1] = np.rint(lo).astype(np.uint8)
    for k in range(6):
        out[:, 2 + k] = ((packed >> np.uint64(8 * k)) & np.uint64(0xFF)).astype(np.uint8)
    return out


def convert(src, dst):
    """Returns False (and writes nothing) if src isn't a plain DXT5 2D texture."""
    raw = open(src, "rb").read()
    if raw[84:88] != b"DXT5":
        return False
    header = bytearray(raw[:128])
    data = np.frombuffer(raw[128:], np.uint8)
    n = len(data) // 16
    blocks = data[:n * 16].reshape(n, 16)
    red = blocks[:, :8]                       # DXT5 alpha block == BC4 block
    green = _bc4_encode(_bc1_green(blocks[:, 8:]))
    out = np.concatenate([red, green], axis=1).tobytes()
    header[84:88] = b"DX10"
    dx10 = struct.pack("<IIIII", DXGI_FORMAT_BC5_UNORM, 3, 0, 1, 0)
    open(dst, "wb").write(bytes(header) + dx10 + out)
    return True


def darken(src, dst, factor):
    """Copy a DXT1/DXT5 texture scaling its colour endpoints by factor (keeps block modes intact).
    Returns False for other formats."""
    raw = bytearray(open(src, "rb").read())
    four = bytes(raw[84:88])
    if four == b"DXT1":
        stride, off = 8, 0
    elif four in (b"DXT5", b"DXT3"):
        stride, off = 16, 8
    else:
        return False
    data = np.frombuffer(bytes(raw[128:]), np.uint8).copy()
    n = len(data) // stride
    blocks = data[:n * stride].reshape(n, stride)
    c0 = blocks[:, off].astype(np.uint16) | (blocks[:, off + 1].astype(np.uint16) << 8)
    c1 = blocks[:, off + 2].astype(np.uint16) | (blocks[:, off + 3].astype(np.uint16) << 8)

    def scale(c):
        r = np.rint(((c >> 11) & 31) * factor).astype(np.uint16)
        g = np.rint(((c >> 5) & 63) * factor).astype(np.uint16)
        b = np.rint((c & 31) * factor).astype(np.uint16)
        return (r << 11) | (g << 5) | b

    n0, n1 = scale(c0), scale(c1)
    # DXT1 picks 4- vs 3-colour mode from c0 > c1; keep the original mode.
    four_mode = c0 > c1
    fix = four_mode & (n0 <= n1)
    n0 = np.where(fix, np.minimum(n1 + 1, 0xFFFF), n0)
    three_mode = (c0 <= c1) & (n0 > n1)
    n1 = np.where(three_mode, n0, n1)
    blocks[:, off] = n0 & 0xFF
    blocks[:, off + 1] = n0 >> 8
    blocks[:, off + 2] = n1 & 0xFF
    blocks[:, off + 3] = n1 >> 8
    raw[128:128 + n * stride] = blocks.tobytes()
    open(dst, "wb").write(bytes(raw))
    return True
