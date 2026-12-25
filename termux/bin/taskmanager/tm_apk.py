"""Reads APKs without aapt (read only): app name, icon, and the vendor's power_profile."""
import glob, io, os, re, struct, zipfile

A_LABEL, A_ICON, A_NAME, A_DRAWABLE, A_COLOR = 0x01010001, 0x01010002, 0x01010003, 0x01010199, 0x010101a5
A_ROUND = 0x0101052c


def _pool(b, o):
    """String pool at offset o -> function(index)."""
    n, _, flags, awal = struct.unpack_from("<IIII", b, o + 8)
    hdr = struct.unpack_from("<H", b, o + 2)[0]

    def ambil(i):
        if not 0 <= i < n:
            return ""
        p = o + awal + struct.unpack_from("<I", b, o + hdr + 4 * i)[0]
        if flags & 0x100:                                 # utf-8: length in characters, then in bytes
            p += 2 if b[p] & 0x80 else 1
            pj = b[p]
            p += 1
            if pj & 0x80:
                pj = (pj & 0x7f) << 8 | b[p]
                p += 1
            return bytes(b[p:p + pj]).decode("utf-8", "replace")
        pj = struct.unpack_from("<H", b, p)[0]
        p += 2
        if pj & 0x8000:
            pj = (pj & 0x7fff) << 16 | struct.unpack_from("<H", b, p)[0]
            p += 2
        return bytes(b[p:p + pj * 2]).decode("utf-16le", "replace")
    return ambil


def _potongan(b, o, akhir):
    while o + 8 <= akhir:
        tipe, hdr, ukuran = struct.unpack_from("<HHI", b, o)
        if ukuran < 8:
            return
        yield tipe, hdr, o, ukuran
        o += ukuran


def elemen(b):
    """Binary XML -> (element name, {attribute id/name: (type, data, text)}); text content -> ("#", text)."""
    s, ids = (lambda i: ""), ()
    for tipe, hdr, o, ukuran in _potongan(b, 8, len(b)):
        if tipe == 0x0001:
            s = _pool(b, o)
        elif tipe == 0x0180:
            ids = struct.unpack_from(f"<{(ukuran - hdr) // 4}I", b, o + hdr)
        elif tipe == 0x0104:
            yield "#", s(struct.unpack_from("<I", b, o + hdr)[0])
        elif tipe == 0x0103:
            yield "/" + s(struct.unpack_from("<I", b, o + hdr + 4)[0]), None
        elif tipe == 0x0102:
            nama, a0, au, an = struct.unpack_from("<IHHH", b, o + hdr + 4)
            at = {}
            for i in range(an):
                _, k, mentah, _, _, t, data = struct.unpack_from("<IIIHBBI", b, o + hdr + a0 + i * au)
                kunci = ids[k] if k < len(ids) and ids[k] else s(k)
                at[kunci] = (t, data, s(data) if t == 3 else s(mentah) if mentah != 0xffffffff else "")
            yield s(nama), at


class Arsc:
    """resources.arsc: finds the value of one resource without unpacking the whole table."""

    def __init__(self, b):
        self.b, self.s, self.paket = b, None, []
        for tipe, hdr, o, ukuran in _potongan(b, 12, len(b)):
            if tipe == 0x0001 and self.s is None:
                self.s = _pool(b, o)
            elif tipe == 0x0200:
                tabel = {}
                for t2, h2, o2, _ in _potongan(b, o + hdr, o + ukuran):
                    if t2 == 0x0201:
                        tabel.setdefault(b[o2 + 8], []).append((h2, o2))
                self.paket.append((struct.unpack_from("<I", b, o + 8)[0], tabel))

    def nilai(self, rid):
        """Every (density, has a language, sdk version, type, data) of resource rid."""
        b, e = self.b, rid & 0xffff
        for pid, tabel in self.paket:
            if pid != rid >> 24:
                continue
            for h2, o2 in tabel.get((rid >> 16) & 0xff, ()):
                fl, (n, awal) = b[o2 + 9], struct.unpack_from("<II", b, o2 + 12)
                if fl & 1:                                # sparse table: pairs of (index, offset/4)
                    off = next((y * 4 for x, y in struct.iter_unpack("<HH", b[o2 + h2:o2 + h2 + 4 * n]) if x == e), None)
                elif e >= n:
                    off = None
                elif fl & 2:
                    off = struct.unpack_from("<H", b, o2 + h2 + 2 * e)[0] * 4
                    off = None if off == 0xffff * 4 else off
                else:
                    off = struct.unpack_from("<I", b, o2 + h2 + 4 * e)[0]
                    off = None if off == 0xffffffff else off
                if off is None:
                    continue
                p = o2 + awal + off
                uk, ef = struct.unpack_from("<HH", b, p)
                if ef & 1 and not ef & 8:                 # compound entry, not a single value
                    continue
                vt, vd = (ef >> 8, struct.unpack_from("<I", b, p + 4)[0]) if ef & 8 else \
                    struct.unpack_from("<BI", b, p + uk + 3)
                c = o2 + 20                               # ResTable_config
                cs = struct.unpack_from("<I", b, c)[0]
                bahasa = b[c + 8:c + 12] != b"\0\0\0\0"
                padat = struct.unpack_from("<H", b, c + 14)[0] if cs >= 16 else 0
                sdk = struct.unpack_from("<H", b, c + 24)[0] if cs >= 28 else 0
                yield padat, bahasa, sdk, vt, vd

    def teks(self, rid, dalam=0):
        hasil = ""
        for _, bahasa, _, vt, vd in self.nilai(rid):
            t = self.s(vd) if vt == 3 else self.teks(vd, dalam + 1) if vt == 1 and vd and dalam < 5 else ""
            if t and not bahasa:
                return t
            hasil = hasil or t
        return hasil

    def warna(self, rid, dalam=0):
        for _, _, _, vt, vd in self.nilai(rid):
            if 0x1c <= vt <= 0x1f:
                return vd
            if vt == 1 and vd and dalam < 5:
                return self.warna(vd, dalam + 1)
        return None

    def berkas(self, rid, dalam=0):
        """File names of a drawable/mipmap, sharpest first; XML last."""
        ada = []
        for padat, _, sdk, vt, vd in self.nilai(rid):
            if vt == 3:
                n = self.s(vd)
                ada.append((not n.endswith(".xml"), 0 if padat >= 0xfffe else padat, sdk, n))
            elif vt == 1 and vd and dalam < 5:
                ada += [(not n.endswith(".xml"), 0, 0, n) for n in self.berkas(vd, dalam + 1)]
        return [x[3] for x in sorted(ada, reverse=True)]


def _aplikasi(z):
    label = ikon = None
    for nama, at in elemen(z.read("AndroidManifest.xml")):
        if nama == "application":
            label, ikon = at.get(A_LABEL), at.get(A_ICON) or at.get(A_ROUND)
            break
    return label, ikon


def _bitmap(z, nama):
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(z.read(nama)))
        im.load()
        return im.convert("RGBA")
    except Exception:
        return None


class Ikon:
    """Puts app icons together from bitmaps, vectors, colours and layers."""
    WARNA_ANDROID = {0x0106000b: 0xffffffff, 0x0106000c: 0xff000000, 0x0106000d: 0}

    def __init__(self, z, arsc):
        self.z, self.arsc = z, arsc

    def warna(self, v, dalam=0):
        """Colour attribute -> (r, g, b, a) or None. A gradient becomes the average of its ends."""
        if not v:
            return None
        c = v[1] if 0x1c <= v[0] <= 0x1f else None
        if v[0] == 1 and v[1]:
            c = self.WARNA_ANDROID.get(v[1], self.arsc.warna(v[1]))
            if c is None and dalam < 3:
                w = []
                for n in self.arsc.berkas(v[1])[:1]:
                    if n.endswith(".xml"):
                        for _, at in elemen(self.z.read(n)):
                            if isinstance(at, dict):
                                w += [x for x in (self.warna(at.get(k), dalam + 1) for k in (0x0101019d, 0x0101019e, A_COLOR)) if x]
                if w:
                    return tuple(sum(x[i] for x in w) // len(w) for i in range(4))
        return None if c is None else (c >> 16 & 255, c >> 8 & 255, c & 255, c >> 24)

    def gambar(self, rid, uk, dalam=0):
        """Any drawable -> RGBA uk x uk, or None."""
        from PIL import Image
        w = self.warna((1, rid))
        if w and (rid in self.WARNA_ANDROID or self.arsc.warna(rid) is not None):
            return Image.new("RGBA", (uk, uk), w)
        for n in self.arsc.berkas(rid):
            if not n.endswith(".xml"):
                im = _bitmap(self.z, n)
                if im:
                    return im.resize((uk, uk), Image.LANCZOS)
            elif dalam < 5:
                try:
                    im = self.xml(list(elemen(self.z.read(n))), uk, dalam + 1)
                except (KeyError, ValueError, struct.error, IndexError):
                    im = None
                if im:
                    return im
        return None

    def xml(self, isi, uk, dalam):
        from PIL import Image
        import tm_vektor
        if not isi:
            return None
        akar = isi[0][0]
        if akar == "vector":
            return tm_vektor.gambar(isi, uk, self.warna)
        if akar == "adaptive-icon":
            return self.adaptif(isi, uk, dalam)
        hasil = None
        for el, at in isi:
            if not isinstance(at, dict):
                continue
            im = None
            if el in ("solid", "gradient"):
                w = [x for x in (self.warna(at.get(k)) for k in (A_COLOR, 0x0101019d, 0x0101019e)) if x]
                if w:
                    im = Image.new("RGBA", (uk, uk), tuple(sum(x[i] for x in w) // len(w) for i in range(4)))
            elif at.get(A_DRAWABLE, at.get(0x01010119, (0,)))[0] == 1:    # item, inset, bitmap, animated-vector, ...
                tepi = [tm_vektor.angka(at.get(k)) for k in (0x010101b7, 0x010101b8, 0x010101b9, 0x010101ba)]
                semua = at.get(0x010104b5)
                tepi = [tm_vektor.angka(semua)] * 4 if semua else tepi
                pecahan = any(at.get(k, (0,))[0] == 6 for k in (0x010101b7, 0x010101b8, 0x010101b9, 0x010101ba, 0x010104b5))
                k, a, r, b = (min(0.45, max(0.0, t if pecahan else t / 108)) for t in tepi)
                dalamnya = self.gambar((at.get(A_DRAWABLE) or at[0x01010119])[1], max(8, round(uk * (1 - k - r))), dalam)
                if dalamnya:
                    im = Image.new("RGBA", (uk, uk), (0, 0, 0, 0))
                    im.paste(dalamnya, (round(uk * k), round(uk * a)))
            if im:
                hasil = Image.alpha_composite(hasil, im) if hasil else im
                if akar in ("selector", "animated-selector", "level-list"):
                    break
        return hasil

    def adaptif(self, isi, uk, dalam=0):
        """Background + foreground on a 108dp canvas, of which only the middle 72dp is visible."""
        from PIL import Image
        besar, bagian, lapis = uk * 3 // 2, "", {}
        for el, at in isi:
            if el in ("background", "foreground", "monochrome"):
                bagian = el
            if not bagian or not isinstance(at, dict) or bagian in lapis:
                continue
            for k in (A_DRAWABLE, 0x01010119, A_COLOR):
                v = at.get(k)
                im = self.gambar(v[1], besar, dalam) if v and v[0] == 1 else \
                    Image.new("RGBA", (besar, besar), self.warna(v)) if v and self.warna(v) else None
                if im:
                    lapis[bagian] = im
                    break
        if "foreground" not in lapis:
            return None
        d = Image.new("RGBA", (besar, besar), (255, 255, 255, 255))
        for x in ("background", "foreground"):
            if x in lapis:
                d = Image.alpha_composite(d, lapis[x])
        t = (besar - uk) // 2
        return d.crop((t, t, t + uk, t + uk))

    def jadi(self, rid, uk):
        """(image, filled to the edge?). Adaptive icons come first because they look cleaner than the legacy ones."""
        from PIL import Image
        nama = self.arsc.berkas(rid)
        for n in nama:
            if n.endswith(".xml"):
                try:
                    isi = list(elemen(self.z.read(n)))
                    if isi and isi[0][0] == "adaptive-icon":
                        im = self.adaptif(isi, uk)
                        if im:
                            return im, True
                except (KeyError, ValueError, struct.error, IndexError):
                    pass
        for n in nama:
            im = None if n.endswith(".xml") else _bitmap(self.z, n)
            if im:
                return im.resize((uk, uk), Image.LANCZOS), False
        return self.gambar(rid, uk), False


def _rapikan(im, penuh, uk):
    """Drops icons that turn out empty; dark or white ones without a background get a plate so that they stay visible."""
    from PIL import Image, ImageStat
    a = im.getchannel("A")
    if a.getextrema()[1] < 40:
        return None
    m = a.point(lambda v: 255 if v > 60 else 0)
    st = ImageStat.Stat(im.convert("RGB"), m)
    if a.getextrema()[0] > 200 and max(st.stddev) < 3:
        return None
    if not penuh and a.getextrema()[0] < 60 and (sum(st.mean) < 200 or min(st.mean) > 225):
        alas = Image.new("RGBA", (uk, uk), (240, 243, 248, 255) if sum(st.mean) < 200 else (71, 85, 105, 255))
        n = round(uk * 0.72)
        alas.alpha_composite(im.resize((n, n), Image.LANCZOS), ((uk - n) // 2, (uk - n) // 2))
        return alas
    return im


def info(path, uk=0):
    """(app name, icon PNG or b"", icon filled to the edge?). Never raises."""
    try:
        with zipfile.ZipFile(path) as z:
            label, ikon = _aplikasi(z)
            perlu = (label and label[0] == 1) or (uk and ikon)
            arsc = Arsc(z.read("resources.arsc")) if perlu else None
            nama = "" if not label else label[2] if label[0] == 3 else arsc.teks(label[1]) if label[0] == 1 else ""
            png, penuh = b"", False
            if uk and ikon and ikon[0] == 1:
                try:
                    im, penuh = Ikon(z, arsc).jadi(ikon[1], uk)
                    for f in () if im else glob.glob(glob.escape(os.path.dirname(path)) + "/split_config.*dpi.apk"):
                        with zipfile.ZipFile(f) as z2:    # the icon is sometimes only in a split APK
                            im, penuh = Ikon(z2, Arsc(z2.read("resources.arsc"))).jadi(ikon[1], uk)
                    im = _rapikan(im, penuh, uk) if im else None
                    if im:
                        f = io.BytesIO()
                        im.save(f, "PNG", compress_level=6)
                        png = f.getvalue()
                except Exception:
                    pass
            return nama.strip(), png, penuh
    except Exception:
        return "", b"", False


def profil_daya(path):
    """power_profile.xml -> {name: number or [numbers]}; {} if there is none."""
    try:
        with zipfile.ZipFile(path) as z:
            n = next((x for x in z.namelist() if re.fullmatch(r"res/xml[^/]*/power_profile\.xml", x)), None)
            if not n and "resources.arsc" in z.namelist():
                return {}
            hasil, kunci, daftar = {}, None, False
            for el, at in elemen(z.read(n)):
                if el == "#":
                    try:
                        v = float(at.strip())
                    except ValueError:
                        continue
                    if daftar:
                        hasil[kunci].append(v)
                    elif kunci:
                        hasil[kunci] = v
                elif el in ("item", "array"):
                    k = at.get(A_NAME, at.get("name", (0, 0, "")))[2]
                    kunci, daftar = k, True
                    hasil[k] = []
                    daftar = el == "array"
                    if not daftar:
                        hasil.pop(k)
            return hasil
    except Exception:
        return {}
