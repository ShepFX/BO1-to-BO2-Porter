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
        with open(src, "rb") as f, open(path, "wb") as o:
            o.write(f.read())
        print(f"reflection probe: BO1 {os.path.basename(src)}")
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
