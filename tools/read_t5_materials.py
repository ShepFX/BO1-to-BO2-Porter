"""Read the real material of every BO1 GfxWorld surface (technique + texture table).

BO1 merges world surfaces and their decals into layered materials; Husky's OBJ labels those by
a decal's name, so floors and walls end up grouped under e.g. decal_darkstain_02. This dumps,
per surface, an index into a list of materials read straight from memory:
  {name, techniqueSet, textures: [{name, semantic, image}]}
Texture names are recovered from nameStart/nameEnd ('colorMap' = c..p, 'colorMap1' = c..1).
Offsets: T5 Material (OAT T5_Assets.h, 32-bit, drawSurf is 8-byte aligned).
"""
import json, struct, sys
import read_t5_clipmap as rc

ASSET_GFXWORLD = 17
SURFACE_SIZE = 0x50
MAT_TECHSET, MAT_TEXCOUNT, MAT_TEXTABLE, MAT_STATEBITS = 176, 170, 180, 188
IMAGE_NAME = 44
SEMANTICS = {2: "colorMap", 5: "normalMap", 8: "specularMap"}


def main(out_path):
    m = rc.Mem(rc.find_pid())
    gw = m.u32(rc.ASSET_POOLS + ASSET_GFXWORLD * 4)
    hdr = m.read(gw, 0x3A8)
    surface_count = struct.unpack_from("<I", hdr, 0x10)[0]
    surfaces_ptr = struct.unpack_from("<I", hdr, 0x39C)[0]
    raw = m.read(surfaces_ptr, surface_count * SURFACE_SIZE)

    materials, index_of, surf_mat = [], {}, []
    for i in range(surface_count):
        mp = struct.unpack_from("<I", raw, i * SURFACE_SIZE + 0x30)[0]
        if mp not in index_of:
            mraw = m.read(mp, 192)
            name = m.cstr(struct.unpack_from("<I", mraw, 0)[0])
            techset = m.cstr(m.u32(struct.unpack_from("<I", mraw, MAT_TECHSET)[0]))
            count = mraw[MAT_TEXCOUNT]
            table = struct.unpack_from("<I", mraw, MAT_TEXTABLE)[0]
            textures = []
            if count and table:
                traw = m.read(table, count * 16)
                for t in range(count):
                    name_hash, start, end, sampler, semantic = struct.unpack_from("<IccBB", traw, t * 16)
                    img = struct.unpack_from("<I", traw, t * 16 + 12)[0]
                    img_name = m.cstr(m.u32(img + IMAGE_NAME)) if img else ""
                    textures.append({"start": start.decode("latin-1"), "end": end.decode("latin-1"),
                                     "semantic": semantic, "image": img_name})
            index_of[mp] = len(materials)
            materials.append({"name": name, "techniqueSet": techset, "textures": textures})
        surf_mat.append(index_of[mp])

    json.dump({"materials": materials, "surfaceMaterial": surf_mat}, open(out_path, "w"), indent=0)
    layered = sum(1 for mt in materials if any(t["end"].isdigit() for t in mt["textures"]))
    print(f"{surface_count} surfaces, {len(materials)} distinct materials ({layered} layered)")
    for mt in materials[:3]:
        print("  e.g.", mt["name"], mt["techniqueSet"], [(t["start"] + ".." + t["end"], t["semantic"], t["image"]) for t in mt["textures"]])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "kino_surface_materials.json")
