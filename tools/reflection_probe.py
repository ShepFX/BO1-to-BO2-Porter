"""Default reflection probe cube map for maps built with the OAT fork.

The fork's GfxWorld has one reflection probe. With no cube map it used the 2D $black image, which
BO2 samples as a cube: reflective surfaces (scratched metal, wet floors) came out lime green.
Stock maps' probe 0 is a 4x4 DXT5 cube with 3 mips (zm_transit: black). We write the same layout in
a dim neutral grey so metal keeps a little shine; the fork's linker picks up
images/_reflection_probe0.dds when it exists.
"""
import os
import struct

GREY = (0, 0, 0)  # stock probe 0 is black; grey lit every shiny surface (yellow pipes, white patches, 6 Dec)


def _rgb565(r, g, b):
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


# BO1's probe at full strength over-reflects in BO2: BO1's packed specular maps turned painted pipes gold and
# lit metal and wet floors too brightly (6 Dec, owner: "tone down slightly").
PROBE_SCALE = 0.4


def _scale_dxt1(data, k):
    """Scale every DXT1 block's endpoint colours (keeps 4-colour mode; a block that would flip becomes solid)."""
    out = bytearray(data)
    for off in range(128, len(out) - 7, 8):
        c0, c1 = struct.unpack_from("<HH", out, off)
        def sc(c):
            r, g, b = (c >> 11) & 31, (c >> 5) & 63, c & 31
            return (int(r * k + 0.5) << 11) | (int(g * k + 0.5) << 5) | int(b * k + 0.5)
        n0, n1 = sc(c0), sc(c1)
        if c0 > c1 and n0 <= n1:
            struct.pack_into("<HHI", out, off, n0, n0, 0)
        else:
            struct.pack_into("<HH", out, off, n0, n1)
    return bytes(out)


def _face_means(data):
    """Average RGB of each face's top mip of a DXT1 cube (block endpoints)."""
    w = struct.unpack_from("<I", data, 16)[0]
    mips = max(1, struct.unpack_from("<I", data, 28)[0])
    face_size = sum(max(1, (w >> m) // 4) ** 2 * 8 for m in range(mips))
    top = max(1, w // 4) ** 2
    out = []
    for f in range(6):
        acc, n = [0, 0, 0], 0
        base = 128 + f * face_size
        for b in range(top):
            for c in struct.unpack_from("<HH", data, base + b * 8):
                acc[0] += ((c >> 11) & 31) * 255 // 31
                acc[1] += ((c >> 5) & 63) * 255 // 63
                acc[2] += (c & 31) * 255 // 31
                n += 1
        out.append(tuple(a // max(n, 1) for a in acc))
    return out


def _write_cube(path, faces):
    """Stock probe layout (4x4 DXT5 cube, 3 mips), one colour per face."""
    size, mips = 4, 3
    header = bytearray(128)
    header[0:4] = b"DDS "
    flags = 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000 | 0x80000
    struct.pack_into("<IIIIIII", header, 4, 124, flags, size, size, 16, 1, mips)
    struct.pack_into("<II4s", header, 76, 32, 0x4, b"DXT5")
    struct.pack_into("<II", header, 108, 0x1000 | 0x8 | 0x400000, 0xFE00)
    body = b""
    for rgb in faces:
        c = _rgb565(*rgb)
        body += (bytes([255, 255, 0, 0, 0, 0, 0, 0]) + struct.pack("<HHI", c, c, 0)) * mips
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(bytes(header) + body)


def bo1_probe(dump):
    """The BO1 map's own baked probe cube (Husky/OAT dump: images/_reflection_probe1.dds; probe 0 is a stub)."""
    best = None
    d = os.path.join(dump, "out", "images")
    for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if n.startswith("_reflection_probe") and n.endswith(".dds"):
            p = os.path.join(d, n)
            if os.path.getsize(p) > 1024 and (best is None or os.path.getsize(p) > os.path.getsize(best)):
                best = p
    return best


def write(path, rgb=GREY, dump=None):
    """Probe 0 for the BO2 map. A black probe makes every reflective model black (power-ups, 6 Dec), so use the
    BO1 map's own baked cube when the dump has one; otherwise the stock-style black stub."""
    src = bo1_probe(dump) if dump else None
    if src:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        data = open(src, "rb").read()
        if data[84:88] == b"DXT1":
            # One probe for the whole map: BO1's sharp cube is a picture of one spot, which flat glass then
            # mirrored everywhere (6 Dec: "door reflections show the original map", green glass). Keep only
            # each face's average colour, dimmed, in the stock 4x4 layout.
            faces = [tuple(min(255, int(c * PROBE_SCALE)) for c in col) for col in _face_means(data)]
            _write_cube(path, faces)
            print(f"reflection probe: BO1 {os.path.basename(src)} face averages x{PROBE_SCALE}: {faces}")
            return
    size, mips = 4, 3
    header = bytearray(128)
    header[0:4] = b"DDS "
    flags = 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000 | 0x80000  # caps|height|width|pixelformat|mipmapcount|linearsize
    struct.pack_into("<IIIIIII", header, 4, 124, flags, size, size, 16, 1, mips)
    struct.pack_into("<II4s", header, 76, 32, 0x4, b"DXT5")  # pixel format: FOURCC
    struct.pack_into("<II", header, 108, 0x1000 | 0x8 | 0x400000, 0xFE00)  # texture|complex|mipmap, all 6 cube faces
    c = _rgb565(*rgb)
    block = bytes([255, 255, 0, 0, 0, 0, 0, 0]) + struct.pack("<HHI", c, c, 0)  # opaque alpha, one colour
    face = block * mips  # 4x4, 2x2, 1x1: one block each
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(bytes(header) + face * 6)
