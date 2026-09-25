"""Load a Husky OBJ export into flat lists grouped by material (game coords, Z up)."""
import pickle, os

def load(path):
    cache = path + ".pkl"
    if os.path.exists(cache) and os.path.getmtime(cache) > os.path.getmtime(path):
        return pickle.load(open(cache, "rb"))
    V, N, T = [], [], []
    groups = {}  # material -> list of (a,b,c) vertex indices (0-based; Husky uses same index for v/vt/vn)
    cur = None
    with open(path) as f:
        for line in f:
            c = line[:2]
            if c == "v ":
                p = line.split(); V.append((float(p[1]), float(p[2]), float(p[3])))
            elif c == "vn":
                p = line.split(); N.append((float(p[1]), float(p[2]), float(p[3])))
            elif c == "vt":
                p = line.split(); T.append((float(p[1]), float(p[2])))
            elif c == "f ":
                p = line.split()
                groups[cur].append(tuple(int(x.split("/")[0]) - 1 for x in p[1:4]))
            elif line.startswith("usemtl"):
                cur = line.split(None, 1)[1].strip(); groups.setdefault(cur, [])
    data = (V, N, T, groups)
    pickle.dump(data, open(cache, "wb"), protocol=4)
    return data
