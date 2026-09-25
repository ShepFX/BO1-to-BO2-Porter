"""Decode BO1 (T5 PC) IWD 'wav' (custom header + MS ADPCM payload) to PCM RIFF wav.
Usage: python bo1snd.py in.wav out.wav [blockalign]"""
import struct, sys

COEF = [(256, 0), (512, -256), (0, 0), (192, 64), (240, 0), (460, -208), (392, -232)]
ADAPT = [230, 230, 230, 230, 307, 409, 512, 614, 768, 614, 512, 409, 307, 230, 230, 230]


def clamp(v):
    return -32768 if v < -32768 else (32767 if v > 32767 else v)


def decode_block(blk, ch):
    pred = list(blk[0:ch])
    o = ch
    delta = [struct.unpack_from("<h", blk, o + 2 * c)[0] for c in range(ch)]; o += 2 * ch
    s1 = [struct.unpack_from("<h", blk, o + 2 * c)[0] for c in range(ch)]; o += 2 * ch
    s2 = [struct.unpack_from("<h", blk, o + 2 * c)[0] for c in range(ch)]; o += 2 * ch
    out = []
    for c in range(ch):
        if pred[c] > 6:
            raise ValueError("bad predictor %d" % pred[c])
    # first two samples per channel (sample2 first)
    out.append(tuple(s2)); out.append(tuple(s1))
    c1 = [COEF[p][0] for p in pred]; c2 = [COEF[p][1] for p in pred]
    nib = []
    for byte in blk[o:]:
        nib.append(byte >> 4); nib.append(byte & 15)
    frame = []
    for i, n in enumerate(nib):
        c = i % ch
        sn = n - 16 if n & 8 else n
        p = (s1[c] * c1[c] + s2[c] * c2[c]) >> 8
        v = clamp(p + sn * delta[c])
        s2[c] = s1[c]; s1[c] = v
        delta[c] = max(16, (ADAPT[n] * delta[c]) >> 8)
        frame.append(v)
        if len(frame) == ch:
            out.append(tuple(frame)); frame = []
    return out


def load(path):
    b = open(path, "rb").read()
    hdr = struct.unpack_from("<9I", b, 0)
    ver, samples, rate, ch, off = hdr[:5]
    return hdr, b[off:off + struct.unpack_from("<I", b, 0x30)[0]]


def convert(src, dst, B=None):
    hdr, p = load(src)
    ver, samples, rate, ch = hdr[:4]
    if B is None:
        B = 262 * ch  # verified: stereo 524, mono 262
    frames = []
    for k in range(0, len(p) - B + 1, B):
        frames.extend(decode_block(p[k:k + B], ch))
    data = b"".join(struct.pack("<%dh" % ch, *f) for f in frames)
    with open(dst, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE")
        f.write(b"fmt " + struct.pack("<IHHIIHH", 16, 1, ch, rate, rate * ch * 2, ch * 2, 16))
        f.write(b"data" + struct.pack("<I", len(data)) + data)
    return hdr, len(frames), frames


if __name__ == "__main__":
    B = int(sys.argv[3]) if len(sys.argv) > 3 else None
    hdr, n, fr = convert(sys.argv[1], sys.argv[2], B)
    print(hdr, "frames", n, "dur %.2fs" % (n / hdr[2]))
