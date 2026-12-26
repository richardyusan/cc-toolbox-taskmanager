"""The part of the termuxgui API that Task Manager uses, on top of the app's own window (MainActivity.java) instead of the Termux:GUI plugin."""
import json

jendela = None                                            # the MainActivity, set by apk_main.py


class Event:
    click, text, refresh, back, start, resume, stop, config, destroy = (
        "click", "text", "refresh", "back", "start", "resume", "stop", "config", "destroy")

    def __init__(self, type, value):
        self.type, self.value = type, value


class Connection:
    def __init__(self):
        self.j = jendela

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def toast(self, teks, long=False):
        self.j.toast(str(teks), bool(long))

    def events(self):
        while True:
            d = json.loads(self.j.tunggu())               # blocks without using the CPU
            yield Event(d["type"], d)


class Activity:
    aid = 0

    def __init__(self, c, lockscreen=False):
        self.c, self.j = c, c.j

    def interceptbackbutton(self, ya):
        self.j.tahanKembali(bool(ya))

    def settaskdescription(self, label, ikon):
        pass                                              # label and icon come from the manifest

    def settheme(self, bar, utama, latar, teks, aksen):
        self.j.tema(*(x - (1 << 32) if x >> 31 else x for x in (bar, utama, latar, aksen)))

    def getconfiguration(self):
        return json.loads(self.j.konfigurasi())

    def hidesoftkeyboard(self):
        self.j.tutupPapanKetik()

    def finish(self):
        self.j.selesai()


class View:
    JENIS = ""

    def __init__(self, a, parent=None, **opsi):
        self.a, self.j = a, a.j
        self.id = self.j.buat(self.JENIS, parent.id if parent else -1, json.dumps(opsi))

    def delete(self):
        self.j.hapus(self.id)

    def setvisibility(self, v):
        self.j.tampak(self.id, v)

    def setlinearlayoutparams(self, berat, posisi=None):
        self.j.berat(self.id, float(berat))

    def setheight(self, t, px=False):
        self.j.ukuran(self.id, -9, t, bool(px))

    def setdimensions(self, w, h, px=False):
        self.j.ukuran(self.id, w, h, bool(px))

    def setmargin(self, m, sisi=None):
        self.j.tepi(self.id, m, sisi or "")

    def getdimensions(self):
        return list(self.j.dimensi(self.id))

    def sendclickevent(self, ya):
        self.j.kirimKlik(self.id, bool(ya))

    def focus(self, papan_ketik=False):
        self.j.fokus(self.id, bool(papan_ketik))


class LinearLayout(View):
    JENIS = "linear"

    def __init__(self, a, parent=None, vertical=True):
        super().__init__(a, parent, vertical=vertical)


class EditText(View):
    JENIS = "edit"

    def __init__(self, a, teks="", parent=None, singleline=False):
        super().__init__(a, parent, text=teks, singleline=singleline)

    def settext(self, teks):
        self.j.teks(self.id, teks)

    def settextcolor(self, w):
        self.j.warnaTeks(self.id, w - (1 << 32) if w >> 31 else w)

    def settextsize(self, sp):
        self.j.ukuranTeks(self.id, float(sp))

    def sendtextevent(self, ya):
        self.j.kirimTeks(self.id, bool(ya))


class SwipeRefreshLayout(View):
    JENIS = "tarik"

    def setrefreshing(self, ya):
        self.j.menyegarkan(self.id, bool(ya))


class NestedScrollView(View):
    JENIS = "gulung"

    def getscrollposition(self):
        return list(self.j.posisi(self.id))

    def setscrollposition(self, x, y, halus=True):
        self.j.gulirKe(self.id, x, y, bool(halus))


class Buffer:
    """An image that is drawn again in place."""

    def __init__(self, c, w, h):
        self.j, self.mem = c.j, bytearray(w * h * 4)
        self.id = self.j.buatPeta(w, h)

    def blit(self):
        self.j.isiPeta(self.id, bytes(self.mem))


class ImageView(View):
    JENIS = "gambar"

    def setimage(self, png):
        self.j.gambar(self.id, bytes(png))

    def setbuffer(self, b):
        self.j.pakaiPeta(self.id, b.id)

    def refresh(self):
        self.j.segarkan(self.id)
