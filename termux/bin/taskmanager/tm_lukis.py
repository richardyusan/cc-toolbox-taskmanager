"""Everything Task Manager draws (Pillow). Each function returns one image, as wide as the screen or as large as a button.
Sizes are written for a 1080 px screen and multiplied by a scale, so the result is sharp on any phone."""
import functools, io, math, os, struct, time, zlib
from PIL import Image, ImageDraw, ImageFont

GELAP = dict(latar="#0A0E14", kartu="#131A24", kartu2="#1E2836", garis="#263243", teks="#EDF2F8", redup="#8E9BAD",
             aksen="#2DD4BF", biru="#5B9DFF", ungu="#A78BFA", hijau="#34D399", kuning="#FBBF24", oranye="#FB923C",
             merah="#F87171", abu="#475569", diatas="#06201C")
TERANG = dict(latar="#EFF3F8", kartu="#FFFFFF", kartu2="#E6ECF3", garis="#D5DEE8", teks="#0F1722", redup="#5B697B",
              aksen="#0D9488", biru="#2563EB", ungu="#7C3AED", hijau="#059669", kuning="#B77905", oranye="#DB5E0B",
              merah="#DC2626", abu="#94A3B8", diatas="#FFFFFF")
WARNA_TINGKAT = ("hijau", "kuning", "oranye", "merah")
AVATAR = ("#0EA5E9", "#8B5CF6", "#EC4899", "#F59E0B", "#10B981", "#6366F1", "#EF4444", "#14B8A6", "#D946EF", "#64748B")
CPU_SENDIRI = "App CPU" if os.environ.get("TM_HOST") else "Termux CPU"
HURUF = ("/system/fonts/Roboto-Regular.ttf", "/system/fonts/RobotoStatic-Regular.ttf", "/system/fonts/DroidSans.ttf",
         "/proc/1/root/system/fonts/Roboto-Regular.ttf")
HURUF_ASIA = ("/system/fonts/NotoSansCJK-Regular.ttc", "/proc/1/root/system/fonts/NotoSansCJK-Regular.ttc")
SS = 4                                                    # supersampling for smooth edges


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def campur(a, b, t):
    a, b = rgb(a) if isinstance(a, str) else a, rgb(b) if isinstance(b, str) else b
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def ang(x, n=1):
    """1,234.5"""
    return f"{x:,.{n}f}"


def persen(x):
    return ang(x, 0 if x >= 9.95 else 1) + "%" if x >= 0.05 else "0%"


def ukuran(b):
    m = b / 1048576
    return f"{ang(m / 1024, 1)} GB" if m >= 1000 else f"{ang(m, 0)} MB"


def lama(d):
    d = int(d)
    if d >= 86400:
        return f"{d // 86400}d {d % 86400 // 3600}h"
    if d >= 3600:
        return f"{d // 3600}h {d % 3600 // 60}m"
    return f"{d // 60}m" if d >= 600 else f"{d // 60}m {d % 60}s" if d >= 60 else f"{d}s"


def jam(t):
    return time.strftime("%H:%M", time.localtime(t))


def tanggal(t):
    x, kini = time.localtime(t), time.localtime()
    if x[:3] == kini[:3]:
        return "Today"
    if x[:3] == time.localtime(time.time() - 86400)[:3]:
        return "Yesterday"
    return f"{x.tm_mday} {'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[x.tm_mon - 1]}"


def jamak(n, s):
    return f"{n} {s}" + ("" if n == 1 else "es" if s.endswith("s") else "s")


@functools.lru_cache(64)
def huruf(px, tebal=400, asia=False):
    for f in (HURUF_ASIA if asia else ()) + HURUF:
        if not os.path.exists(f):
            continue
        try:
            t = ImageFont.truetype(f, px, layout_engine=ImageFont.Layout.BASIC)
            try:
                t.set_variation_by_axes([tebal if a["name"] in (b"Weight", "Weight") else a["default"] for a in t.get_variation_axes()])
            except (OSError, AttributeError, NotImplementedError):
                pass
            return t
        except OSError:
            continue
    return ImageFont.load_default(px)


@functools.lru_cache(3000)
def panjang(s, px, tebal, asia=False):
    return huruf(px, tebal, asia).getlength(s)


@functools.lru_cache(1500)
def cap_teks(s, px, tebal, asia=False):
    """Rendered text as a mask: most text stays the same between refreshes, so it need not be drawn again."""
    f = huruf(px, tebal, asia)
    a, b, c, d = f.getbbox(s, anchor="lm")
    m = Image.new("L", (max(1, math.ceil(c - a)), max(1, math.ceil(d - b))), 0)
    ImageDraw.Draw(m).text((-a, -b), s, font=f, fill=255, anchor="lm")
    return m, a, b


def png(im):
    """RGB PNG without row filters: 4x faster than Pillow for flat images like these."""
    raw, p = im.convert("RGB").tobytes(), im.width * 3
    isi = b"".join(b"\0" + raw[i:i + p] for i in range(0, len(raw), p))

    def blok(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return (b"\x89PNG\r\n\x1a\n" + blok(b"IHDR", struct.pack(">IIBBBBB", im.width, im.height, 8, 2, 0, 0, 0)) +
            blok(b"IDAT", zlib.compress(isi, 1)) + blok(b"IEND", b""))


@functools.lru_cache(400)
def topeng(w, h, r):
    """Mask of a rounded rectangle with smooth edges."""
    m = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), min(r, w / 2, h / 2) * SS, fill=255)
    return m.resize((w, h), Image.BOX)


@functools.lru_cache(200)
def topeng_busur(r, tebal, awal, busur, v):
    n, t = r * 2 * SS, tebal * SS
    m = Image.new("L", (n, n), 0)
    d = ImageDraw.Draw(m)
    d.arc((0, 0, n - 1, n - 1), awal, awal + busur * v, fill=255, width=t)
    if v < 1 or busur < 360:
        for a in (awal, awal + busur * v):
            x, y = (n / 2 + (n - t) / 2 * f(math.radians(a)) for f in (math.cos, math.sin))
            d.ellipse((x - t / 2, y - t / 2, x + t / 2, y + t / 2), fill=255)
    return m.resize((r * 2, r * 2), Image.BOX)


@functools.lru_cache(200)
def glif(nama, uk, warna):
    """Simple line icons, drawn in a 24x24 box and scaled down."""
    k = uk * SS / 24
    im = Image.new("L", (uk * SS, uk * SS), 0)
    d = ImageDraw.Draw(im)
    t = max(1, round(2 * k))

    def garis(*p, w=t):
        q = [(x * k, y * k) for x, y in p]
        d.line(q, fill=255, width=w, joint="curve")
        for x, y in q:
            d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=255)

    def kotak(a, b, c, e, r, isi=False):
        d.rounded_rectangle((a * k, b * k, c * k, e * k), r * k, fill=255 if isi else None, outline=255, width=t)

    def bulat(x, y, r, isi=False):
        d.ellipse(((x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k), fill=255 if isi else None, outline=255, width=t)

    if nama == "setelan":
        for i in range(8):
            a = i * math.pi / 4
            garis((12 + 6.5 * math.cos(a), 12 + 6.5 * math.sin(a)), (12 + 8.8 * math.cos(a), 12 + 8.8 * math.sin(a)), w=round(3.6 * k))
        d.ellipse((5 * k, 5 * k, 19 * k, 19 * k), fill=255)
        d.ellipse((9 * k, 9 * k, 15 * k, 15 * k), fill=0)
    elif nama == "jeda":
        kotak(6.5, 5, 10, 19, 1.2, True), kotak(14, 5, 17.5, 19, 1.2, True)
    elif nama == "main":
        d.polygon([(8 * k, 5 * k), (19 * k, 12 * k), (8 * k, 19 * k)], fill=255)
        garis((8, 5), (19, 12), (8, 19), (8, 5), w=round(1.6 * k))
    elif nama == "cari":
        bulat(10.5, 10.5, 6.5), garis((15.4, 15.4), (20, 20))
    elif nama == "kembali":
        garis((20, 12), (5, 12)), garis((11, 5.5), (4.5, 12), (11, 18.5))
    elif nama == "silang":
        garis((6, 6), (18, 18)), garis((18, 6), (6, 18))
    elif nama == "lanjut":
        garis((9.5, 6), (15.5, 12), (9.5, 18))
    elif nama == "turun":
        garis((6, 9.5), (12, 15.5), (18, 9.5))
    elif nama == "baterai":
        kotak(6.5, 4.5, 17.5, 21.5, 2.5), kotak(9.8, 2, 14.2, 4.5, 0.8, True)
        d.polygon([(x * k, y * k) for x, y in ((12.9, 7.6), (8.9, 13.6), (11.7, 13.6), (11.1, 18.4), (15.1, 12.4), (12.3, 12.4))], fill=255)
    elif nama == "cip":
        kotak(6, 6, 18, 18, 2.2), kotak(9.8, 9.8, 14.2, 14.2, 0.8, True)
        for x in (9, 15):
            garis((x, 2.6), (x, 5)), garis((x, 19), (x, 21.4)), garis((2.6, x), (5, x)), garis((19, x), (21.4, x))
    elif nama == "ram":
        kotak(2.8, 7, 21.2, 16.5, 1.8)
        for x in (7, 12, 17):
            garis((x, 10), (x, 13.4)), garis((x, 17), (x, 19.4))
    elif nama == "terminal":
        garis((5, 7), (10.5, 12), (5, 17)), garis((13, 17.5), (19.5, 17.5))
    elif nama == "aplikasi":
        for x in (4, 13.5):
            for y in (4, 13.5):
                kotak(x, y, x + 6.5, y + 6.5, 1.8, True)
    elif nama == "daftar":
        for y in (6, 12, 18):
            bulat(4.6, y, 1.3, True), garis((9, y), (20.5, y))
    elif nama == "android":
        d.pieslice((4 * k, 6.5 * k, 20 * k, 22.5 * k), 180, 360, fill=255)
        garis((7, 4.4), (8.8, 7.6), w=round(1.5 * k)), garis((17, 4.4), (15.2, 7.6), w=round(1.5 * k))
        d.ellipse((7.9 * k, 10 * k, 9.9 * k, 12 * k), fill=0), d.ellipse((14.1 * k, 10 * k, 16.1 * k, 12 * k), fill=0)
        kotak(4, 16, 20, 18.6, 1.1, True)
    elif nama == "info":
        bulat(12, 12, 9), garis((12, 11.3), (12, 16.4)), bulat(12, 7.7, 0.7, True)
    elif nama == "perisai":
        garis((12, 3), (19.5, 6), (19.5, 11.5), (17.5, 16.4), (12, 21), (6.5, 16.4), (4.5, 11.5), (4.5, 6), (12, 3))
        garis((8.6, 11.8), (11, 14.2), (15.4, 9.4))
    elif nama == "jam":
        bulat(12, 12, 9), garis((12, 6.8), (12, 12), (15.6, 14))
    elif nama == "tema":
        bulat(12, 12, 9)
        d.pieslice((3 * k, 3 * k, 21 * k, 21 * k), -90, 90, fill=255)
    elif nama == "segar":
        d.arc((4 * k, 4 * k, 20 * k, 20 * k), -20, 250, fill=255, width=t)
        d.polygon([(x * k, y * k) for x, y in ((21.6, 5.4), (21.2, 12), (15.4, 9.2))], fill=255)
    elif nama == "gembok":
        d.arc((7.2 * k, 2.6 * k, 16.8 * k, 14 * k), 180, 360, fill=255, width=t)
        garis((8.2, 8.3), (8.2, 11)), garis((15.8, 8.3), (15.8, 11)), kotak(4.6, 10.6, 19.4, 21, 2.4, True)
        d.ellipse((10.4 * k, 13.6 * k, 13.6 * k, 16.8 * k), fill=0), d.rectangle((11.3 * k, 15.5 * k, 12.7 * k, 18.6 * k), fill=0)
    elif nama == "log":
        kotak(4, 3, 20, 21, 2.6), garis((7.4, 12.4), (9.6, 12.4), (11.3, 8), (13.4, 16.4), (14.8, 12.4), (16.6, 12.4), w=round(1.8 * k))
    elif nama == "petir":
        d.polygon([(x * k, y * k) for x, y in ((13.6, 2.4), (5, 13.6), (11, 13.6), (10.2, 21.6), (19, 10), (12.8, 10))], fill=255)
    elif nama == "awas":
        garis((12, 3.6), (21, 19.6), (3, 19.6), (12, 3.6)), garis((12, 9.8), (12, 13.8)), bulat(12, 16.7, 0.6, True)
    elif nama == "sampah":
        garis((4.5, 6.5), (19.5, 6.5)), garis((9.5, 6), (9.9, 3.6), (14.1, 3.6), (14.5, 6)), garis((6.3, 6.8), (7.3, 20.4), (16.7, 20.4), (17.7, 6.8))
        garis((10.2, 10.5), (10.5, 16.8), w=round(1.6 * k)), garis((13.8, 10.5), (13.5, 16.8), w=round(1.6 * k))
    im = im.resize((uk, uk), Image.BOX)
    h = Image.new("RGBA", (uk, uk), rgb(warna) + (0,))
    h.putalpha(im)
    return h


class Lukis:
    def __init__(self, lebar, skala, gelap):
        self.W, self.s, self.gelap = lebar, skala, gelap
        self.c = GELAP if gelap else TERANG

    # ---------- tools ----------
    def u(self, x):
        return max(1, round(x * self.s))

    def kanvas(self, h, w=None, latar="latar"):
        return Image.new("RGB", (w or self.W, h), rgb(self.c.get(latar, latar)))

    def kotak(self, im, x, y, w, h, r, warna):
        w, h = round(w), round(h)
        if w > 0 and h > 0:
            im.paste(warna if isinstance(warna, tuple) else rgb(self.c.get(warna, warna)), (round(x), round(y)), topeng(w, h, round(r)))

    def lebar_teks(self, s, px, tebal=600):
        return panjang(s, self.u(px), tebal)

    def teks(self, im, x, y, s, px, warna="teks", tebal=400, maks=None, kanan=False, tengah=False):
        """One line of text; y = its middle. Cut with … when wider than maks. Returns the width."""
        s = "".join(ch for ch in str(s) if ch.isprintable() and ord(ch) < 0x1F000 and not 0x2600 <= ord(ch) < 0x27C0).strip()
        if not s:
            return 0
        f = (self.u(px), tebal, any(0x2E80 <= ord(ch) < 0xFB00 for ch in s))
        w = panjang(s, *f)
        if maks and w > maks:
            while s and panjang(s + "…", *f) > maks:
                s = s[:-1]
            s = s.rstrip() + "…"
            w = panjang(s, *f)
        x = x - w if kanan else x - w / 2 if tengah else x
        m, a, b = cap_teks(s, *f)
        im.paste(warna if isinstance(warna, tuple) else rgb(self.c.get(warna, warna)), (round(x + a), round(y + b)), m)
        return w

    def ikon(self, im, x, y, nama, uk, warna="teks"):
        g = glif(nama, self.u(uk), self.c.get(warna, warna))
        im.paste(g, (round(x), round(y)), g)

    def batang(self, im, x, y, w, h, isi, warna, dasar="kartu2"):
        self.kotak(im, x, y, w, h, h / 2, dasar)
        isi = max(0.0, min(1.0, isi))
        if isi > 0.004:
            self.kotak(im, x, y, max(h, w * isi), h, h / 2, warna)

    def bertumpuk(self, im, x, y, w, h, bagian):
        """Stacked bar [(value, colour)] with round ends."""
        tot = sum(max(0, v) for v, _ in bagian) or 1
        lap = Image.new("RGB", (round(w), round(h)), rgb(self.c["kartu2"]))
        d, p = ImageDraw.Draw(lap), 0.0
        for v, wr in bagian:
            if v > 0:
                q = p + w * v / tot
                d.rectangle((round(p), 0, round(q) - (self.u(3) if q < w - 1 and q - p > self.u(6) else 0), h), fill=rgb(self.c.get(wr, wr)))
                p = q
        im.paste(lap, (round(x), round(y)), topeng(round(w), round(h), round(h / 2)))

    def lencana(self, im, x, y, s, warna, px=20, penuh=False):
        """Small label on a tinted (penuh: solid) pill; y = its middle. Returns the width."""
        w = self.lebar_teks(s, px) + self.u(20)
        h = self.u(px + 14)
        dasar = im.getpixel((min(im.width - 1, round(x + 2)), round(y)))
        self.kotak(im, x, y - h / 2, w, h, h / 2, warna if penuh else campur(dasar, self.c.get(warna, warna), 0.18))
        self.teks(im, x + self.u(10), y, s, px, ("#1B1206" if self.gelap else "#FFFFFF") if penuh else warna, 700 if penuh else 600)
        return w

    def cincin(self, im, cx, cy, r, tebal, isi, warna, awal=-90, busur=360):
        """Gauge ring. isi 0..1, round ends."""
        r = round(r)
        for v, w in ((1.0, "kartu2"), (round(max(0.0, min(1.0, isi)), 2), warna)):
            if v > 0:
                im.paste(rgb(self.c.get(w, w)), (round(cx) - r, round(cy) - r), topeng_busur(r, round(tebal), awal, busur, v))

    def kurva(self, im, x, y, w, h, data, maks, warna, n, isi=True):
        """History line with a fading fill below it."""
        if len(data) < 2:
            return
        x, y, w, h = (round(v) for v in (x, y, w, h))
        k = 2
        titik = [(w * k * (n - len(data) + i) / (n - 1), h * k * (1 - 0.94 * min(1.0, v / maks if maks else 0)) - k) for i, v in enumerate(data)]
        wr = rgb(self.c.get(warna, warna))
        if isi:
            m = Image.new("L", (w * k, h * k), 0)
            ImageDraw.Draw(m).polygon([(titik[0][0], h * k), *titik, (titik[-1][0], h * k)], fill=255)
            grad = Image.linear_gradient("L").resize((w * k, h * k)).point(lambda v: (255 - v) * 85 // 255)
            m = Image.composite(grad, Image.new("L", m.size, 0), m).resize((w, h), Image.BOX)
            im.paste(wr, (x, y), m)
        m = Image.new("L", (w * k, h * k), 0)
        ImageDraw.Draw(m).line(titik, fill=255, width=max(2, self.u(4)) * k, joint="curve")
        im.paste(wr, (x, y), m.resize((w, h), Image.BOX))

    def avatar(self, g, png, uk, penuh=True):
        """App icon with round corners; without an icon the first letter on a fixed colour."""
        n = self.u(uk)
        if png:
            try:
                im = Image.open(io.BytesIO(png)).convert("RGBA").resize((n, n), Image.LANCZOS)
                m = topeng(n, n, round(n * 0.26))
                if penuh:
                    im.putalpha(m)
                return im
            except Exception:
                pass
        nama = {"kernel": "cip", "chroot": "terminal", "ini": "baterai"}.get(g["jenis"]) or ("android" if not g["pkg"] else "")
        if nama:
            w = campur(self.c["kartu2"], self.c[{"chroot": "ungu", "ini": "aksen", "kernel": "biru"}.get(g["jenis"], "abu")], 0.35)
        else:
            w = rgb(AVATAR[sum(map(ord, g["pkg"])) % len(AVATAR)])
        im = Image.new("RGBA", (n, n), w + (255,))
        if nama:
            k = glif(nama, round(n * 0.58), self.c["teks"])
            im.paste(k, ((n - k.width) // 2, (n - k.height) // 2), k)
        else:
            s = next((x for x in g["nama"] if x.isalnum()), "?").upper()
            ImageDraw.Draw(im).text((n / 2, n / 2), s, font=huruf(round(n * 0.5), 600), fill="#FFFFFF", anchor="mm")
        im.putalpha(topeng(n, n, round(n * 0.26)))
        return im

    # ---------- top of the page ----------
    def kepala(self, w, judul, sub, warna="redup"):
        im = self.kanvas(self.u(128), w)
        self.teks(im, self.u(36), self.u(48), judul, 46, tebal=700, maks=w - self.u(44))
        self.teks(im, self.u(36), self.u(97), sub, 26, warna, maks=w - self.u(44))
        return im

    def tombol_ikon(self, nama, aktif=False):
        kiri = 28 if nama == "kembali" else 8             # the back button lines up with the cards
        im = self.kanvas(self.u(128), self.u(104 + kiri))
        self.kotak(im, self.u(kiri), self.u(20), self.u(92), self.u(92), self.u(30), campur(self.c["latar"], self.c["aksen"], 0.22) if aktif else "kartu")
        self.ikon(im, self.u(kiri + 23), self.u(43), nama, 46, "aksen" if aktif else "teks")
        return im

    def ringkasan(self, d, r_cpu, r_ma):
        """Three rings (CPU, RAM, battery) + history."""
        u, W = self.u, self.W
        im = self.kanvas(u(520))
        x0, w = u(28), W - u(56)
        self.kotak(im, x0, u(6), w, u(502), u(40), "kartu")
        cpu, ram, bat, n = d["cpu"], d["ram"], d["bat"], d["neraca"]
        pr = 100 * ram["pakai"] / ram["total"] if ram["total"] else 0
        pb = bat.get("persen")
        isi = bat.get("status") in ("Charging", "Full")
        suhu = " · ".join(f"{ang(x, 0)}°C" for x in (cpu.get("suhu"),) if x)
        ghz = " / ".join(ang(m / 1000, 1) for m in cpu["mhz"][:3] if m)
        tiga = [
            (cpu["persen"], "CPU" if cpu["utuh"] else CPU_SENDIRI, (ghz + " GHz") if ghz else "", suhu, "merah" if cpu["persen"] > 85 else "biru", "cip"),
            (pr, "RAM", f"{ang(ram['pakai'] / 2**30, 1)} / {ang(ram['total'] / 2**30, 1)} GB",
             f"swap {ang(100 * ram['swap'] / ram['swap_total'], 0)}%" if ram["swap_total"] else "", "merah" if pr > 90 else "ungu", "ram"),
            (pb, "Battery", ("Charging" if isi else f"{ang(n['total'], 0)} mA") if pb is not None else "not readable",
             f"{ang(bat['suhu'], 0)}°C" if bat.get("suhu") else "", "merah" if pb is not None and pb <= 15 else "hijau", "baterai")]
        for i, (v, nama, b1, b2, wr, ik) in enumerate(tiga):
            cx = x0 + w * (2 * i + 1) / 6
            self.cincin(im, cx, u(128), u(92), u(17), (v or 0) / 100, wr)
            self.ikon(im, cx - u(18), u(76), ik, 36, wr)
            self.teks(im, cx, u(142), f"{ang(v, 0)}%" if v is not None else "–", 48, tebal=700, tengah=True)
            self.teks(im, cx, u(254), nama, 30, tebal=600, tengah=True)
            self.teks(im, cx, u(291), b1, 25, "redup", tengah=True, maks=w / 3 - u(12))
            self.teks(im, cx, u(323), b2, 25, "redup", tengah=True, maks=w / 3 - u(12))
        gx, gy, gw, gh = x0 + u(34), u(384), w - u(68), u(104)
        ImageDraw.Draw(im).line((gx, gy + gh, gx + gw, gy + gh), fill=rgb(self.c["garis"]), width=u(2))
        self.kurva(im, gx, gy, gw, gh, r_cpu, 100, "biru", 60)
        m = max(r_ma + [1]) * 1.1
        self.kurva(im, gx, gy, gw, gh, r_ma, m, "oranye", 60, False)
        a = gx + u(20)
        for wr, s in (("biru", "CPU"), ("oranye", "Battery current" if not isi else "Estimated use")):
            self.kotak(im, a - u(20), u(356), u(14), u(14), u(7), wr)
            a += self.teks(im, a + u(2), u(363), s, 23, "redup") + u(52)
        if r_ma:
            self.teks(im, gx + gw, u(363), f"peak {ang(max(r_ma), 0)} mA", 23, "redup", kanan=True)
        return im

    def neraca(self, d):
        """Where the battery current goes right now."""
        u, n, isi = self.u, d["neraca"], d["bat"].get("status") in ("Charging", "Full")
        t = 0 if n["layar_ada"] else 40                   # without root the legend has only one line
        im = self.kanvas(u(228 - t))
        x0, w = u(28), self.W - u(56)
        self.kotak(im, x0, u(6), w, u(212 - t), u(40), "kartu")
        x = x0 + u(34)
        self.teks(im, x, u(48), "Estimated use while charging" if isi else "Where the battery goes now", 29, tebal=600, maks=w * 0.62)
        if n["jam"] is not None:
            self.teks(im, x0 + w - u(34), u(48), f"≈ {ang(n['jam'], 1)}% per hour", 29, "oranye" if n["jam"] > 15 else "aksen", 700, kanan=True)
        bag = [("Screen", n["layar"], "kuning"), ("GPU", n["gpu"], "ungu"), ("App CPU", n["cpu"], "biru"), ("Modem, standby, other", n["lain"], "abu")] \
            if n["layar_ada"] else [(CPU_SENDIRI, n["cpu"], "biru"), ("Screen and other", n["lain"], "abu")]
        self.bertumpuk(im, x, u(84), w - u(68), u(26), [(v, wr) for _, v, wr in bag])
        lebar = (w - u(68)) / 2
        for i, (s, v, wr) in enumerate(bag):
            a, b = x + lebar * (i % 2), u(142) + u(40) * (i // 2)
            self.kotak(im, a, b - u(8), u(16), u(16), u(8), wr)
            l = self.teks(im, a + u(28), b, s, 25, "redup", maks=lebar - u(130))
            self.teks(im, a + u(28) + l + u(12), b, f"{ang(100 * v / n['total'], 0) if n['total'] else 0}%", 25, tebal=600)
        return im

    def segmen(self, w, s, ikon, aktif, h=104):
        im = self.kanvas(self.u(h), w)
        u = self.u
        self.kotak(im, u(5), u(8), w - u(10), u(h - 16), u(28), "aksen" if aktif else "kartu")
        lt = self.lebar_teks(s, 27)
        x = (w - lt - u(42)) / 2
        wr = "diatas" if aktif else "redup"
        self.ikon(im, x, u(h / 2 - 16), ikon, 32, wr)
        self.teks(im, x + u(42), u(h / 2), s, 27, wr, 600)
        return im

    def cip(self, w, s, aktif, h=78):
        im = self.kanvas(self.u(h), w)
        u = self.u
        self.kotak(im, u(5), u(8), w - u(10), u(h - 16), u(31), campur(self.c["latar"], self.c["aksen"], 0.2) if aktif else "kartu")
        self.teks(im, w / 2, u(h / 2), s, 25, "aksen" if aktif else "redup", 600 if aktif else 500, tengah=True, maks=w - u(26))
        return im

    def strip(self, ikon, warna, s, ket):
        """Slim card: icon, one bold line and one explanation."""
        u = self.u
        im = self.kanvas(u(124))
        w = self.W - u(56)
        self.kotak(im, u(28), u(5), w, u(114), u(32), "kartu")
        self.kotak(im, u(50), u(28), u(68), u(68), u(22), campur(self.c["kartu"], self.c[warna], 0.18))
        self.ikon(im, u(65), u(43), ikon, 38, warna)
        self.teks(im, u(142), u(44), s, 28, tebal=600, maks=w - u(142))
        self.teks(im, u(142), u(83), ket, 24, "redup", maks=w - u(142))
        return im

    # ---------- rows ----------
    @staticmethod
    def lock(g):
        """(label, colour, solid) of the wake lock pill. Unknown (no root) -> None."""
        w = g.get("wl")
        if w is None:
            return None
        return (("WAKE LOCK", "oranye", True) if w["cpu"] else ("SCREEN LOCK", "kuning", True) if w["screen"] else
                ("RECENT LOCK", "kuning", False) if w["ago"] is not None else ("NO WAKE LOCK", "redup", False))

    def keadaan(self, g):
        a = g["adj"]
        if g["jenis"] == "ini":
            return "On screen", "aksen"
        if g["jenis"] in ("kernel", "chroot"):
            return ("Part of the kernel" if g["jenis"] == "kernel" else "Runs in the chroot"), "biru" if g["jenis"] == "kernel" else "ungu"
        if a >= 9999 or a < 0:
            return "Always on", "biru"
        return (("Visible", "hijau") if a <= 100 else ("Active in background", "kuning") if a < 600 else
                ("Home screen", "hijau") if a == 600 else ("Recently used", "hijau") if a == 700 else
                ("Background service", "kuning") if a < 900 else ("Asleep in RAM", "abu"))

    def baris(self, g, avatar, tingkat, ram_total, mode="baterai"):
        """One app. The large number on the right follows the chosen order."""
        u, W = self.u, self.W
        im = self.kanvas(u(172))
        x0, w = u(28), W - u(56)
        self.kotak(im, x0, u(5), w, u(162), u(34), "kartu")
        im.paste(avatar, (x0 + u(26), u(40)), avatar)
        kanan = x0 + w - u(30)
        wr = WARNA_TINGKAT[tingkat[0]]
        besar = {"cpu": persen(g["cpu"]), "ram": ukuran(g["ram"])}.get(mode, persen(g["porsi"]))
        bawah = {"cpu": "CPU", "ram": "RAM"}.get(mode, tingkat[1])
        lk = max(self.teks(im, kanan, u(60), besar, 40, {"cpu": "biru", "ram": "ungu"}.get(mode, wr), 700, kanan=True), u(110))
        if bawah in ("CPU", "RAM"):
            self.teks(im, kanan, u(108), bawah, 24, "redup", kanan=True)
        else:
            lb = self.lebar_teks(bawah, 22) + u(20)
            self.lencana(im, kanan - lb, u(112), bawah, wr, 22)
        x, batas = x0 + u(144), kanan - max(lk, u(120)) - u(24)
        lab = []
        if g["uid"] >= 100000:
            lab.append((f"PROFILE {g['uid'] // 100000}", "biru"))
        if g["jenis"] == "chroot":
            lab.append(("CHROOT", "ungu"))
        ll = sum(self.lebar_teks(s, 17) + u(32) for s, _ in lab)
        a = x + self.teks(im, x, u(42), g["nama"], 32, tebal=600, maks=batas - x - ll) + u(14)
        for s, wl in lab:
            a += self.lencana(im, a, u(43), s, wl, 17) + u(10)
        ket, kw = self.keadaan(g)
        self.kotak(im, x, u(76), u(13), u(13), u(7), kw)
        p, lp = self.lock(g), 0
        if p:
            lp = self.lebar_teks(p[0], 17) + u(20)
            self.lencana(im, batas - lp, u(83), p[0], p[1], 17, p[2])
        self.teks(im, x + u(24), u(83), f"{ket} · {jamak(g['n'], 'process')}" if g["n"] > 1 else ket, 24, "redup", maks=batas - x - u(36) - lp)
        lw = (batas - x - u(20)) / 2
        for i, (s, v, t, wb) in enumerate((("CPU", g["cpu"] / 25, persen(g["cpu"]), "biru"),
                                           ("RAM", g["ram"] / ram_total * 6 if ram_total else 0, ukuran(g["ram"]), "ungu"))):
            a = x + i * (lw + u(20))
            b = self.teks(im, a, u(118), s, 21, "redup") + u(8)
            self.teks(im, a + b, u(118), t, 21, tebal=600)
            self.batang(im, a, u(138), lw, u(9), v, wb)
        return im

    def baris_proses(self, p, g, aksi=None, sub=None):
        """One process: [pid, command, cpu, ram, threads, state, start]."""
        u, W = self.u, self.W
        im = self.kanvas(u(112), W - (u(118) if aksi else 0))
        w = im.width
        self.kotak(im, u(28), u(4), w - u(56) + (u(60) if aksi else 0), u(104), u(26), "kartu")
        nama = os.path.basename(p[1].split(" ")[0]) if p[1].startswith("/") else p[1]
        if nama.replace(".", "").isdigit():               # e.g. .../tool/versions/2.1.352
            nama = f"{g['nama']} {nama}"
        kanan = w - u(58) + (u(30) if aksi else 0)
        a = self.teks(im, kanan, u(38), persen(p[2]), 30, "biru" if p[2] >= 0.05 else "redup", 700, kanan=True)
        b = self.teks(im, kanan, u(77), ukuran(p[3]), 24, "redup", kanan=True)
        maks = kanan - max(a, b) - u(80)
        self.teks(im, u(58), u(38), nama, 28, tebal=600, maks=maks)
        self.teks(im, u(58), u(77), sub or f"PID {p[0]} · {g['nama']} · {jamak(p[4], 'thread')}", 23, "redup", maks=maks)
        return im

    def tombol_silang(self, yakin=False):
        u = self.u
        im = self.kanvas(u(112), u(118))
        self.kotak(im, -u(60), u(4), u(150), u(104), u(26), "kartu")
        self.kotak(im, u(8), u(22), u(68), u(68), u(24), "merah" if yakin else campur(self.c["kartu"], self.c["merah"], 0.16))
        self.ikon(im, u(26), u(40), "silang", 32, "#FFFFFF" if yakin else "merah")
        return im

    def judul(self, s, kanan=""):
        im = self.kanvas(self.u(70))
        b = self.teks(im, self.W - self.u(44), self.u(40), kanan, 24, "redup", kanan=True) if kanan else 0
        self.teks(im, self.u(44), self.u(40), s, 28, "redup", 600, maks=self.W - self.u(110) - b)
        return im

    def bungkus(self, s, px, tebal, lebar):
        baris = []
        for par in s.split("\n"):
            kini = ""
            for k in par.split():
                if kini and self.lebar_teks(kini + " " + k, px, tebal) > lebar:
                    baris.append(kini)
                    kini = k
                else:
                    kini = (kini + " " + k).strip()
            baris.append(kini)
        return baris

    def catatan(self, s, ikon="info", warna="redup", judul=""):
        """Card with a text of several lines."""
        u = self.u
        isi = self.bungkus(s, 26, 400, self.W - u(56 + 34 + 60 + 34))
        h = u(52) + u(37) * len(isi) + (u(42) if judul else 0)
        im = self.kanvas(h + u(10))
        self.kotak(im, u(28), u(5), self.W - u(56), h, u(32), "kartu")
        self.ikon(im, u(58), u(28), ikon, 38, warna)
        y = u(47)
        if judul:
            self.teks(im, u(116), y, judul, 29, tebal=600, maks=self.W - u(180))
            y += u(42)
        for b in isi:
            self.teks(im, u(116), y, b, 26, "redup")
            y += u(37)
        return im

    # ---------- details ----------
    def identitas(self, g, avatar):
        u = self.u
        im = self.kanvas(u(196))
        self.kotak(im, u(28), u(6), self.W - u(56), u(182), u(40), "kartu")
        im.paste(avatar, (u(60), u(33)), avatar)
        x, m = u(216), self.W - u(216) - u(60)
        self.teks(im, x, u(62), g["nama"], 40, tebal=700, maks=m)
        self.teks(im, x, u(106), g["pkg"] or {"chroot": "Linux program inside the chroot", "kernel": "Threads of the kernel", "ini": "cc-toolbox-taskmanager"}.get(g["jenis"], "Built-in system process"), 25, "redup", maks=m)
        ket, kw = self.keadaan(g)
        a = x + self.lencana(im, x, u(148), ket, kw, 21) + u(10)
        if g["jenis"] == "sistem":
            a += self.lencana(im, a, u(148), "System", "biru", 21) + u(10)
        a += self.lencana(im, a, u(148), f"UID {g['uid']}", "redup", 21) + u(10)
        p = self.lock(g)
        if p and a + self.lebar_teks(p[0], 19) + u(20) < self.W - u(50):
            self.lencana(im, a, u(148), p[0], p[1], 19, p[2])
        return im

    def dampak(self, g, nilai, tingkat, jam, alasan, saran):
        """Half ring with the score, and the reasons for it."""
        u = self.u
        lebar = self.W - u(56 + 68 + 36)
        isi = [self.bungkus(a, 26, 400, lebar) for a in alasan]
        n = sum(map(len, isi))
        ss = self.bungkus(saran, 26, 600, lebar + u(36))
        h = u(262) + u(37) * n + u(10) * len(isi) + u(22) + u(37) * len(ss)
        im = self.kanvas(h + u(10))
        self.kotak(im, u(28), u(5), self.W - u(56), h, u(40), "kartu")
        wr = WARNA_TINGKAT[tingkat[0]]
        self.cincin(im, u(190), u(168), u(118), u(20), nilai / 100, wr, 180, 180)
        self.teks(im, u(190), u(138), str(nilai), 62, tebal=700, tengah=True)
        self.teks(im, u(190), u(190), "out of 100", 22, "redup", tengah=True)
        x = u(352)
        self.teks(im, x, u(64), "Battery load now", 26, "redup")
        self.teks(im, x, u(114), tingkat[1], 52, wr, 700)
        self.teks(im, x, u(168), f"{persen(g['porsi'])} of the current now", 28, tebal=600, maks=self.W - x - u(60))
        self.teks(im, x, u(206), f"≈ {ang(g['ma'], 1)} mA · {ang(jam, 2)}% per hour", 25, "redup", maks=self.W - x - u(60))
        y = u(268)
        for b in isi:
            self.kotak(im, u(64), y - u(6), u(12), u(12), u(6), wr)
            for s in b:
                self.teks(im, u(98), y, s, 26, "teks")
                y += u(37)
            y += u(10)
        y += u(14)
        for s in ss:
            self.teks(im, u(62), y, s, 26, "aksen", 600)
            y += u(37)
        return im

    def ubin(self, daftar):
        """Tiles with numbers, two per row: [(icon, title, value, note, colour)]."""
        u = self.u
        baris = (len(daftar) + 1) // 2
        im = self.kanvas(u(160) * baris + u(6))
        lw = (self.W - u(56) - u(14)) / 2
        for i, (ik, s, v, k, wr) in enumerate(daftar):
            x, y = u(28) + (i % 2) * (lw + u(14)), u(6) + u(160) * (i // 2)
            self.kotak(im, x, y, lw, u(148), u(32), "kartu")
            self.ikon(im, x + u(26), y + u(24), ik, 32, wr)
            self.teks(im, x + u(70), y + u(41), s, 25, "redup", maks=lw - u(90))
            self.teks(im, x + u(26), y + u(84), v, 36, tebal=700, maks=lw - u(48))
            self.teks(im, x + u(26), y + u(121), k, 22, "redup", maks=lw - u(48))
        return im

    def tombol(self, w, s, gaya="biasa", h=112):
        u = self.u
        im = self.kanvas(u(h), w)
        dasar, wr = {"bahaya": (campur(self.c["latar"], self.c["merah"], 0.2), "merah"), "yakin": ("merah", "#FFFFFF"),
                     "utama": ("aksen", "diatas"), "mati": ("kartu", "abu")}.get(gaya, ("kartu2", "teks"))
        self.kotak(im, u(6), u(10), w - u(12), u(h - 20), u(30), dasar)
        self.teks(im, w / 2, u(h / 2), s, 29, wr, 600, tengah=True, maks=w - u(40))
        return im

    # ---------- settings ----------
    def saklar(self, ikon, s, ket, nyala, mati=False):
        u = self.u
        isi = self.bungkus(ket, 24, 400, self.W - u(56 + 100 + 160))
        h = u(84) + u(33) * len(isi)
        im = self.kanvas(h + u(12))
        self.kotak(im, u(28), u(6), self.W - u(56), h, u(32), "kartu")
        self.ikon(im, u(56), u(34), ikon, 40, "abu" if mati else "aksen" if nyala else "redup")
        self.teks(im, u(122), u(54), s, 31, "redup" if mati else "teks", 600, maks=self.W - u(330))
        for i, b in enumerate(isi):
            self.teks(im, u(122), u(96) + u(33) * i, b, 24, "redup")
        x, y = self.W - u(28 + 34 + 92), h / 2 - u(20)
        aktif = nyala and not mati
        self.kotak(im, x, y, u(92), u(52), u(26), "aksen" if aktif else "garis")
        self.kotak(im, x + (u(46) if aktif else u(6)), y + u(6), u(40), u(40), u(20), "#FFFFFF" if aktif or not self.gelap else "abu")
        return im

    def riwayat_atas(self, judul, besar, ket, bagian):
        """Summary card of the Battery page: large number + bar of components + legend."""
        u = self.u
        isi = [b for b in bagian if b[1] > 0]
        tot = sum(b[1] for b in isi) or 1
        baris = (len(isi) + 1) // 2
        kk = self.bungkus(ket, 25, 400, self.W - u(124))
        h = u(150) + u(35) * len(kk) + (u(54) + u(40) * baris if isi else 0)
        im = self.kanvas(h + u(12))
        self.kotak(im, u(28), u(6), self.W - u(56), h, u(40), "kartu")
        x, w = u(62), self.W - u(124)
        self.teks(im, x, u(48), judul, 26, "redup", maks=w)
        self.teks(im, x, u(100), besar, 46, tebal=700, maks=w)
        y = u(148)
        for b in kk:
            self.teks(im, x, y, b, 25, "redup")
            y += u(35)
        if isi:
            self.bertumpuk(im, x, y, w, u(24), [(b[1], b[2]) for b in isi])
            y += u(56)
            for i, (s, v, wr) in enumerate(isi):
                a, b = x + w / 2 * (i % 2), y + u(40) * (i // 2)
                self.kotak(im, a, b - u(8), u(16), u(16), u(8), wr)
                l = self.teks(im, a + u(28), b, s, 25, "redup", maks=w / 2 - u(130))
                self.teks(im, a + u(40) + l, b, f"{ang(100 * v / tot, 0)}%", 25, tebal=600)
        return im

    def baris_riwayat(self, g, avatar, porsi, jumlah, ket, bagian, terbesar, tingkat):
        """One app on the Battery page: the length of the bar is its share, the colours are the causes."""
        u = self.u
        im = self.kanvas(u(152))
        w = self.W - u(56)
        self.kotak(im, u(28), u(5), w, u(142), u(34), "kartu")
        im.paste(avatar, (u(54), u(30)), avatar)
        kanan, x = u(28) + w - u(30), u(172)
        wr = WARNA_TINGKAT[tingkat[0]]
        a = self.teks(im, kanan, u(48), persen(porsi), 38, wr, 700, kanan=True)
        b = self.teks(im, kanan, u(88), jumlah, 23, "redup", kanan=True)
        m = kanan - max(a, b) - u(24) - x
        self.teks(im, x, u(46), g["nama"], 31, tebal=600, maks=m)
        self.teks(im, x, u(84), ket, 23, "redup", maks=m)
        lb = kanan - x
        self.kotak(im, x, u(112), lb, u(13), u(7), "kartu2")
        p = max(u(13), lb * porsi / terbesar) if terbesar else 0
        if p:
            self.bertumpuk(im, x, u(112), p, u(13), [(v, wb) for _, v, wb in bagian])
        return im

    # ---------- log ----------
    def grafik(self, im, x, y, w, h, titik):
        """Battery level over time [(t, level, screen on, charging)] with bands for screen (yellow) and charger (green)."""
        u, c = self.u, self.c
        x, y, w, h = (round(v) for v in (x, y, w - u(66), h))
        t0, t1 = titik[0][0], max(titik[-1][0], titik[0][0] + 1)
        lv = [p[1] for p in titik]
        lo, hi = max(0, min(lv) - 3), min(100, max(lv) + 3)
        if hi - lo < 12:
            lo, hi = max(0, hi - 12), max(12, hi)
        k, d = 2, ImageDraw.Draw(im)
        for i in range(3):
            yy = y + round((h - 1) * i / 2)
            d.line((x, yy, x + w, yy), fill=rgb(c["garis"]) if i == 2 else campur(c["kartu"], c["garis"], 0.55), width=u(2))
        px = lambda t: (t - t0) / (t1 - t0) * w
        pita = {2: [], 3: []}
        for a, b in zip(titik, titik[1:]):
            for i in pita:
                if a[i]:
                    if pita[i] and px(a[0]) - pita[i][-1][1] < 1.5:
                        pita[i][-1][1] = px(b[0])
                    else:
                        pita[i].append([px(a[0]), px(b[0])])
        for i, wr in ((3, "hijau"), (2, "kuning")):
            for a, b in pita[i]:
                if i == 3:
                    self.kotak(im, x + a, y, max(u(3), b - a), h, 0, campur(c["kartu"], c[wr], 0.14))
                self.kotak(im, x + a, y + h + u(8 if i == 2 else 20), max(u(3), b - a), u(8), u(4), wr)
        q = [(px(p[0]) * k, (h - 1) * k * (1 - (p[1] - lo) / (hi - lo))) for p in titik]
        m = Image.new("L", (w * k, h * k), 0)
        ImageDraw.Draw(m).polygon([(q[0][0], h * k), *q, (q[-1][0], h * k)], fill=255)
        grad = Image.linear_gradient("L").resize((w * k, h * k)).point(lambda v: (255 - v) * 95 // 255)
        im.paste(rgb(c["aksen"]), (x, y), Image.composite(grad, Image.new("L", m.size, 0), m).resize((w, h), Image.BOX))
        m = Image.new("L", (w * k, h * k), 0)
        ImageDraw.Draw(m).line(q, fill=255, width=max(2, u(5)) * k, joint="curve")
        im.paste(rgb(c["aksen"]), (x, y), m.resize((w, h), Image.BOX))
        for i, v in enumerate((hi, (hi + lo) / 2, lo)):
            self.teks(im, x + w + u(66), y + h * i / 2, f"{v:.0f}%", 21, "redup", kanan=True)

    def drain_atas(self, r, judul, vonis, warna):
        """Report card: used charge, curve, screen on / off / awake, and where it went."""
        u, W = self.u, self.W
        ada = len(r["curve"]) > 1
        bag = [b for b in (("Screen", r["screen"], "kuning"), ("Apps", r["apps_mah"], "biru"), ("Modem, standby, other", r["rest"], "abu")) if b[1] > 0]
        h = u(228) + (u(246) if ada else 0) + u(150) + (u(74) if bag else 0)
        im = self.kanvas(h + u(12))
        x0, w = u(28), W - u(56)
        self.kotak(im, x0, u(6), w, h, u(40), "kartu")
        x, lb, kanan = x0 + u(34), w - u(68), x0 + w - u(34)
        dur, pct = max(1, r["t1"] - r["t0"]), 100 * r["used"] / r["cap"]
        beda = tanggal(r["t0"]) != tanggal(r["t1"])
        a = self.teks(im, kanan, u(48), (f"{tanggal(r['t0'])} " if beda else "") + f"{jam(r['t0'])} – {jam(r['t1'])}", 26, "redup", kanan=True)
        self.teks(im, x, u(48), judul, 26, "redup", maks=lb - a - u(20))
        a = self.teks(im, x, u(108), f"{persen(pct)}", 62, tebal=700)
        self.teks(im, x + a + u(20), u(94), f"used in {lama(dur)}", 28, tebal=600, maks=lb - a - u(20))
        self.teks(im, x + a + u(20), u(130), f"{ang(r['used'], 0)} mAh" + (f" · charged {ang(r['charged'], 0)} mAh in between" if r["charged"] > 20 else
                  f" · {ang(pct * 3600 / dur, 1)}% per hour"), 25, "redup", maks=lb - a - u(20))
        self.kotak(im, x, u(166), lb, u(50), u(18), campur(self.c["kartu"], self.c[warna], 0.16))
        self.ikon(im, x + u(14), u(175), "awas" if warna != "hijau" else "perisai", 32, warna)
        self.teks(im, x + u(58), u(191), vonis, 26, warna, 600, maks=lb - u(74))
        y = u(242)
        if ada:
            self.grafik(im, x, y, lb, u(164), r["curve"])
            y += u(218)
            a = x
            for wr, s in (("aksen", "Battery level"), ("kuning", "Screen on"), ("hijau", "Charging")):
                self.kotak(im, a, y - u(7), u(14), u(14), u(7), wr)
                a += self.teks(im, a + u(22), y, s, 22, "redup") + u(52)
            y += u(28)
        w3, off = (lb - u(24)) / 3, max(1, r["off_s"])
        for i, (s, v, k) in enumerate((
                ("Screen on", lama(r["on_s"]), f"{ang(r['on_mah'], 0)} mAh" + (f" · {ang(360000 * r['on_mah'] / r['cap'] / r['on_s'], 1)}%/h" if r["on_s"] > 60 else "")),
                ("Screen off", lama(r["off_s"]), f"{ang(r['off_mah'], 0)} mAh" + (f" · {ang(360000 * r['off_mah'] / r['cap'] / off, 1)}%/h" if off > 60 else "")),
                ("Awake, screen off", f"{ang(100 * r['awake_s'] / off, 0)}%", lama(r["awake_s"])))):
            a = x + i * (w3 + u(12))
            self.kotak(im, a, y, w3, u(124), u(24), "kartu2")
            self.teks(im, a + u(18), y + u(28), s, 22, "redup", maks=w3 - u(30))
            self.teks(im, a + u(18), y + u(64), v, 31, "oranye" if i == 2 and r["awake_s"] > 0.3 * off else "teks", 700, maks=w3 - u(30))
            self.teks(im, a + u(18), y + u(100), k, 21, "redup", maks=w3 - u(30))
        y += u(150)
        if bag:
            self.bertumpuk(im, x, y, lb, u(20), [(b[1], b[2]) for b in bag])
            tot, a = sum(b[1] for b in bag), x
            for s, v, wr in bag:
                self.kotak(im, a, y + u(40), u(14), u(14), u(7), wr)
                a += self.teks(im, a + u(22), y + u(47), f"{s} {ang(100 * v / tot, 0)}%", 22, "redup") + u(48)
        return im

    def baris_drain(self, g, avatar, a, sebab, bagian, terbesar, vonis):
        """One suspect: how much it used in the background, why, and the verdict."""
        u = self.u
        im = self.kanvas(u(190))
        w = self.W - u(56)
        self.kotak(im, u(28), u(5), w, u(180), u(34), "kartu")
        im.paste(avatar, (u(54), u(32)), avatar)
        kanan, x = u(28) + w - u(30), u(172)
        wr = ("hijau", "kuning", "merah")[a["level"]]
        l1 = self.teks(im, kanan, u(50), f"{ang(a['mah'], 1 if a['mah'] < 99.95 else 0)} mAh", 34, wr if a["level"] else "teks", 700, kanan=True)
        l2 = self.lebar_teks(vonis, 20) + u(20)
        self.lencana(im, kanan - l2, u(98), vonis, wr, 20, a["level"] == 2)
        m = kanan - max(l1, l2) - u(24) - x
        self.teks(im, x, u(46), g["nama"], 31, tebal=600, maks=m)
        baris = [""]
        for s in sebab:
            t = f"{baris[-1]} · {s}" if baris[-1] else s
            if baris[-1] and self.lebar_teks(t, 23, 400) > m:
                baris.append(s)
            else:
                baris[-1] = t
        for i, s in enumerate(baris[:2]):
            self.teks(im, x, u(84) + u(30) * i, s, 23, "redup", maks=m)
        lb = kanan - x - u(104)
        self.kotak(im, x, u(148), lb, u(13), u(7), "kartu2")
        p = max(u(13), lb * a["mah"] / terbesar) if terbesar else 0
        if p:
            self.bertumpuk(im, x, u(148), p, u(13), [(v, wb) for v, wb in bagian])
        self.teks(im, kanan, u(154), f"score {a['score']}", 21, "redup", kanan=True)
        return im

    def baris_log(self, ikon, warna, s, ket, waktu, buka=False):
        """One entry of the event log."""
        u = self.u
        im = self.kanvas(u(124))
        w = self.W - u(56)
        self.kotak(im, u(28), u(5), w, u(114), u(28), "kartu")
        self.kotak(im, u(50), u(28), u(68), u(68), u(22), campur(self.c["kartu"], self.c[warna], 0.18))
        self.ikon(im, u(66), u(44), ikon, 36, warna)
        kanan = u(28) + w - u(26) - (u(36) if buka else 0)
        if buka:
            self.ikon(im, kanan + u(8), u(47), "lanjut", 30, "redup")
        a = self.teks(im, kanan, u(44), waktu, 23, "redup", kanan=True)
        self.teks(im, u(142), u(44), s, 27, tebal=600, maks=kanan - a - u(166))
        self.teks(im, u(142), u(82), ket, 23, "redup", maks=kanan - u(150))
        return im
