"""Save the loaded BO1 map's GfxWorld vertex buffer (44 bytes per vertex; lightmap UV at 28..35)."""
import struct, sys
import mapcfg as C
import read_t5_clipmap as rc

m = rc.Mem(rc.find_pid())
gw = m.u32(rc.ASSET_POOLS + 17 * 4)
hdr = m.read(gw, 0x220)
count, ptr = struct.unpack_from("<II", hdr, 0x1F4)
open(sys.argv[1] if len(sys.argv) > 1 else C.ex("kino_gfx_vertices.bin"), "wb").write(m.read(ptr, count * 44))
print(f"{m.cstr(m.u32(gw))}: {count} vertices")
