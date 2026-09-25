"""Mirror a built map glb left-to-right (game X -> -X) for the mirrored build of Kino.

Applied to the finished map_gfx.glb / map_col.glb, so every builder stays unaware of it:
  - mesh POSITION and NORMAL x are negated and triangle winding reversed (a reflection flips
    faces inside out otherwise);
  - every node's world transform W becomes S*W*F, F being a reflection of the node's own frame:
      mesh / light / group nodes: F = S, so mirrored vertex data lands exactly mirrored;
      entity / model nodes (extras, no mesh): F = D (reflect the local side axis, column 2 in both
      prop_matrix and yaw_matrix): yaw -> 180 - yaw, upright. With the model data itself mirrored
      across that axis (mirror_models.py) a prop lands as an exact mirror image;
      stock models that work along their side axis (keeps_side) use F = S instead (yaw -> -yaw).
    In local terms a node's matrix M becomes F_parent * M * F_node (scene root parent: S);
  - door swing (script_angles) is reversed: yaw and roll negate under the reflection;
  - surfaces carrying writing/pictures (FLIP_TEXT) get their texture flipped back so posters,
    signs, chalk outlines and the flag read the right way round. Each connected piece is flipped
    across its own U range, which keeps atlas textures (several posters in one image) on the right
    poster.
glTF x is game x (glb.to_gltf maps (x, y, z) -> (x, z, -y)), so S negates glTF x as well.

usage: mirror_glb.py in.glb out.glb
"""
import json, re, struct, sys
import numpy as np

FLIP_TEXT = re.compile(r"chalk|poster|sign|scrawl|flag|wishing", re.I)

S = np.array([-1.0, 1.0, 1.0, 1.0])   # world reflection (glTF x)
D = np.array([1.0, 1.0, -1.0, 1.0])    # entity/model local side-axis reflection


def read_glb(path):
    b = open(path, "rb").read()
    jlen = struct.unpack("<I", b[12:16])[0]
    doc = json.loads(b[20:20 + jlen])
    blen = struct.unpack("<I", b[20 + jlen:24 + jlen])[0]
    return doc, bytearray(b[28 + jlen:28 + jlen + blen])


def write_glb(path, doc, binary):
    js = json.dumps(doc, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    binary = bytes(binary) + b"\0" * (-len(binary) % 4)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(binary)))
        f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        f.write(struct.pack("<II", len(binary), 0x004E4942) + binary)


DTYPE = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def view(doc, binary, idx):
    """Accessor data as an (count, ncomp) array plus the offset it came from (tightly packed only)."""
    a = doc["accessors"][idx]
    bv = doc["bufferViews"][a["bufferView"]]
    dt = np.dtype(DTYPE[a["componentType"]])
    n = NCOMP[a["type"]]
    off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    assert bv.get("byteStride", dt.itemsize * n) == dt.itemsize * n, "interleaved buffers not supported"
    arr = np.frombuffer(binary, dt, a["count"] * n, off).reshape(a["count"], n).copy()
    return arr, off


def read_acc(doc, binary, idx):
    """Accessor data (count, ncomp), interleaved or not, plus a function that writes it back."""
    a = doc["accessors"][idx]
    bv = doc["bufferViews"][a["bufferView"]]
    dt = np.dtype(DTYPE[a["componentType"]])
    n = NCOMP[a["type"]]
    off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = bv.get("byteStride", dt.itemsize * n)
    rows = [np.frombuffer(binary, dt, n, off + i * stride) for i in range(a["count"])] if stride != dt.itemsize * n else None
    arr = np.array(rows) if rows is not None else np.frombuffer(binary, dt, a["count"] * n, off).reshape(-1, n).copy()

    def write(new):
        new = np.asarray(new, dt).reshape(-1, n)
        if stride == dt.itemsize * n:
            binary[off:off + new.nbytes] = new.tobytes()
        else:
            for i in range(len(new)):
                o = off + i * stride
                binary[o:o + dt.itemsize * n] = new[i].tobytes()
    return arr, write


def keeps_side(ex):
    """Stock BO2 models that work along their side axis (perk machine fronts, the box's use trigger,
    wall-buy guns lying against the wall) keep that axis mirrored instead: F = S, yaw -> -yaw.
    Everything else (barriers, climb nodes, spawns, structs) keeps its forward axis: F = D."""
    return (ex.get("targetname") in ("zm_perk_machine", "treasure_chest_use")
            or ex.get("classname") == "zbarrier_zmcore_MagicBox"
            or str(ex.get("model", "")).startswith("t6_wpn_"))


def flip_u_per_piece(doc, binary, uv_idx, indices):
    """u -> umin + umax - u within each connected piece (vertices joined by triangles)."""
    uv, off = view(doc, binary, uv_idx)
    parent = np.arange(len(uv))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for t in indices.reshape(-1, 3):
        r = [find(int(v)) for v in t]
        for x in r[1:]:
            parent[x] = r[0]
    roots = np.array([find(i) for i in range(len(uv))])
    for r in np.unique(roots):
        sel = roots == r
        u = uv[sel, 0]
        uv[sel, 0] = u.min() + u.max() - u
    binary[off:off + uv.nbytes] = uv.tobytes()


def mirror(doc, binary):
    done = set()
    for mesh in doc.get("meshes", []):
        for prim in mesh["primitives"]:
            for key in ("POSITION", "NORMAL"):
                idx = prim["attributes"].get(key)
                if idx is None or idx in done:
                    continue
                done.add(idx)
                arr, off = view(doc, binary, idx)
                arr[:, 0] *= -1
                binary[off:off + arr.nbytes] = arr.tobytes()
                a = doc["accessors"][idx]
                if "min" in a:
                    a["min"][0], a["max"][0] = -a["max"][0], -a["min"][0]
            mat = doc["materials"][prim["material"]]["name"] if "material" in prim else ""
            uv = prim["attributes"].get("TEXCOORD_0")
            if FLIP_TEXT.search(mat) and uv is not None and uv not in done and prim.get("indices") is not None:
                done.add(uv)
                flip_u_per_piece(doc, binary, uv, view(doc, binary, prim["indices"])[0].reshape(-1))
            idx = prim.get("indices")
            if idx is not None and idx not in done:
                done.add(idx)
                arr, off = view(doc, binary, idx)
                tri = arr.reshape(-1, 3)
                tri[:, [1, 2]] = tri[:, [2, 1]]
                binary[off:off + tri.nbytes] = tri.tobytes()
    nodes = doc["nodes"]
    frame = [S if ("mesh" in n or "extensions" in n or not n.get("extras") or keeps_side(n["extras"])) else D
             for n in nodes]
    parent_frame = [S] * len(nodes)
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            parent_frame[c] = frame[i]
    for i, node in enumerate(nodes):
        assert "rotation" not in node and "scale" not in node, "TRS nodes not supported"
        m = np.identity(4)
        if "matrix" in node:
            m = np.array(node["matrix"], float).reshape(4, 4).T      # glTF is column-major
        elif "translation" in node:
            m[:3, 3] = node["translation"]
        m = np.diag(parent_frame[i]) @ m @ np.diag(frame[i])
        node.pop("translation", None)
        if not np.allclose(m, np.identity(4)):
            node["matrix"] = [float(x) for x in m.T.reshape(-1)]
        else:
            node.pop("matrix", None)
    for node in nodes:
        ex = node.get("extras")
        if ex and "script_angles" in ex:
            p, y, r = (float(v) for v in ex["script_angles"].split())
            ex["script_angles"] = f"{p:g} {-y:g} {-r:g}"


def main(src, dst):
    doc, binary = read_glb(src)
    mirror(doc, binary)
    write_glb(dst, doc, binary)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
