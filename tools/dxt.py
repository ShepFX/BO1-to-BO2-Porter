"""Minimal DXT1 decoder (numpy) for reading BO1 lightmaps."""
import struct
import numpy as np


def _565(c):
    r = ((c >> 11) & 31) * 255 / 31
    g = ((c >> 5) & 63) * 255 / 63
    b = (c & 31) * 255 / 31
    return np.stack([r, g, b], -1)


def decode_dxt1(path):
    raw = open(path, "rb").read()
    h, w = struct.unpack_from("<II", raw, 12)
    data = np.frombuffer(raw[128:128 + (w // 4) * (h // 4) * 8], np.uint8).reshape(-1, 8)
    c0 = data[:, 0].astype(np.uint16) | (data[:, 1].astype(np.uint16) << 8)
    c1 = data[:, 2].astype(np.uint16) | (data[:, 3].astype(np.uint16) << 8)
    p0, p1 = _565(c0), _565(c1)
    four = (c0 > c1)[:, None]
    p2 = np.where(four, (2 * p0 + p1) / 3, (p0 + p1) / 2)
    p3 = np.where(four, (p0 + 2 * p1) / 3, 0)
    pal = np.stack([p0, p1, p2, p3], 1)
    bits = data[:, 4].astype(np.uint32) | (data[:, 5].astype(np.uint32) << 8) | (data[:, 6].astype(np.uint32) << 16) | (data[:, 7].astype(np.uint32) << 24)
    idx = (bits[:, None] >> (2 * np.arange(16, dtype=np.uint32))) & 3
    px = np.take_along_axis(pal, idx[:, :, None].astype(np.int64).repeat(3, 2), 1)
    img = px.reshape(h // 4, w // 4, 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(h, w, 3)
    return img.astype(np.uint8)
