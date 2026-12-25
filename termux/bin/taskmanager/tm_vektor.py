"""Renders Android VectorDrawables (vector icons) to Pillow images."""
import math, re, struct
from PIL import Image, ImageChops, ImageDraw

VW, VH, ISI, JALUR, GARIS, TEBAL, ALFA, ATURAN = (0x01010402, 0x01010403, 0x01010404, 0x01010405, 0x01010406, 0x01010407,
                                                 0x010104cc, 0x0101051e)
PUTAR, PX, PY, SX, SY, TX, TY = 0x01010326, 0x010101b5, 0x010101b6, 0x01010324, 0x01010325, 0x0101045a, 0x0101045b


def angka(v, bawaan=0.0):
    """Attribute value -> float (float, integer, dimension or fraction)."""
    if not v:
        return bawaan
    t, d = v[0], v[1]
    if t == 4:
        return struct.unpack("<f", struct.pack("<I", d))[0]
    if t in (5, 6):
        m = (d >> 8) - (1 << 24 if d & 0x80000000 else 0)
        return m * (1.0, 1 / 128, 1 / 32768, 1 / 8388608)[(d >> 4) & 3]
    if t in (0x10, 0x11):
        return float(d - (1 << 32) if d & 0x80000000 else d)
    try:
        return float(v[2])
    except ValueError:
        return bawaan


def _kali(m, n):
    a, b, c, d, e, f = m
    g, h, i, j, k, l = n
    return a * g + c * h, b * g + d * h, a * i + c * j, b * i + d * j, a * k + c * l + e, b * k + d * l + f


def _busur(x0, y0, rx, ry, phi, besar, searah, x, y):
    """SVG elliptical arc -> points."""
    if not rx or not ry or (x0 == x and y0 == y):
        return [(x, y)]
    rx, ry, p = abs(rx), abs(ry), math.radians(phi)
    c, s = math.cos(p), math.sin(p)
    dx, dy = (x0 - x) / 2, (y0 - y) / 2
    a, b = c * dx + s * dy, -s * dx + c * dy
    k = a * a / rx / rx + b * b / ry / ry
    if k > 1:
        rx, ry = rx * math.sqrt(k), ry * math.sqrt(k)
    n = max(0.0, rx * rx * ry * ry - rx * rx * b * b - ry * ry * a * a)
    q = (-1 if bool(besar) == bool(searah) else 1) * math.sqrt(n / (rx * rx * b * b + ry * ry * a * a or 1e-9))
    u, v = q * rx * b / ry, -q * ry * a / rx
    cx, cy = c * u - s * v + (x0 + x) / 2, s * u + c * v + (y0 + y) / 2
    t1 = math.atan2((b - v) / ry, (a - u) / rx)
    dt = math.atan2((-b - v) / ry, (-a - u) / rx) - t1
    if searah and dt < 0:
        dt += 2 * math.pi
    elif not searah and dt > 0:
        dt -= 2 * math.pi
    m = max(2, math.ceil(abs(dt) / 0.2))
    return [(cx + rx * math.cos(t) * c - ry * math.sin(t) * s, cy + rx * math.cos(t) * s + ry * math.sin(t) * c)
            for t in (t1 + dt * i / m for i in range(1, m + 1))]


def _lengkung(p, *q, n=10):
    r = []
    for i in range(1, n + 1):
        t = i / n
        o = 1 - t
        w = (o * o, 2 * o * t, t * t) if len(q) == 2 else (o ** 3, 3 * o * o * t, 3 * o * t * t, t ** 3)
        r.append((sum(a * z[0] for a, z in zip(w, (p, *q))), sum(a * z[1] for a, z in zip(w, (p, *q)))))
    return r


def jalur(s):
    """pathData -> [(points, closed)]"""
    hasil, kini = [], []
    x = y = ax = ay = 0.0
    kx = ky = None                                        # last control point, for S and T
    lama = ""
    for op, isi in re.findall(r"([MmLlHhVvCcSsQqTtAaZz])([^MmLlHhVvCcSsQqTtAaZz]*)", s):
        P = op.upper()
        if P == "A":                                      # arc flags may stick together without spaces: "0 01.5"
            v = []
            for m in re.finditer(r"[\s,]*([-+]?[\d.]+(?:e[-+]?\d+)?)[\s,]*([-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?)[\s,]*([-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?)"
                                 r"[\s,]*([01])[\s,]*([01])[\s,]*([-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?)[\s,]*([-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?)", isi, re.I):
                v += [float(z) for z in m.groups()]
        else:
            v = [float(z) for z in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", isi)]
        if P == "Z":
            if kini:
                hasil.append((kini, True))
            kini, x, y, lama = [(ax, ay)], ax, ay, "Z"
            continue
        n = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7}[P]
        rel = op.islower()
        for i in range(0, len(v) - n + 1, n):
            a = v[i:i + n]
            if P == "A":
                ex, ey = a[5] + (x if rel else 0), a[6] + (y if rel else 0)
                kini += _busur(x, y, a[0], a[1], a[2], a[3], a[4], ex, ey)
                x, y = ex, ey
            elif P in "HV":
                x, y = (a[0] + (x if rel else 0), y) if P == "H" else (x, a[0] + (y if rel else 0))
                kini.append((x, y))
            else:
                t = [(a[j] + (x if rel else 0), a[j + 1] + (y if rel else 0)) for j in range(0, n, 2)]
                if P == "M" and i == 0:
                    if len(kini) > 1:
                        hasil.append((kini, False))
                    ax, ay = t[0]
                    kini = [t[0]]
                elif P in "ML":
                    kini.append(t[0])
                else:
                    if P in "ST":
                        serupa = lama in ("CS" if P == "S" else "QT") and kx is not None
                        t.insert(0, (2 * x - kx, 2 * y - ky) if serupa else (x, y))
                    kini += _lengkung((x, y), *t)
                    kx, ky = t[-2]
                x, y = t[-1]
            lama = P
    if len(kini) > 1:
        hasil.append((kini, False))
    return hasil


def gambar(isi, uk, warna):
    """isi = XML elements of the vector; warna(attribute) -> (r,g,b,a) or None. Returns RGBA uk x uk."""
    n = uk * 3
    kanvas = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    tumpuk, vw = [(1.0, 0.0, 0.0, 1.0, 0.0, 0.0)], 24.0
    for el, at in isi:
        if el == "vector":
            vw, vh = angka(at.get(VW), 24.0) or 24.0, angka(at.get(VH), 24.0) or 24.0
            k = n / max(vw, vh)
            tumpuk = [(k, 0.0, 0.0, k, (n - vw * k) / 2, (n - vh * k) / 2)]
        elif el == "group":
            p, q, r = angka(at.get(PX)), angka(at.get(PY)), math.radians(angka(at.get(PUTAR)))
            a, b = angka(at.get(SX), 1.0), angka(at.get(SY), 1.0)
            m = _kali(tumpuk[-1], (1, 0, 0, 1, angka(at.get(TX)) + p, angka(at.get(TY)) + q))
            m = _kali(m, (math.cos(r), math.sin(r), -math.sin(r), math.cos(r), 0, 0))
            tumpuk.append(_kali(_kali(m, (a, 0, 0, b, 0, 0)), (1, 0, 0, 1, -p, -q)))
        elif el == "/group" and len(tumpuk) > 1:
            tumpuk.pop()
        elif el == "path" and at.get(JALUR):
            m = tumpuk[-1]
            sub = [([(m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]) for x, y in t], z) for t, z in jalur(at[JALUR][2])]
            w = warna(at.get(ISI))
            if w and w[3]:
                topeng = None
                if at.get(ATURAN, (0, 0))[1] == 1:        # evenOdd
                    topeng = Image.new("1", (n, n))
                    for t, _ in sub:
                        if len(t) > 2:
                            x = Image.new("1", (n, n))
                            ImageDraw.Draw(x).polygon(t, fill=1)
                            topeng = ImageChops.logical_xor(topeng, x)
                    topeng = topeng.convert("L")
                else:                                     # nonZero: opposite directions cancel each other out
                    hit = [Image.new("L", (n, n)), Image.new("L", (n, n))]
                    for t, _ in sub:
                        if len(t) > 2:
                            luas = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(t, t[1:] + t[:1]))
                            x = Image.new("L", (n, n))
                            ImageDraw.Draw(x).polygon(t, fill=1)
                            hit[luas < 0] = ImageChops.add(hit[luas < 0], x)
                    topeng = ImageChops.difference(*hit).point(lambda v: 255 if v else 0)
                al = w[3] / 255 * angka(at.get(ALFA), 1.0)
                if al < 0.999:
                    topeng = topeng.point(lambda v: round(v * al))
                lap = Image.new("RGBA", (n, n), w[:3] + (0,))
                lap.putalpha(topeng)
                kanvas = Image.alpha_composite(kanvas, lap)
            w, tb = warna(at.get(GARIS)), angka(at.get(TEBAL))
            if w and w[3] and tb:
                lap = Image.new("RGBA", (n, n), w[:3] + (0,))
                d = ImageDraw.Draw(lap)
                tb = max(1, round(tb * math.sqrt(abs(m[0] * m[3] - m[1] * m[2]))))
                for t, z in sub:
                    t = t + t[:1] if z else t
                    d.line(t, fill=w, width=tb, joint="curve")
                    for x, y in (t[0], t[-1]):
                        d.ellipse((x - tb / 2, y - tb / 2, x + tb / 2, y + tb / 2), fill=w)
                kanvas = Image.alpha_composite(kanvas, lap)
    return kanvas.resize((uk, uk), Image.BOX)
