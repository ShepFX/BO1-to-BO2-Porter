"""Read the loaded BO1 (Plutonium t5sp) clipMap_t from process memory and save it as JSON.

Layouts follow OpenAssetTools' T5_Assets.h (32-bit). Asset pool table address is the
same one Husky uses for retail BlackOps.exe, which Plutonium's t5sp hosts unchanged.
"""
import ctypes, ctypes.wintypes as wt, json, struct, subprocess, sys, itertools
import numpy as np

ASSET_POOLS = 0xB741B8
ASSET_CLIPMAP, ASSET_CLIPMAP_PVS = 11, 12

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]


def find_pid():
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "Get-CimInstance Win32_Process -Filter \"Name='plutonium-bootstrapper-win32.exe'\" | "
                          "ForEach-Object { \"$($_.ProcessId)|$($_.CommandLine)\" }"],
                         capture_output=True, text=True).stdout
    for line in out.splitlines():
        pid, _, cmd = line.partition("|")
        if " t5sp " in f" {cmd} ":
            return int(pid)
    sys.exit("BO1 zombies (Plutonium t5sp) is not running.")


class Mem:
    def __init__(self, pid):
        self.h = k32.OpenProcess(0x0010 | 0x0400, False, pid)
        if not self.h:
            sys.exit(f"OpenProcess failed: {ctypes.get_last_error()}")

    def read(self, addr, size):
        if size == 0:
            return b""
        buf = ctypes.create_string_buffer(size)
        n = ctypes.c_size_t()
        if not k32.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, size, ctypes.byref(n)) or n.value != size:
            raise OSError(f"read failed at 0x{addr:08X} ({size} bytes)")
        return buf.raw

    def u32(self, a): return struct.unpack("<I", self.read(a, 4))[0]
    def u16(self, a): return struct.unpack("<H", self.read(a, 2))[0]

    def cstr(self, a, n=128):
        return self.read(a, n).split(b"\0", 1)[0].decode("latin-1")


def brush_hull(mins, maxs, planes, eps=0.05):
    """Vertices of the convex region bounded by the axial box and the extra side planes."""
    P = [((-1, 0, 0), -mins[0]), ((1, 0, 0), maxs[0]),
         ((0, -1, 0), -mins[1]), ((0, 1, 0), maxs[1]),
         ((0, 0, -1), -mins[2]), ((0, 0, 1), maxs[2])] + planes
    N = np.array([p[0] for p in P], dtype=np.float64)
    D = np.array([p[1] for p in P], dtype=np.float64)
    pts = []
    for i, j, k in itertools.combinations(range(len(P)), 3):
        A = N[[i, j, k]]
        if abs(np.linalg.det(A)) < 1e-6:
            continue
        x = np.linalg.solve(A, D[[i, j, k]])
        if np.all(N @ x <= D + eps):
            pts.append(x)
    if not pts:
        return []
    pts = np.unique(np.round(np.array(pts), 3), axis=0)
    return pts.tolist()


def main(out_path):
    m = Mem(find_pid())
    cm = None
    for t in (ASSET_CLIPMAP_PVS, ASSET_CLIPMAP):
        p = m.u32(ASSET_POOLS + t * 4)
        if p and m.u32(p):
            name = m.cstr(m.u32(p))
            if name.endswith(".d3dbsp"):
                cm = p
                break
    if not cm:
        sys.exit("No clipMap loaded - load into the map first.")
    hdr = struct.unpack("<37I", m.read(cm, 148))
    name = m.cstr(hdr[0])
    f = dict(planeCount=hdr[2], planes=hdr[3], numMaterials=hdr[6], materials=hdr[7],
             numBrushSides=hdr[8], brushsides=hdr[9], leafbrushNodesCount=hdr[14], leafbrushNodes=hdr[15],
             vertCount=hdr[20], verts=hdr[21], triCount=hdr[26], triIndices=hdr[27],
             partitionCount=hdr[31], partitions=hdr[32], aabbTreeCount=hdr[33], aabbTrees=hdr[34],
             numSubModels=hdr[35], cmodels=hdr[36])
    numBrushes = m.u16(cm + 148)
    brushes_ptr = m.u32(cm + 152)
    print(f"clipMap {name}: brushes={numBrushes} sides={f['numBrushSides']} tris={f['triCount']} "
          f"verts={f['vertCount']} submodels={f['numSubModels']} materials={f['numMaterials']}")

    # Materials
    mats = []
    raw = m.read(f["materials"], f["numMaterials"] * 72)
    for i in range(f["numMaterials"]):
        nm, sfl, cfl = struct.unpack_from("<64sii", raw, i * 72)
        mats.append(dict(name=nm.split(b"\0", 1)[0].decode("latin-1"), surfaceFlags=sfl & 0xFFFFFFFF, contentFlags=cfl & 0xFFFFFFFF))

    # Planes (index by address for brush sides)
    praw = m.read(f["planes"], f["planeCount"] * 20)
    plane_at = {}
    for i in range(f["planeCount"]):
        nx, ny, nz, d = struct.unpack_from("<4f", praw, i * 20)
        plane_at[f["planes"] + i * 20] = ((nx, ny, nz), d)

    # Brush sides
    sraw = m.read(f["brushsides"], f["numBrushSides"] * 12)
    side_at = {}
    for i in range(f["numBrushSides"]):
        pp, cfl, sfl = struct.unpack_from("<Iii", sraw, i * 12)
        side_at[f["brushsides"] + i * 12] = (pp, cfl & 0xFFFFFFFF, sfl & 0xFFFFFFFF)

    # Leaf brush nodes -> brush indices per submodel
    lbn_base, lbn_count = f["leafbrushNodes"], f["leafbrushNodesCount"]
    lbn_raw = m.read(lbn_base, lbn_count * 20)

    def collect(node_idx, acc, depth=0):
        if node_idx < 0 or node_idx >= lbn_count or depth > 4096:
            return
        axis, cnt, contents = struct.unpack_from("<bxhi", lbn_raw, node_idx * 20)
        if cnt > 0:
            bp = struct.unpack_from("<I", lbn_raw, node_idx * 20 + 8)[0]
            acc.update(struct.unpack(f"<{cnt}H", m.read(bp, cnt * 2)))
        else:
            # Count <= 0 is a split node (negative = brushes in subtree). Children are stored as
            # offsets from this node; a zero offset marks an empty leaf.
            c0, c1 = struct.unpack_from("<HH", lbn_raw, node_idx * 20 + 16)
            for c in (c0, c1):
                if c:
                    collect(node_idx + c, acc, depth + 1)

    submodels = []
    craw = m.read(f["cmodels"], f["numSubModels"] * 72)
    for i in range(f["numSubModels"]):
        mins = struct.unpack_from("<3f", craw, i * 72)
        maxs = struct.unpack_from("<3f", craw, i * 72 + 12)
        leaf_brush_node = struct.unpack_from("<i", craw, i * 72 + 28 + 36)[0]
        first_aabb, aabb_count = struct.unpack_from("<HH", craw, i * 72 + 28)
        acc = set()
        if i > 0:
            collect(leaf_brush_node, acc)
        submodels.append(dict(index=i, mins=mins, maxs=maxs, brushes=sorted(acc),
                              firstCollAabb=first_aabb, collAabbCount=aabb_count))
    sub_brush = {b: s["index"] for s in submodels for b in s["brushes"]}

    # Brushes
    braw = m.read(brushes_ptr, numBrushes * 96)
    brushes = []
    for i in range(numBrushes):
        o = i * 96
        mins = struct.unpack_from("<3f", braw, o)
        contents = struct.unpack_from("<I", braw, o + 12)[0]
        maxs = struct.unpack_from("<3f", braw, o + 16)
        numsides, sides_ptr = struct.unpack_from("<II", braw, o + 28)
        axial_c = struct.unpack_from("<6i", braw, o + 36)
        axial_s = struct.unpack_from("<6i", braw, o + 60)
        planes, side_flags = [], []
        for s in range(numsides):
            pp, cfl, sfl = side_at[sides_ptr + s * 12]
            planes.append(plane_at[pp])
            side_flags.append((cfl, sfl))
        hull = brush_hull(mins, maxs, planes)
        sflags = [x & 0xFFFFFFFF for x in axial_s] + [s for _, s in side_flags]
        brushes.append(dict(index=i, submodel=sub_brush.get(i, 0), contents=contents,
                            surfaceFlags=max(set(sflags), key=sflags.count) if sflags else 0,
                            mins=mins, maxs=maxs, hull=hull))

    # Terrain triangles with material via aabb tree leaves -> partitions
    verts = np.frombuffer(m.read(f["verts"], f["vertCount"] * 12), dtype="<f4").reshape(-1, 3)
    tris = np.frombuffer(m.read(f["triIndices"], f["triCount"] * 6), dtype="<u2").reshape(-1, 3)
    parts = m.read(f["partitions"], f["partitionCount"] * 20)
    trees = m.read(f["aabbTrees"], f["aabbTreeCount"] * 32)
    tri_mat = np.full(len(tris), -1, dtype=np.int32)
    for t in range(f["aabbTreeCount"]):
        mat_idx, child_count = struct.unpack_from("<HH", trees, t * 32 + 12)
        if child_count == 0:
            pidx = struct.unpack_from("<i", trees, t * 32 + 28)[0]
            tc = struct.unpack_from("<B", parts, pidx * 20)[0]
            first = struct.unpack_from("<i", parts, pidx * 20 + 4)[0]
            tri_mat[first:first + tc] = mat_idx

    # Which submodel (brush model) owns each terrain triangle: walk each submodel leaf's
    # collision aabb range down to partitions. Their triangles are stored entity-local too.
    def tree_tris(t, out, depth=0):
        if depth > 64 or t >= f["aabbTreeCount"]:
            return
        child_count = struct.unpack_from("<H", trees, t * 32 + 14)[0]
        u = struct.unpack_from("<i", trees, t * 32 + 28)[0]
        if child_count == 0:
            tc = struct.unpack_from("<B", parts, u * 20)[0]
            first = struct.unpack_from("<i", parts, u * 20 + 4)[0]
            out.extend(range(first, first + tc))
        else:
            for c in range(u, u + child_count):
                tree_tris(c, out, depth + 1)

    tri_sub = np.zeros(len(tris), dtype=np.int32)
    for sm in submodels[1:]:
        owned = []
        for t in range(sm["firstCollAabb"], sm["firstCollAabb"] + sm["collAabbCount"]):
            tree_tris(t, owned)
        tri_sub[owned] = sm["index"]
    print(f"terrain tris owned by submodels: {int((tri_sub > 0).sum())}")

    out = dict(name=name, materials=mats, submodels=submodels, brushes=brushes,
               verts=verts.tolist(), tris=tris.tolist(), triMaterial=tri_mat.tolist(),
               triSubmodel=tri_sub.tolist())
    json.dump(out, open(out_path, "w"))
    world = sum(1 for b in brushes if b["submodel"] == 0)
    empty = sum(1 for b in brushes if not b["hull"])
    print(f"saved {out_path}: world brushes={world}, submodel brushes={len(brushes) - world}, "
          f"brushes without hull={empty}, tris with material={int((tri_mat >= 0).sum())}/{len(tris)}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "kino_clipmap.json")
