"""Minimal glTF 2.0 binary (.glb) writer for the OAT BSP compiler."""
import json, struct
import numpy as np

# Game space is Z-up; the BSP compiler converts glTF (Y-up) back with (x, -z, y).
def to_gltf(p):
    p = np.asarray(p, dtype=np.float32)
    return np.stack([p[..., 0], p[..., 2], -p[..., 1]], axis=-1)


class GlbWriter:
    def __init__(self):
        self.bin = bytearray()
        self.buffer_views, self.accessors, self.meshes = [], [], []
        self.nodes, self.materials, self.material_index = [], [], {}
        self.lights = []

    def light(self, type_, color, extras=None):
        """KHR_lights_punctual light; returns its index for node(light=...)."""
        l = {"type": type_, "color": [float(c) for c in color]}
        if extras:
            l["extras"] = extras
        self.lights.append(l)
        return len(self.lights) - 1

    def _view(self, data, target=None):
        while len(self.bin) % 4:
            self.bin += b"\0"
        off = len(self.bin)
        self.bin += data
        bv = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target:
            bv["target"] = target
        self.buffer_views.append(bv)
        return len(self.buffer_views) - 1

    def _accessor(self, arr, type_, comp, target, minmax=False):
        arr = np.ascontiguousarray(arr)
        acc = {"bufferView": self._view(arr.tobytes(), target), "componentType": comp,
               "count": int(arr.shape[0]), "type": type_}
        if minmax:
            acc["min"] = arr.min(axis=0).tolist()
            acc["max"] = arr.max(axis=0).tolist()
        self.accessors.append(acc)
        return len(self.accessors) - 1

    def material(self, key, name, extras=None):
        if key in self.material_index:
            return self.material_index[key]
        m = {"name": name, "doubleSided": True,
             "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0, "roughnessFactor": 0.5}}
        if extras:
            m["extras"] = extras
        self.materials.append(m)
        self.material_index[key] = len(self.materials) - 1
        return self.material_index[key]

    def mesh(self, positions, normals, indices, material, uvs=None, colors=None):
        """positions/normals already in glTF space; indices shape (n,3); colors (n,4) floats 0..1."""
        attrs = {"POSITION": self._accessor(np.asarray(positions, np.float32), "VEC3", 5126, 34962, True),
                 "NORMAL": self._accessor(np.asarray(normals, np.float32), "VEC3", 5126, 34962)}
        if uvs is not None:
            attrs["TEXCOORD_0"] = self._accessor(np.asarray(uvs, np.float32), "VEC2", 5126, 34962)
        if colors is not None:
            attrs["COLOR_0"] = self._accessor(np.asarray(colors, np.float32), "VEC4", 5126, 34962)
        idx = np.asarray(indices, dtype=np.uint32).reshape(-1)
        comp = 5123 if idx.max(initial=0) < 65536 else 5125
        idx = idx.astype(np.uint16 if comp == 5123 else np.uint32)
        prim = {"attributes": attrs, "indices": self._accessor(idx, "SCALAR", comp, 34963), "material": material}
        self.meshes.append({"primitives": [prim]})
        return len(self.meshes) - 1

    def node(self, name, extras=None, mesh=None, translation=None, matrix=None, children=None, light=None):
        n = {"name": name}
        if light is not None:
            n["extensions"] = {"KHR_lights_punctual": {"light": light}}
        if extras:
            n["extras"] = extras
        if mesh is not None:
            n["mesh"] = mesh
        if matrix is not None:
            n["matrix"] = [float(x) for x in matrix]
        elif translation is not None:
            n["translation"] = [float(x) for x in translation]
        if children:
            n["children"] = children
        self.nodes.append(n)
        return len(self.nodes) - 1

    def save(self, path, root_children):
        root = self.node("Scene Collection", children=root_children)
        doc = {"asset": {"version": "2.0", "generator": "kino-port"}, "scene": 0,
               "scenes": [{"nodes": [root]}], "nodes": self.nodes, "meshes": self.meshes,
               "materials": self.materials, "accessors": self.accessors,
               "bufferViews": self.buffer_views, "buffers": [{"byteLength": len(self.bin)}]}
        if self.lights:
            doc["extensionsUsed"] = ["KHR_lights_punctual"]
            doc["extensions"] = {"KHR_lights_punctual": {"lights": self.lights}}
        js = json.dumps(doc, separators=(",", ":")).encode()
        js += b" " * (-len(js) % 4)
        binp = bytes(self.bin) + b"\0" * (-len(self.bin) % 4)
        total = 12 + 8 + len(js) + 8 + len(binp)
        with open(path, "wb") as f:
            f.write(struct.pack("<III", 0x46546C67, 2, total))
            f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
            f.write(struct.pack("<II", len(binp), 0x004E4942) + binp)


def yaw_matrix(origin_game, yaw_deg):
    """Column-major glTF matrix whose +Y axis points along the game-space yaw (for spawns)."""
    c, s = np.cos(np.radians(yaw_deg)), np.sin(np.radians(yaw_deg))
    a = np.array([0.0, 1.0, 0.0])
    f = np.array([c, 0.0, -s])          # game forward (c, s, 0) in glTF space
    b = np.cross(a, f)
    t = to_gltf(origin_game)
    return list(a) + [0] + list(f) + [0] + list(b) + [0] + list(t) + [1]
