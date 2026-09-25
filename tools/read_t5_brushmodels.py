"""Read BO1's GfxWorld brush models (doors, debris, exploder chunks...) and its surface table.

Husky exports every GfxWorld surface into one OBJ, in vertex order, but it doesn't say which
surfaces belong to brush models. This dumps, from the running game:
  models:   [{index, mins, maxs, surfaceCount, startSurfIndex}]   (index 0 = world)
  surfaces: [{vertexIndex, vertexCount, faceIndex, faceCount, material}]
Offsets follow Husky's BO1 GfxMap/GfxSurface layout and OAT's T5 GfxBrushModel.
"""
import json, struct, sys
import read_t5_clipmap as rc

ASSET_GFXWORLD = 17
SURFACE_SIZE = 0x50
BRUSHMODEL_SIZE = 60


def main(out_path):
    m = rc.Mem(rc.find_pid())
    gw = m.u32(rc.ASSET_POOLS + ASSET_GFXWORLD * 4)
    name = m.cstr(m.u32(gw))
    hdr = m.read(gw, 0x3A8)
    surface_count = struct.unpack_from("<I", hdr, 0x10)[0]
    static_surface_count = struct.unpack_from("<I", hdr, 0x34C)[0]
    surfaces_ptr = struct.unpack_from("<I", hdr, 0x39C)[0]
    print(f"{name}: surfaces={surface_count} static={static_surface_count}")

    # Find modelCount/models: an int in a plausible range followed by a pointer to brush models
    # whose surface ranges fit inside the surface table.
    models = None
    for off in range(0x100, 0x344, 4):
        count, ptr = struct.unpack_from("<II", hdr, off)
        if not (2 <= count <= 4096 and 0x10000 < ptr < 0x7FFFFFFF):
            continue
        try:
            raw = m.read(ptr, count * BRUSHMODEL_SIZE)
        except OSError:
            continue
        cand, ok = [], True
        for i in range(count):
            vals = struct.unpack_from("<7f6fII", raw, i * BRUSHMODEL_SIZE)
            mins, maxs, sc, start = vals[7:10], vals[10:13], vals[13], vals[14]
            if sc == 0:
                start = 0  # collision/trigger-only models have no surfaces (start is -1)
            if start + sc > surface_count or any(abs(x) > 1e6 for x in mins + maxs):
                ok = False
                break
            cand.append({"index": i, "mins": mins, "maxs": maxs, "surfaceCount": sc, "startSurfIndex": start})
        if ok and cand[0]["startSurfIndex"] == 0:
            models = cand
            print(f"models found at +0x{off:X}: {count}")
            break
    if models is None:
        sys.exit("could not locate the brush model table")

    raw = m.read(surfaces_ptr, surface_count * SURFACE_SIZE)
    mat_names, surfaces = {}, []
    for i in range(surface_count):
        vi, vc, fc, fi = struct.unpack_from("<IHHI", raw, i * SURFACE_SIZE + 0x1C)
        mp = struct.unpack_from("<I", raw, i * SURFACE_SIZE + 0x30)[0]
        if mp not in mat_names:
            mat_names[mp] = m.cstr(m.u32(mp)) if mp else ""
        surfaces.append({"vertexIndex": vi, "vertexCount": vc, "faceIndex": fi, "faceCount": fc,
                         "material": mat_names[mp]})
    json.dump({"name": name, "staticSurfaceCount": static_surface_count, "models": models, "surfaces": surfaces},
              open(out_path, "w"))
    in_models = sum(md["surfaceCount"] for md in models[1:])
    print(f"saved {out_path}: {len(models) - 1} brush models using {in_models} surfaces")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "kino_brushmodels.json")
