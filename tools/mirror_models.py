"""Mirror the converted Kino prop models (model_export/*.glb) for the mirrored build.

The mirrored map places entity/model nodes with the side axis reflected (mirror_glb.py, F = D),
so a model whose own data is reflected across that same axis lands as an exact mirror image:
props that sit on or against mirrored geometry (box piles on planks, torn doors in frames) line up.

In a model glb the side axis is glTF z (glTF x = model forward, y = up, z = -model Y), so:
  - POSITION / NORMAL z negated, triangle winding reversed;
  - every node transform and skin inverse-bind matrix conjugated by Dz (for TRS nodes: translation
    z negated, rotation quaternion (x, y, z, w) -> (-x, -y, z, w)), which keeps skinned models
    consistent with their mirrored bind pose.
Models with writing on them (TEXT_MODELS) are left alone so they stay readable.

usage: mirror_models.py <model_export dir>   (edits the files in place; build_mirror.sh restores them)
"""
import glob, os, re, sys
import numpy as np
from mirror_glb import read_glb, write_glb, read_acc

TEXT_MODELS = re.compile(r"chalkboard|nameplate", re.I)
DZ = np.diag([1.0, 1.0, -1.0, 1.0])


def mirror_model(doc, binary):
    done = set()
    for mesh in doc.get("meshes", []):
        for prim in mesh["primitives"]:
            for key in ("POSITION", "NORMAL"):
                idx = prim["attributes"].get(key)
                if idx is None or idx in done:
                    continue
                done.add(idx)
                arr, write = read_acc(doc, binary, idx)
                arr[:, 2] *= -1
                write(arr)
                a = doc["accessors"][idx]
                if "min" in a:
                    a["min"][2], a["max"][2] = -a["max"][2], -a["min"][2]
            idx = prim.get("indices")
            if idx is not None and idx not in done:
                done.add(idx)
                arr, write = read_acc(doc, binary, idx)
                tri = arr.reshape(-1, 3)
                tri[:, [1, 2]] = tri[:, [2, 1]]
                write(tri)
    for skin in doc.get("skins", []):
        idx = skin.get("inverseBindMatrices")
        if idx is None or idx in done:
            continue
        done.add(idx)
        arr, write = read_acc(doc, binary, idx)    # (n, 16) column-major
        m = arr.reshape(-1, 4, 4)                  # [col][row]
        m = m * DZ.diagonal()[None, :, None] * DZ.diagonal()[None, None, :]
        write(m.reshape(-1, 16))
    for node in doc["nodes"]:
        if "matrix" in node:
            m = np.array(node["matrix"], float).reshape(4, 4)
            m = m * DZ.diagonal()[:, None] * DZ.diagonal()[None, :]
            node["matrix"] = [float(x) for x in m.reshape(-1)]
        if "translation" in node:
            node["translation"][2] = -node["translation"][2]
        if "rotation" in node:
            x, y, z, w = node["rotation"]
            node["rotation"] = [-x, -y, z, w]


def main(folder):
    n = skipped = 0
    for path in sorted(glob.glob(os.path.join(folder, "*.glb"))):
        if TEXT_MODELS.search(os.path.basename(path)):
            skipped += 1
            continue
        doc, binary = read_glb(path)
        mirror_model(doc, binary)
        write_glb(path, doc, binary)
        n += 1
    print(f"mirrored {n} model files, left {skipped} with text")


if __name__ == "__main__":
    main(sys.argv[1])
