"""Minimal GLB reader: triangle positions of every mesh primitive (node transforms ignored; OAT's
model_export GLBs put the mesh at the root). Returns (n,3,3) float array in the file's glTF axes."""
import json
import struct

import numpy as np

_CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def triangles(path):
    raw = open(path, "rb").read()
    jlen = struct.unpack("<I", raw[12:16])[0]
    js = json.loads(raw[20:20 + jlen])
    bin_ = raw[20 + jlen + 8:]

    def acc(i):
        a = js["accessors"][i]
        bv = js["bufferViews"][a["bufferView"]]
        off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        n, dt = _NC[a["type"]], _CT[a["componentType"]]
        stride = bv.get("byteStride", 0)
        if stride and stride != n * np.dtype(dt).itemsize:
            rows = np.frombuffer(bin_, np.uint8, a["count"] * stride, off).reshape(a["count"], stride)
            return rows[:, :n * np.dtype(dt).itemsize].copy().view(dt).reshape(a["count"], n)
        return np.frombuffer(bin_, dt, a["count"] * n, off).reshape(a["count"], n)

    out = []
    for m in js.get("meshes", []):
        for p in m["primitives"]:
            P = acc(p["attributes"]["POSITION"]).astype(np.float64)
            I = acc(p["indices"]).reshape(-1) if "indices" in p else np.arange(len(P))
            out.append(P[I.reshape(-1, 3)])
    return np.concatenate(out) if out else np.zeros((0, 3, 3))
