"""Parse a BO1 (T5) sound bank (SndBank asset) out of a decompressed BO1 fastfile.

OAT can't dump BO1 sound banks, so this walks the bank in the zone stream following OAT's T5 zone
code (ZoneCode/Game/T5/XAssets/SndBank.txt and T5_Assets.h):
  SndBank -> name, alias lists[aliasCount] -> each list: name, aliases[count] (snd_alias_t, 84 bytes)
  -> each alias: name, subtitle, secondaryname, soundFile -> SoundFile -> LoadedSound (name, seek
  table, WMA data) or StreamedSound (filename, PrimedSound).
Pointers are -1 when the data follows inline, else a reference ((block << 29 | offset) + 1) to data
loaded earlier. A sound used by several aliases is inline only at its first use, so to name the others
this tracks where each SoundFile lands in the zone's virtual memory block (relative to the bank) and
solves for the bank's base offset from the references.

bank(zone) -> {alias name: [Alias(file, secondary, ...), ...]} (one entry per variant).
"""
import struct
from collections import namedtuple

Alias = namedtuple("Alias", "name file secondary flags vol_min vol_max dist_min dist_max limit_count")
Loaded = namedtuple("Loaded", "name frames rate channels fmt seek data")
INLINE = 0xFFFFFFFF
ALIAS_SIZE, LIST_SIZE, BANK_SIZE = 84, 20, 40


def snd_hash(name):
    """BO1/BO2 sound alias name hash (the id stored in alias lists)."""
    h = 5381
    for c in name.lower().encode("latin1"):
        h = ((h << 16) + (h << 6) - h + c) & 0xFFFFFFFF
    return h


class Walker:
    def __init__(self, z, pos):
        self.z, self.p, self.v = z, pos, 0  # stream position, virtual-block offset (relative)
        self.strings = {}  # relative virtual offset -> string (to resolve string references)

    def u32(self, n=1):
        vals = struct.unpack_from(f"<{n}I", self.z, self.p)
        return vals

    def struct(self, size, align=4):
        self.v = (self.v + align - 1) & ~(align - 1)
        at, vat = self.p, self.v
        self.p += size
        self.v += size
        return at, vat

    def string(self):
        end = self.z.index(b"\x00", self.p)
        s = self.z[self.p:end].decode("latin1")
        self.strings[self.v] = s
        self.v += end + 1 - self.p
        self.p = end + 1
        return s

    def physical(self, size):  # data in another block: stream only
        at = self.p
        self.p += size
        return at


def parse(z, bank_name="sth.all"):
    name_pos = z.index(bank_name.encode() + b"\x00")
    w = Walker(z, name_pos - BANK_SIZE)
    at, _ = w.struct(BANK_SIZE)
    (name_p, alias_count, alias_p, index_p, _, _, radverb_n, radverb_p, snap_n, snap_p) = struct.unpack_from("<10I", z, at)
    w.v = 0  # the bank root is in the temp block; everything below is virtual
    if name_p == INLINE:
        w.string()
    lists = []
    files = {}  # relative virtual offset of SoundFile -> ("loaded", Loaded) / ("streamed", filename)
    refs = []
    if alias_p == INLINE:
        at, _ = w.struct(LIST_SIZE * alias_count)
        heads = [struct.unpack_from("<5I", z, at + i * LIST_SIZE) for i in range(alias_count)]
        for (lname_p, list_id, head_p, count, _) in heads:
            lname = w.string() if lname_p == INLINE else (("ref", lname_p) if lname_p else None)
            aliases = []
            if head_p == INLINE:
                at, _ = w.struct(ALIAS_SIZE * count)
                recs = [z[at + i * ALIAS_SIZE:at + (i + 1) * ALIAS_SIZE] for i in range(count)]
                for rec in recs:
                    a_name_p, _, sub_p, sec_p, sf_p, flags = struct.unpack_from("<6I", rec, 0)
                    u16 = struct.unpack_from("<16H", rec, 36)
                    limit_count = rec[36 + 32 + 12]
                    a_name = w.string() if a_name_p == INLINE else None
                    if sub_p == INLINE:
                        w.string()
                    sec = w.string() if sec_p == INLINE else (None if sec_p == 0 else ("ref", sec_p))
                    if sf_p == INLINE:
                        key = read_soundfile(w, files)
                    elif sf_p == 0:
                        key = None
                    else:
                        key = ("ref", sf_p)
                        refs.append(sf_p)
                    aliases.append([a_name or lname, key, sec, flags, u16[4], u16[5], u16[10], u16[11], limit_count])
            lists.append((lname, list_id, aliases))
    # Solve the bank's virtual base: referenced SoundFiles must land on known inline SoundFiles.
    votes = {}
    offs = sorted(files)
    for r in refs[:200]:
        target = ((r - 1) & 0x1FFFFFFF)
        for o in offs:
            votes[target - o] = votes.get(target - o, 0) + 1
    base = max(votes, key=votes.get) if votes else 0
    out = {}

    def resolve(ref):
        return w.strings.get(((ref[1] - 1) & 0x1FFFFFFF) - base) if isinstance(ref, tuple) else ref

    by_id = {}
    for lname, list_id, aliases in lists:
        lname = resolve(lname)
        if lname is not None and snd_hash(lname) != list_id:
            lname = None  # name string lives outside the bank (e.g. in a weapon asset): id only
        key = lname if lname is not None else ("#id", list_id)
        for a in aliases:
            fkey = a[1]
            if fkey and fkey[0] == "ref":
                fkey = files.get(((fkey[1] - 1) & 0x1FFFFFFF) - base)
            sec = a[2]
            if isinstance(sec, tuple):
                sec = w.strings.get(((sec[1] - 1) & 0x1FFFFFFF) - base)
            out.setdefault(key, []).append(Alias(lname, fkey, sec, *a[3:]))
        by_id[list_id] = key
    resolved = sum(1 for v in out.values() for a in v if a.file)
    total = sum(len(v) for v in out.values())
    out = Bank(out, by_id)
    return out, {"base": base, "base_votes": votes.get(base, 0), "refs": len(refs), "resolved": resolved, "aliases": total}


class Bank(dict):
    """{alias name: [Alias...]}; get()/in also find lists whose name is only known by its hash."""
    def __init__(self, d, by_id):
        super().__init__(d)
        self.by_id = by_id

    def _key(self, name):
        if dict.__contains__(self, name):
            return name
        return self.by_id.get(snd_hash(name)) if isinstance(name, str) else None

    def __contains__(self, name):
        return self._key(name) is not None

    def __getitem__(self, name):
        return dict.__getitem__(self, self._key(name))

    def get(self, name, default=None):
        k = self._key(name)
        return dict.__getitem__(self, k) if k is not None else default


def read_soundfile(w, files):
    at, vat = w.struct(8)
    u_p, typ, exists = struct.unpack_from("<IBB", w.z, at)
    entry = None
    if typ == 1 and u_p == INLINE:  # LoadedSound
        at, _ = w.struct(60)
        vals = struct.unpack_from("<15I", w.z, at)
        name = w.string() if vals[0] == INLINE else None
        frames, rate, ch, fmt, seek_n, seek_p, size, data_p = vals[2], vals[3], vals[4], vals[8], vals[11], vals[12], vals[13], vals[14]
        seek = b""
        if seek_p == INLINE:
            sat, _ = w.struct(4 * seek_n)
            seek = w.z[sat:sat + 4 * seek_n]
        data = b""
        if data_p == INLINE:
            dat = w.physical(size)
            data = w.z[dat:dat + size]
        entry = ("loaded", Loaded(name, frames, rate, ch, fmt, seek, data))
    elif typ == 2 and u_p == INLINE:  # StreamedSound
        at, _ = w.struct(8)
        fn_p, prime_p = struct.unpack_from("<2I", w.z, at)
        fn = w.string() if fn_p == INLINE else None
        if prime_p == INLINE:
            pat, _ = w.struct(12)
            pn_p, buf_p, size = struct.unpack_from("<3I", w.z, pat)
            if pn_p == INLINE:
                w.string()
            if buf_p == INLINE:
                w.physical(size)
        entry = ("streamed", fn)
    elif u_p not in (INLINE, 0):
        entry = ("ref2", u_p)
    files[vat] = entry
    return entry


if __name__ == "__main__":
    import sys
    z = open(sys.argv[1], "rb").read()
    out, stats = parse(z)
    print(stats)
    for n in sys.argv[2:]:
        for a in out.get(n, []):
            f = a.file
            print(n, "->", (f[0], f[1].name if f and f[0] == "loaded" else f[1]) if f else None, "sec", a.secondary)
