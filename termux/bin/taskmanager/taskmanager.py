#!/data/data/com.termux/files/usr/bin/python
"""Task Manager for Termux:GUI. This window only draws (tm_lukis.py) and handles touches; the numbers come from tm_data.py,
started once through su (root mode) or plainly. It refreshes only while the window is visible.

One worker thread makes every change to the screen; other threads only put jobs in its queue.

For demos and tests: TM_HOME = other home folder for settings and cache, TM_COLLECTOR = other collector script (no su)."""
import array, base64, json, os, queue, shlex, signal, socket, subprocess, sys, threading, time, traceback
sys.dont_write_bytecode = True
SINI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SINI)
import termuxgui as tg
import termuxgui.msg as tg_msg
import tm_drain, tm_lukis
from tm_daya import TINGKAT, dampak
from tm_lukis import ang, jam, jamak, lama, persen, tanggal, ukuran

RUMAH = os.environ.get("TM_HOME") or os.path.expanduser("~")
PENGUMPUL = os.environ.get("TM_COLLECTOR")
SETELAN, SIMPAN = os.path.join(RUMAH, ".config/cc-taskmanager.json"), os.path.join(RUMAH, ".cache/cc-taskmanager")
POTRET, JURNAL, LANJUT = (os.path.join(SIMPAN, x) for x in ("potret.json", "journal.json", "resume.json"))
BAWAAN = {"root": True, "sistem": False, "kernel": False, "jeda": 3, "tema": "ikut", "urut": "baterai", "tutup": 1}
INDUK = os.environ.get("TM_HOST") or "Termux"             # the app this runs in: Termux, or the APK (android/)
UJI = os.environ.get("TM_UJI") == "1"                     # show above the lock screen (tests only)
HILANG, TAMPAK = 0, 2
TAB = (("aplikasi", "Apps", "aplikasi"), ("proses", "Processes", "daftar"), ("baterai", "Battery", "baterai"), ("log", "Log", "log"))
URUT = (("baterai", "Battery"), ("cpu", "CPU"), ("ram", "RAM"), ("wake", "Wake"), ("nama", "Name"))
TIDUR = 10                                                # seconds hidden until the collector is stopped
MINIMAL = 300                                             # a report covers at least this many seconds
KOMPONEN = {"cpu": ("CPU", "biru"), "screen": ("Screen", "kuning"), "wakelock": ("Wake lock", "oranye"),
            "sensors": ("Sensors", "hijau"), "camera": ("Camera", "merah")}
BAGIAN = (("cpu", "biru"), ("awake", "oranye"), ("radio", "ungu"), ("gps", "hijau"))
NAMA_UID = {0: "Root, kernel and chroot", 1000: "Android System", 1001: "Phone (modem)", 1002: "Bluetooth", 1003: "Display (graphics)",
            1010: "Wi-Fi", 1013: "Media", 1020: "mDNS", 1021: "GPS", 1027: "NFC", 1036: "System log (logd)",
            1041: "Audio server", 1046: "Media codecs", 1047: "Camera server", 1051: "DNS", 1073: "Network", 2000: "Shell / ADB"}
HALAMAN = 20                                              # rows per page


def log(*a):
    print(time.strftime("%T"), *a, flush=True)


def baca_json(p, bawaan):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return bawaan


def tulis_json(p, d):
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".baru", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(p + ".baru", p)
    except OSError as e:
        log("cannot save", p, e)


def _terima(s, n, fd=None):
    """Read exactly n bytes. The original in termuxgui spins forever (100% CPU) once the plugin is gone; this one raises."""
    b = b""
    while len(b) < n:
        x, tambahan, _, _ = s.recvmsg(n - len(b), socket.CMSG_LEN(4))
        if not x:
            raise ConnectionError("lost the connection to Termux:GUI")
        b += x
        for lv, tipe, isi in tambahan:
            if lv == socket.SOL_SOCKET and tipe == socket.SCM_RIGHTS:
                fds = array.array("i", isi[:len(isi) // 4 * 4])
                for f in fds:                             # the plugin attaches the fd of the last buffer to every reply
                    os.close(f) if fd is None else fd.append(f)
    return b


def _baca_pesan(s):
    return json.loads(_terima(s, int.from_bytes(_terima(s, 4), "big")))


def _baca_pesan_fd(s):
    fd = []
    isi = json.loads(_terima(s, int.from_bytes(_terima(s, 4, fd), "big"), fd))
    for f in fd[:-1]:                                     # older ones belong to earlier buffers
        os.close(f)
    return isi, (fd[-1] if fd else None)


tg_msg.read_msg, tg_msg.read_msg_fd = _baca_pesan, _baca_pesan_fd


def perintah_root(skrip):
    if INDUK == "Termux":
        env = f"PREFIX={os.environ.get('PREFIX', '')} HOME={RUMAH} PATH=/system/bin:/system/xbin"
        return ["su", "-c", f"exec /system/bin/env {env} {shlex.join(skrip)}"]
    # the APK: no `env`, because the path of an installed app contains "=" and env would take it for a variable; and through a shell, because
    # Android hides su until root is allowed (the shell then ends, which counts as denied)
    env = {"HOME": RUMAH, "PATH": "/system/bin:/system/xbin", **json.loads(os.environ["TM_ENV"])}
    ekspor = " ".join(f"{k}={shlex.quote(v)}" for k, v in env.items())
    return ["/system/bin/sh", "-c", "exec su -c " + shlex.quote(f"export {ekspor}; exec {shlex.join(skrip)}")]


class Mesin:
    """The collector process (tm_data.py) and the JSON conversation with it."""

    def __init__(self, root, antre):
        self.root, self.antre, self.n, self.tunggu, self.siap = root, antre, 0, {}, False
        self.mulai = time.monotonic()
        skrip = [sys.executable, PENGUMPUL or os.path.join(SINI, "tm_data.py"), "--layani"]
        if root and not PENGUMPUL:
            skrip = perintah_root(skrip)
        self.p = subprocess.Popen(skrip, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=sys.stderr, start_new_session=True)
        threading.Thread(target=self._baca, daemon=True).start()

    def _baca(self):
        for br in self.p.stdout:
            try:
                d = json.loads(br)
            except ValueError:
                continue
            self.antre.put(("jawab", self, d["id"], d["r"]))
        self.p.wait()
        self.antre.put(("mesin_mati", self))

    def minta(self, cmd, lanjut, **kw):
        self.n += 1
        self.tunggu[self.n] = (lanjut, time.monotonic())
        try:
            self.p.stdin.write((json.dumps({"id": self.n, "cmd": cmd, **kw}) + "\n").encode())
            self.p.stdin.flush()
        except (OSError, ValueError):
            self.tunggu.pop(self.n, None)

    def tutup(self):
        self.tunggu.clear()
        try:
            self.p.stdin.close()                          # the collector ends by itself when stdin closes
        except OSError:
            pass
        if not self.root:
            try:
                self.p.terminate()
            except OSError:
                pass


class Gambar:
    """One ImageView, drawn again only when its content (kunci) changed. cepat = through shared memory, for images that change
    often: no PNG encoding and decoding, so far less CPU."""

    def __init__(self, app, induk, aksi=None, cepat=False):
        self.cepat, self.buf = cepat, None
        app.semua.append(self)
        self.app, self.aksi, self.lama, self.ganti = app, None, None, 0.0
        self.kunci, self.ukuran, self.nampak = None, None, True
        self.v = tg.ImageView(app.a, induk)
        self.v.setlinearlayoutparams(0)
        self.atur(aksi)
        if aksi:
            self.v.sendclickevent(True)
            app.sentuh[self.v.id] = self

    def atur(self, aksi):
        if aksi != self.aksi:
            self.lama, self.aksi, self.ganti = self.aksi, aksi, time.monotonic()

    def isi(self, kunci, buat):
        if kunci != self.kunci:
            im = buat()
            if not (self.cepat and self.app.buffer_bisa and self.lewat_memori(im)):
                self.v.setimage(tm_lukis.png(im))
            if im.size != self.ukuran:
                self.v.setdimensions(im.width, im.height, True)
                self.ukuran = im.size
            self.kunci = kunci
        self.tampil(True)

    def lewat_memori(self, im):
        """Buffers are never deleted, only returned to app.bebas for reuse: in Termux:GUI 0.1.6 deleting the newest buffer
        kills the connection (its closed fd is still sent along with the next reply)."""
        baru = self.buf is None or im.size != self.buf[0]
        if baru:
            self.lepas()
            sisa = self.app.bebas.get(im.size)
            try:
                self.buf = (im.size, sisa.pop() if sisa else tg.Buffer(self.app.c, *im.size))
            except (RuntimeError, OSError, ValueError, TypeError) as e:
                if isinstance(e, ConnectionError):
                    raise
                log("shared memory is not available:", e)
                self.app.buffer_bisa = False
                return False
        b = self.buf[1]
        b.mem[:] = im.convert("RGBA").tobytes()
        b.blit()
        self.v.setbuffer(b) if baru else self.v.refresh()
        return True

    def lepas(self):
        if self.buf:
            self.app.bebas.setdefault(self.buf[0], []).append(self.buf[1])
            self.buf = None

    def tampil(self, ya):
        if ya != self.nampak:
            self.v.setvisibility(TAMPAK if ya else HILANG)
            self.nampak = ya


class Kolam:
    """Rows that are reused: their content is replaced in place, so the scroll position never jumps."""

    def __init__(self, app, induk, cepat=True):
        self.app, self.induk, self.b, self.cepat = app, induk, [], cepat

    def isi(self, daftar):
        """daftar = [(action, key, drawing function)]"""
        for i, (aksi, kunci, buat) in enumerate(daftar):
            if i == len(self.b):
                self.b.append(Gambar(self.app, self.induk, aksi or ("diam",), self.cepat))
            self.b[i].atur(aksi)
            self.b[i].isi(kunci, buat)
        for g in self.b[len(daftar):]:
            g.tampil(False)


class App:
    def __init__(self, c):
        self.c, self.q, self.sentuh = c, queue.Queue(), {}
        self.set = {**BAWAAN, **{k: v for k, v in baca_json(SETELAN, {}).items() if k in BAWAAN}}
        self.info = baca_json(os.path.join(SIMPAN, "nama.json"), {})
        self.info_kotor, self.info_diminta, self.png, self.avatar = False, set(), {}, {}
        self.tab, self.hal, self.kunci_rinci, self.yakin = "aplikasi", "utama", None, None
        self.cari, self.cari_buka = "", False
        self.batas = {t[0]: HALAMAN for t in TAB}
        self.d, self.halus, self.r_cpu, self.r_ma = None, {}, [], []
        self.riwayat, self.pss = None, {}
        self.potret, self.potret_ada = None, False        # snapshot of the last run
        self.jurnal = {"reports": [], "events": [], **baca_json(JURNAL, {})}
        self.laporan = self.laporan_kini = self.laporan_t = None      # shown report, current report, its start in the journal
        self.bagian, self.berat = "laporan", {}
        self.jeda = self.sibuk = False
        self.tampak, self.hidup, self.berikut, self.minta_t = True, True, 0.0, 0.0
        self.sembunyi, self.lelap = 0.0, False            # hidden since; collector stopped because of that
        x = baca_json(LANJUT, {})                         # closed itself a short while ago: go on with the same page
        if 0 <= time.time() - x.get("t", 0) < 3600 and x.get("tab") in self.batas:
            self.tab = x["tab"]
        if x:
            os.remove(LANJUT)
        self.ditolak, self.mati, self.gulir, self.pesan = False, 0, 0, ""
        a = self.a = tg.Activity(c, lockscreen=True) if UJI else tg.Activity(c)
        a.interceptbackbutton(True)
        try:
            with open(os.path.join(SINI, "icon.png"), "rb") as f:
                self.png[""] = f.read()
            a.settaskdescription("Task Manager", base64.b64encode(self.png[""]).decode())
        except OSError:
            pass
        self.mesin = Mesin(self.set["root"], self.q)
        self.akar, self.semua, self.bebas, self.buffer_bisa = None, [], {}, True
        self.bangun()

    # ---------- frame ----------
    def gelap(self):
        return self.set["tema"] == "gelap" or self.set["tema"] == "ikut" and bool(self.a.getconfiguration().get("dark_mode", True))

    def bangun(self):
        """Builds all views from scratch (at start, on a theme change, or when the screen is rotated)."""
        self.sentuh.clear()
        if self.akar:
            self.akar.delete()
            for g in self.semua:
                g.lepas()
        self.semua = []
        self.mode_gelap = self.gelap()
        w = tm_lukis.GELAP if self.mode_gelap else tm_lukis.TERANG
        argb = lambda h: 0xFF000000 | int(h[1:], 16)
        # status bar icons of Termux:GUI are always white, so the light theme gives the bar the accent colour
        self.a.settheme(argb(w["latar"] if self.mode_gelap else w["aksen"]), argb(w["latar"]), argb(w["latar"]), argb(w["teks"]), argb(w["aksen"]))
        a, self.akar = self.a, tg.LinearLayout(self.a)
        lebar = tinggi = 0
        for _ in range(20):
            lebar, tinggi = self.akar.getdimensions()
            if lebar > 200:
                break
            time.sleep(0.05)
        if lebar <= 200:
            k = a.getconfiguration()
            lebar, tinggi = (round(k[x] * k["density"]) for x in ("screenwidth", "screenheight"))
        self.lukis = tm_lukis.Lukis(lebar, min(lebar, max(tinggi, 600)) / 1080, self.mode_gelap)
        self.avatar.clear()

        def baris(induk):
            b = tg.LinearLayout(a, induk, vertical=False)
            b.setlinearlayoutparams(0)
            return b
        atas = baris(self.akar)
        self.g_kembali = Gambar(self, atas, ("kembali",))
        self.g_judul = Gambar(self, atas)
        self.g_cari, self.g_jeda, self.g_setelan = (Gambar(self, atas, (x,)) for x in ("cari", "jeda", "setelan"))
        self.kotak_cari = tg.EditText(a, self.cari, self.akar, singleline=True)
        self.kotak_cari.setlinearlayoutparams(0)
        self.kotak_cari.settextcolor(argb(w["teks"]))
        self.kotak_cari.settextsize(16)
        for sisi in ("left", "right"):
            self.kotak_cari.setmargin(round(28 * self.lukis.s / a.getconfiguration()["density"]), sisi)
        self.kotak_cari.sendtextevent(True)
        self.kotak_cari.setvisibility(TAMPAK if self.cari_buka else HILANG)
        self.tarik = tg.SwipeRefreshLayout(a, self.akar)
        self.tarik.setlinearlayoutparams(1)
        self.tarik.setheight(0)
        self.gulung = tg.NestedScrollView(a, self.tarik)
        isi = tg.LinearLayout(a, self.gulung)

        def kotak(tampil, induk=isi):
            k = tg.LinearLayout(a, induk)
            k.setlinearlayoutparams(0)
            if not tampil:
                k.setvisibility(HILANG)
            return k
        self.k = {h: kotak(h == self.hal) for h in ("utama", "rinci", "setelan")}
        u = self.k["utama"]
        self.g_tunggu, self.g_ringkas, self.g_neraca, self.g_lock, self.g_akses = (
            Gambar(self, u), Gambar(self, u, cepat=True), Gambar(self, u, cepat=True), Gambar(self, u, ("urut", "wake")), Gambar(self, u, ("akses",)))
        for g in (self.g_ringkas, self.g_neraca, self.g_lock, self.g_akses):
            g.tampil(False)
        sela = Gambar(self, u)
        sela.isi("sela", lambda: self.lukis.kanvas(self.lukis.u(8)))
        b = baris(u)
        self.g_tepi = Gambar(self, b)
        self.g_tab = {t[0]: Gambar(self, b, ("tab", t[0])) for t in TAB}
        b = self.b_urut = baris(u)
        if self.tab in ("baterai", "log"):
            b.setvisibility(HILANG)
        self.g_tepi2 = Gambar(self, b)
        self.g_urut = {x[0]: Gambar(self, b, ("urut", x[0])) for x in URUT}
        self.k_tab = {t[0]: kotak(t[0] == self.tab, u) for t in TAB}
        self.g_riwayat = Gambar(self, self.k_tab["baterai"])
        k = self.k_tab["log"]
        b = baris(k)
        self.g_tepi3 = Gambar(self, b)
        self.g_bagian = {x: Gambar(self, b, ("bagian", x)) for x in ("laporan", "kejadian")}
        self.g_laporan, self.g_curiga = Gambar(self, k), Gambar(self, k)
        self.kolam = {t[0]: Kolam(self, self.k_tab[t[0]]) for t in TAB}
        self.g_kaki = Gambar(self, u, ("lagi",))
        self.g_tutup = Gambar(self, u, ("setelan",))
        for g in (self.g_kaki, self.g_tutup, self.g_riwayat, self.g_laporan, self.g_curiga):
            g.tampil(False)
        r = self.k["rinci"]
        self.g_id, self.g_dampak, self.g_ubin = (Gambar(self, r, cepat=True) for _ in range(3))
        b = baris(r)
        self.g_tepi4 = Gambar(self, b)
        self.g_henti, self.g_info = Gambar(self, b, ("henti",)), Gambar(self, b, ("info_app",))
        self.g_proses = Gambar(self, r)
        self.k_proses, self.b_proses = kotak(True, r), []
        self.kolam_setelan = Kolam(self, self.k["setelan"], False)
        self.gambar()

    # ---------- worker ----------
    def jalan(self):
        """The worker thread, the only one that changes the screen."""
        kerja = None
        while self.hidup:
            try:
                kerja = None
                self.jadwal()
                kerja = self.q.get(timeout=max(0.02, self.sampai()))
                getattr(self, "k_" + kerja[0])(*kerja[1:])
            except queue.Empty:
                pass
            except ConnectionError as e:                  # the plugin died or the window is gone
                log(e)
                self.tutup()
                os._exit(0)
            except Exception as e:
                log("job", kerja and kerja[0], "failed:", repr(e))
                traceback.print_exc()
                time.sleep(0.1)

    def jadwal(self):
        kini = time.monotonic()
        if self.yakin and kini >= self.yakin[1]:
            self.yakin = None
            self.gambar()
        if self.sibuk and kini - self.minta_t > 25:       # the collector hangs: start it again
            log("the collector does not answer")
            self.ganti_mesin()
        if not self.tampak:
            if not self.lelap and kini - self.sembunyi >= TIDUR:
                self.tidur()
            if self.set["tutup"] and kini - self.sembunyi >= self.set["tutup"] * 60:
                self.pamit()
        if self.tampak and self.mesin.siap and not self.sibuk and self.berikut <= kini and (not self.jeda or not self.d):
            self.ambil()

    def sampai(self):
        """Seconds to sleep until there is something to do."""
        t = []
        if self.sibuk:
            t.append(self.minta_t + 25)
        elif self.tampak and self.mesin.siap and not self.jeda:
            t.append(self.berikut)
        if self.yakin:
            t.append(self.yakin[1])
        if not self.tampak:
            t += [self.sembunyi + TIDUR] * (not self.lelap) + [self.sembunyi + self.set["tutup"] * 60] * bool(self.set["tutup"])
        return min(t) - time.monotonic() if t else 3600

    def tidur(self):
        """Hidden: nobody looks at the numbers, so the collector (a root process) ends too."""
        self.lelap, self.sibuk = True, False
        self.mesin.siap = False
        self.mesin.tutup()
        log("hidden: collector stopped")

    def pamit(self):
        """Hidden for long: close completely. As long as a window exists the Termux:GUI plugin wakes up hundreds of times per second,
        and only closing the window stops that."""
        tulis_json(LANJUT, {"t": round(time.time()), "tab": self.tab})
        log("hidden for", self.set["tutup"], "min: closed")
        self.tutup()
        try:
            self.a.finish()
        finally:
            os._exit(0)

    def ambil(self):
        self.sibuk, self.minta_t = True, time.monotonic()
        self.berikut = self.minta_t + self.set["jeda"]
        pids = self.kunci_rinci if self.hal == "rinci" else "*" if self.tab == "proses" and self.hal == "utama" else None
        rinci = self.hal == "rinci"                       # the detail page must keep working when its group is hidden in the list
        self.mesin.minta("sampel", self.terima, sistem=self.set["sistem"] or rinci, kernel=self.set["kernel"] and self.set["sistem"],
                         pids=pids, gui=os.getpid())

    def k_jawab(self, mesin, n, r):
        if mesin is not self.mesin:
            return
        if n == 0:
            mesin.siap, self.berikut = True, 0.0
            log("collector ready, root =", r["root"])
            if mesin.root and not r["root"]:
                self.ditolak = True
            if not self.laporan_kini:
                self.minta_drain()
            if self.tab == "baterai":
                self.minta_riwayat()
            return
        lanjut, _ = mesin.tunggu.pop(n, (None, 0))
        if isinstance(r, dict) and r.get("galat"):
            log("collector error:", r["galat"])
        if lanjut:
            lanjut(r)

    def k_mesin_mati(self, mesin):
        if mesin is not self.mesin or not self.hidup or self.lelap:
            return
        if mesin.root and not mesin.siap:                 # no su, or permission denied
            log("root denied")
            self.ditolak = True
            self.mesin = Mesin(False, self.q)
            self.sibuk = False
            return
        self.mati += 1
        log("collector stopped, time", self.mati)
        if self.mati > 4:
            self.pesan = "The collector keeps stopping. See ~/.cache/cc-taskmanager/log.txt"
            self.sibuk = False
            self.gambar()
            return
        time.sleep(0.5 * self.mati)
        self.ganti_mesin()

    def ganti_mesin(self):
        self.mesin.tutup()
        self.sibuk, self.ditolak, self.halus, self.riwayat, self.laporan_kini = False, False, {}, None, None
        self.info_diminta.clear()
        self.r_cpu, self.r_ma = [], []
        self.mesin = Mesin(self.set["root"], self.q)

    # ---------- journal: drain reports and events ----------
    def minta_drain(self):
        if not self.potret_ada:
            self.potret, self.potret_ada = baca_json(POTRET, None), True
        biasa = tm_drain.baseline([x for x in self.jurnal["reports"] if x["t0"] != self.laporan_t])
        self.mesin.minta("drain", self.terima_drain, prev=self.potret, usual=biasa)

    def terima_drain(self, r):
        """The report since the last run. It joins the journal once it covers enough time; then the snapshot moves on too."""
        self.tarik.setrefreshing(False)
        if "report" not in r:
            self.laporan = self.laporan_kini = {"gagal": r.get("gagal") or r.get("galat") or "?"}
            self.gambar()
            return
        x, semua = r["report"], self.jurnal["reports"]
        if x["t1"] - x["t0"] >= MINIMAL:
            if self.laporan_t is None:                    # first answer of this session: from now on count from here
                tulis_json(POTRET, r["snap"])
            else:
                semua[:] = [y for y in semua if y["t0"] != self.laporan_t]
            semua[:] = [y for y in semua if y["t0"] != x["t0"]]
            semua.append({**x, "apps": x["apps"][:25]})
            del semua[:-20]
            self.laporan_t = x["t0"]
            tulis_json(JURNAL, self.jurnal)
        elif semua and (not self.laporan_kini or self.laporan_kini.get("lama")):
            x = {**semua[-1], "lama": True}               # reopened after a moment: the previous report says more
        elif self.potret is None:
            tulis_json(POTRET, r["snap"])
        self.laporan_kini = x
        if not (self.laporan or {}).get("pilih"):         # do not pull away an older report that is being read
            self.laporan = x
        self.gambar()

    def catat(self, jenis, nama, judul, ket, pkg="", ulang=6 * 3600):
        """Adds an event. The same event is not repeated within `ulang` seconds."""
        kini, e = round(time.time()), self.jurnal["events"]
        if ulang and any(x["nama"] == nama and x["k"] == jenis and kini - x["t"] < ulang for x in e):
            return
        e.append({"t": kini, "k": jenis, "nama": nama, "pkg": pkg, "judul": judul, "ket": ket})
        del e[:-200]
        tulis_json(JURNAL, self.jurnal)

    def awasi(self, r):
        """While the window is open: note wake locks that stay, and background apps that keep draining."""
        for g in r["grup"]:
            w = g.get("wl") or {}
            if w.get("cpu") and g["jenis"] != "ini" and (w["ms"] >= 60000 or not w["ms"]):
                n = self.berat[("wl", g["k"])] = self.berat.get(("wl", g["k"]), 0) + 1
                if w["ms"] or n == 20:                    # locks without a clock: after 20 samples in a row
                    self.catat("lock", g["nama"], f"{g['nama']} keeps the phone awake", ", ".join(w["cpu"][:2]) +
                               (f" · held for {lama(w['ms'] / 1000)}" if w["ms"] else " · kernel or native lock"), g["pkg"])
            else:
                self.berat.pop(("wl", g["k"]), None)
            if g["tingkat"][0] == 3 and g["jenis"] == "app" and g["adj"] > 100 and g["jam"] >= 1.5 and r["dt"]:
                n = self.berat[g["k"]] = self.berat.get(g["k"], 0) + 1
                if n == 5:
                    self.catat("drain", g["nama"], f"{g['nama']} drains in the background", f"≈ {ang(g['ma'], 0)} mA · {ang(g['jam'], 1)}% per hour · CPU {persen(g['cpu'])}", g["pkg"])
            else:
                self.berat.pop(g["k"], None)

    def terima(self, r):
        self.sibuk = False
        self.tarik.setrefreshing(False)
        if "grup" not in r:
            return
        if not r["dt"] and self.d and self.d["root"] == r["root"]:       # collector just restarted: keep the old numbers until it can compare
            self.berikut = time.monotonic() + 0.9
            return
        pertama = not self.d or self.d["root"] != r["root"]
        kap = r["neraca"]["kap"]
        baru = {}
        for g in r["grup"]:
            x = [g["cpu"], g["porsi"], g["ma"]]
            y = self.halus.get(g["k"])
            if y and not pertama:                         # smoothed, so the order does not jump around
                x = [a + (b - a) * 0.5 for a, b in zip(y, x)]
            baru[g["k"]] = x
            g["cpu"], g["porsi"], g["ma"] = x
            i = self.info.get(g["pkg"])
            g["nama"] = i["nama"] if i and i.get("nama") else g["nama"]
            g["nilai"], t, g["jam"] = dampak(g["ma"], kap, g["adj"], (g["wl"] or {}).get("cpu"), g["jenis"] == "ini")
            g["tingkat"] = (t, TINGKAT[t])
        self.halus = baru
        if r["dt"] and r["bat"].get("persen") is not None:
            self.r_cpu = (self.r_cpu + [r["cpu"]["persen"]])[-60:]
            self.r_ma = (self.r_ma + [r["neraca"]["total"]])[-60:]
        else:
            self.berikut = time.monotonic() + 0.9         # the first sample has nothing to compare with: take the second one soon
        self.d, self.mati = r, 0
        self.awasi(r)
        self.gambar()

    # ---------- names and icons ----------
    def rupa(self, g, uk=96):
        """The finished avatar, from the cache. If it is missing, ask the collector and use a letter for now."""
        pkg, i = g["pkg"], self.info.get(g["pkg"])
        if pkg and pkg not in self.info_diminta and self.mesin.siap:
            self.info_diminta.add(pkg)
            self.mesin.minta("info", self.terima_info, pkg=pkg, uk=144,
                             cap=i.get("cap") if i and (not i.get("ikon") or os.path.exists(os.path.join(SIMPAN, "ikon", pkg + ".png"))) else None)
        k = (pkg or g["jenis"], uk, i.get("cap") if i else "")
        if k not in self.avatar:
            if pkg and pkg not in self.png and i and i.get("ikon"):
                try:
                    with open(os.path.join(SIMPAN, "ikon", pkg + ".png"), "rb") as f:
                        self.png[pkg] = f.read()
                except OSError:
                    self.png[pkg] = b""
            self.avatar[k] = self.lukis.avatar(g, self.png.get(pkg) if pkg or g["jenis"] == "ini" else None, uk, bool(i and i.get("penuh")))
        return self.avatar[k], k

    def terima_info(self, r):
        if r.get("sama") or not r.get("pkg"):
            return
        pkg, isi = r["pkg"], base64.b64decode(r.get("ikon") or "")
        self.info[pkg] = {"nama": r["nama"], "cap": r["cap"], "ikon": bool(isi), "penuh": r.get("penuh", False)}
        self.png[pkg] = isi
        if isi:
            try:
                os.makedirs(os.path.join(SIMPAN, "ikon"), exist_ok=True)
                with open(os.path.join(SIMPAN, "ikon", pkg + ".png"), "wb") as f:
                    f.write(isi)
            except OSError:
                pass
        for g in (self.d or {}).get("grup", ()):
            if g["pkg"] == pkg and r["nama"]:
                g["nama"] = r["nama"]
        if not self.info_kotor:                           # icons arrive in bursts: draw and save only once
            self.info_kotor = True
            threading.Timer(0.35, lambda: self.q.put(("info_siap",))).start()

    def k_info_siap(self):
        self.info_kotor = False
        tulis_json(os.path.join(SIMPAN, "nama.json"), self.info)
        self.gambar()

    # ---------- drawing ----------
    def gambar(self):
        L, d = self.lukis, self.d
        W, u = L.W, L.u
        utama = self.hal == "utama"
        ikon = L.u(112)
        self.g_kembali.tampil(not utama)
        for g in (self.g_cari, self.g_jeda, self.g_setelan):
            g.tampil(utama)
        if utama:
            sub, wr = "Connecting…", "redup"
            if self.pesan:
                sub, wr = self.pesan, "merah"
            elif d:
                tiap = "paused" if self.jeda else f"every {self.set['jeda']} s"
                sub = f"{'Root mode' if d['root'] else 'No root'} · {jamak(d['nproses'], 'process')} · {tiap}"
            self.g_judul.isi(("u", sub, W), lambda: L.kepala(W - 3 * ikon - u(12), "Task Manager", sub, wr))
            self.g_cari.isi(self.cari_buka, lambda: L.tombol_ikon("cari", self.cari_buka))
            self.g_jeda.isi(self.jeda, lambda: L.tombol_ikon("main" if self.jeda else "jeda", self.jeda))
            self.g_setelan.isi(0, lambda: L.tombol_ikon("setelan"))
            self.gambar_utama()
        else:
            self.g_kembali.isi(0, lambda: L.tombol_ikon("kembali"))
            j = ("Details", "System and battery load") if self.hal == "rinci" else ("Settings", "Saved automatically")
            self.g_judul.isi(("h", j, W), lambda: L.kepala(W - ikon - u(20), *j))
            self.gambar_rinci() if self.hal == "rinci" else self.gambar_setelan()

    def gambar_utama(self):
        L, d, u = self.lukis, self.d, self.lukis.u
        W = L.W
        if d:
            self.g_tunggu.tampil(False)
            n = d["neraca"]
            self.g_ringkas.isi((d["t"],), lambda: L.ringkasan(d, self.r_cpu, self.r_ma))
            self.g_neraca.isi(tuple(round(n[x]) for x in ("total", "layar", "gpu", "cpu", "lain")) + (n["jam"], d["bat"].get("status")), lambda: L.neraca(d))
        else:
            s = "If you are asked for root permission, choose Allow." if self.set["root"] else "Reading processes…"
            self.g_tunggu.isi(s, lambda: L.catatan(s, "jam", "aksen", "Getting the data ready"))
        if d and d.get("lock") is not None:
            s = self.pemegang(d["lock"])
            self.g_lock.isi(s, lambda: L.strip(*s))
        else:
            self.g_lock.tampil(False)
        if self.ditolak or not self.set["root"]:
            s = (("Root denied", f"Allow root for {INDUK} in KernelSU or Magisk, then tap this card to try again. Until then only the processes of "
                  f"{INDUK} are visible.") if self.ditolak else
                 ("Running without root", f"Android only shows the processes of {INDUK}. Tap to turn on root mode."))
            self.g_akses.isi(s, lambda: L.catatan(s[1], "perisai", "kuning", s[0]))
        else:
            self.g_akses.tampil(False)
        tepi = lambda: L.kanvas(u(70), u(22))
        w3 = (W - u(44)) // len(TAB)
        self.g_tepi.isi(0, tepi)
        for k, s, ik in TAB:
            self.g_tab[k].isi((k == self.tab,), lambda k=k, s=s, ik=ik: L.segmen(w3, s, ik, k == self.tab))
        w4 = (W - u(46)) // len(URUT)
        self.g_tepi2.isi(0, tepi)
        for k, s in URUT:
            self.g_urut[k].isi((k == self.set["urut"],), lambda k=k, s=s: L.cip(w4, s, k == self.set["urut"]))
        if self.tab == "baterai":
            self.gambar_riwayat()
        elif self.tab == "log":
            self.gambar_log()
        elif d:
            self.gambar_daftar()

    def nama_pkg(self, pkg, uid=None):
        if uid is not None and uid % 100000 < 10000:
            return NAMA_UID.get(uid % 100000) or (self.info.get(pkg) or {}).get("nama") or pkg or f"UID {uid}"
        n = (self.info.get(pkg) or {}).get("nama") or pkg or f"UID {uid}"
        return n + f" (profile {uid // 100000})" if uid and uid >= 100000 else n

    def pemegang(self, lock):
        """Who keeps the phone awake right now -> arguments of Lukis.strip."""
        grup = {g["k"]: g["nama"] for g in self.d["grup"]}
        x = {"cpu": [], "screen": []}
        for k, pkg, tag, jenis, _ in lock:
            n = grup.get(k) or (self.nama_pkg(pkg) if pkg else tag)
            if n not in x[jenis]:
                x[jenis].append(n)
        if x["cpu"]:
            return "gembok", "oranye", f"{jamak(len(x['cpu']), 'wake lock holder')} right now", ", ".join(x["cpu"]) + (" · screen: " + ", ".join(x["screen"]) if x["screen"] else "")
        if x["screen"]:
            return "gembok", "kuning", "An app keeps the screen on", ", ".join(x["screen"])
        return "gembok", "hijau", "No wake lock right now", "Nothing keeps the phone awake: it can sleep when the screen is off"

    def cocok(self, *s):
        return not self.cari or any(self.cari in x.lower() for x in s)

    def kaki(self, sisa, tutup=None):
        L = self.lukis
        if sisa > 0:
            self.g_kaki.isi(("lagi", sisa), lambda: self.tengah(L.tombol(L.W - L.u(44), f"Show more ({sisa} left)")))
        else:
            self.g_kaki.tampil(False)
        if tutup and tutup[0]:
            s = f"{jamak(tutup[0], 'system process')} hidden: CPU {persen(tutup[1])}, battery {persen(tutup[2])}, RAM {ukuran(tutup[3])}. Tap to change."
            self.g_tutup.isi(s, lambda: L.catatan(s, "android", "biru"))
        else:
            self.g_tutup.tampil(False)

    def tengah(self, im):
        L = self.lukis
        o = L.kanvas(im.height)
        o.paste(im, ((L.W - im.width) // 2, 0))
        return o

    def gambar_daftar(self):
        L, d, mode = self.lukis, self.d, self.set["urut"]
        grup = [g for g in d["grup"] if g["jenis"] != "sistem" or self.set["sistem"]]
        if self.tab == "aplikasi":
            g2 = [g for g in grup if self.cocok(g["nama"], g["pkg"])]
            urut = {"cpu": lambda g: (-round(g["cpu"], 1), g["nama"].lower()), "ram": lambda g: (-(g["ram"] >> 21), g["nama"].lower()),
                    "nama": lambda g: g["nama"].lower(), "wake": lambda g: self.urut_lock(g)}.get(mode, lambda g: (-round(g["porsi"], 1), -round(g["cpu"], 1), -g["nilai"], -(g["ram"] >> 23), g["nama"].lower()))
            g2.sort(key=urut)
            n, isi = self.batas["aplikasi"], []
            for g in g2[:n]:
                av, ka = self.rupa(g)
                kunci = (g["k"], g["nama"], ka, mode, persen(g["cpu"]), persen(g["porsi"]), g["tingkat"], ukuran(g["ram"]), g["n"], L.lock(g), L.keadaan(g))
                isi.append((("buka", g["k"]), kunci, lambda g=g, av=av: L.baris(g, av, g["tingkat"], d["ram"]["total"], mode)))
            if not isi:
                isi = [(None, "kosong", lambda: L.catatan("No app matches." if self.cari else "No processes to show yet."))]
            self.kolam["aplikasi"].isi(isi)
            self.kaki(len(g2) - n, d["tutup"])
            return
        semua = [(p, g) for g in grup for p in g["p"] if self.cocok(g["nama"], p[1], str(p[0]))]
        semua.sort(key={"ram": lambda x: -x[0][3], "nama": lambda x: os.path.basename(x[0][1]).lower()}.get(mode, lambda x: (-round(x[0][2], 1), -(x[0][3] >> 21))))
        n = self.batas["proses"]
        isi = [(("buka", g["k"]), (p[0], p[1], g["nama"], persen(p[2]), ukuran(p[3]), p[4]), lambda p=p, g=g: L.baris_proses(p, g)) for p, g in semua[:n]]
        if not isi:
            s = "No process matches." if self.cari else "Loading the process list…"
            isi = [(None, s, lambda: L.catatan(s))]
        self.kolam["proses"].isi(isi)
        self.kaki(len(semua) - n, d["tutup"])

    @staticmethod
    def urut_lock(g):
        w = g.get("wl") or {"cpu": 0, "screen": 0, "ago": None, "total": None}
        return (0 if w["cpu"] else 1 if w["screen"] else 2 if w["ago"] is not None else 3, -(w["total"] or 0), g["nama"].lower())

    # ---------- Battery page ----------
    def terima_riwayat(self, r):
        self.tarik.setrefreshing(False)
        self.riwayat = r if "cpu" in r else {"gagal": r.get("galat", "?")}
        self.gambar()

    def hitung_riwayat(self):
        """[(uid, {component: mA}, CPU seconds)], total mA, title, large number, explanation"""
        r, kap = self.riwayat, self.riwayat["bat"].get("kap") or 4000
        jam, jb = max(0.05, r["jam_nyala"]), r["jam_bat"]
        gab = {int(u): ({"cpu": m / jam}, s) for u, (s, m) in r["cpu"].items()}
        for u, k in r["pakai"].items():
            x = gab.setdefault(int(u), ({}, 0))[0]
            for n, v in k.items():
                n = n if n in KOMPONEN else "lain"
                if jb > 0.05:
                    x[n] = x.get(n, 0) + v / jb
        baris = [(u, x, s) for u, (x, s) in gab.items() if sum(x.values()) > 0]
        tot = sum(sum(x.values()) for _, x, _ in baris)
        return baris, tot, f"Average since the phone started · {lama(jam * 3600)}", f"≈ {ang(100 * tot / kap, 1)}% per hour", \
            "CPU energy per frequency, plus what Android noted since the last charge (screen, wake locks, sensors, camera)."

    def gambar_riwayat(self):
        L, u = self.lukis, self.lukis.u
        self.kaki(0)
        r = self.riwayat
        s = ("Adding up the use…" if not r else "Cannot read the usage data: " + r["gagal"] if "gagal" in r else
             "This page needs root mode and a kernel that records CPU time per app." if not r["cpu"] and not r["pakai"] else "")
        if s:
            self.g_riwayat.isi(s, lambda: L.catatan(s, "jam"))
            self.kolam["baterai"].isi([])
            return
        baris, tot, judul, besar, ket = self.hitung_riwayat()
        hasil, sistem, jumlah = [], [{}, 0.0, 0], {}
        for uid, x, det in baris:
            pkg, jenis = r["nama"].get(str(uid), ["", "sistem"])
            for n, v in x.items():
                jumlah[n] = jumlah.get(n, 0) + v
            if jenis == "sistem" and uid != 0 and not self.set["sistem"]:
                for n, v in x.items():
                    sistem[0][n] = sistem[0].get(n, 0) + v
                sistem[1] += det
                sistem[2] += 1
                continue
            hasil.append(({"k": f"a:{uid}", "nama": self.nama_pkg(pkg, uid), "pkg": pkg, "jenis": jenis, "uid": uid}, x, det))
        if sistem[2]:
            hasil.append(({"k": "", "nama": f"System processes ({jamak(sistem[2], 'part')})", "pkg": "", "jenis": "sistem", "uid": 1000}, sistem[0], sistem[1]))
        hasil = [h for h in hasil if self.cocok(h[0]["nama"], h[0]["pkg"])]
        hasil.sort(key=lambda h: -sum(h[1].values()))
        nama_k = {**KOMPONEN, "lain": ("Other", "ungu")}
        bag = [(nama_k[n][0], jumlah.get(n, 0), nama_k[n][1]) for n in nama_k]
        self.g_riwayat.isi((judul, besar, len(hasil)), lambda: L.riwayat_atas(judul, besar, ket, bag))
        n, isi = self.batas["baterai"], []
        terbesar = 100 * sum(hasil[0][1].values()) / tot if hasil and tot else 1
        kap = r["bat"].get("kap") or 4000
        for g, x, det in hasil[:n]:
            mah = sum(x.values())
            porsi = 100 * mah / tot if tot else 0
            av, ka = self.rupa(g)
            t = dampak(mah, kap)[1]
            urut = sorted(((v, k) for k, v in x.items() if v > 0.04 * mah), reverse=True)
            k2 = " · ".join([f"CPU {lama(det)}" if k == "cpu" else nama_k[k][0] for _, k in urut][:4]) or "Almost nothing"
            jml = f"{ang(mah, 1)} mA"
            b = [(nama_k[k][0], x[k], nama_k[k][1]) for k in nama_k if x.get(k)]
            isi.append((("buka", g["k"]) if g["uid"] % 100000 >= 10000 else None, (g["k"], g["nama"], ka, persen(porsi), jml, k2, round(terbesar)),
                        lambda g=g, av=av, porsi=porsi, jml=jml, k2=k2, b=b, t=t: L.baris_riwayat(g, av, porsi, jml, k2, b, terbesar, (t, TINGKAT[t]))))
        self.kolam["baterai"].isi(isi)
        self.kaki(len(hasil) - n)

    # ---------- Log page ----------
    def gambar_log(self):
        L, u = self.lukis, self.lukis.u
        w2 = (L.W - u(46)) // 2
        self.g_tepi3.isi(0, lambda: L.kanvas(u(70), u(22)))
        for k, s in (("laporan", "Drain since last run"), ("kejadian", "Event log")):
            self.g_bagian[k].isi((k == self.bagian,), lambda k=k, s=s: L.cip(w2, s, k == self.bagian))
        if self.bagian == "kejadian":
            self.g_laporan.tampil(False), self.g_curiga.tampil(False)
            return self.gambar_kejadian()
        r = self.laporan
        s = ("Reading the battery history of Android…" if not r and self.set["root"] and not self.ditolak else
             "The drain analyzer reads the battery history of Android, and that needs root mode." if not r or r.get("gagal") == "root" else
             "Android did not hand out its battery statistics: " + r["gagal"] if "gagal" in r else
             "Too little time has passed since the last run. Leave this window, use the phone as usual, and come back later." if r["t1"] - r["t0"] < 60 else "")
        if s:
            self.g_laporan.isi(s, lambda: L.catatan(s, "jam", "aksen", "Drain analyzer"))
            self.g_curiga.tampil(False)
            self.kolam["log"].isi([])
            self.kaki(0)
            return
        apps = []
        for a in r["apps"]:
            if a["kind"] == "sistem" and a["uid"] and not self.set["sistem"] and a["level"] < tm_drain.DRAIN:
                continue
            g = {"k": f"a:{a['uid']}", "nama": self.nama_pkg(a["pkg"], a["uid"]), "pkg": a["pkg"] if a["uid"] % 100000 >= 10000 else "",
                 "jenis": "chroot" if a["uid"] == 0 else a["kind"], "uid": a["uid"]}
            if self.cocok(g["nama"], g["pkg"]):
                apps.append((g, a))
        salah = [g["nama"] for g, a in apps if a["level"] == tm_drain.DRAIN]
        awas = [g["nama"] for g, a in apps if a["level"] == tm_drain.WATCH]
        vonis, wr = ((f"Battery drainer: {salah[0]}" if len(salah) == 1 else f"{len(salah)} apps drain your battery", "merah") if salah else
                     (f"Keep an eye on {awas[0]}" if len(awas) == 1 else f"{len(awas)} apps to keep an eye on", "kuning") if awas else
                     ("No app drains your battery in the background", "hijau"))
        judul = ("Previous run" if r.get("lama") else "Since the last run" if r["kind"] == "run" else "All Android remembers" if r["late"] else "Since the last full charge") if r.get("pilih") is None else r["pilih"]
        self.g_laporan.isi((r["t0"], r["t1"], judul, vonis), lambda: L.drain_atas(r, judul, vonis, wr))
        self.g_curiga.isi((len(apps),), lambda: L.judul("Suspects first", jamak(len(apps), "app")))
        n, isi = self.batas["log"], []
        terbesar = max((a["mah"] for _, a in apps), default=1)
        for g, a in apps[:n]:
            av, ka = self.rupa(g)
            pakai = a["level"] == tm_drain.FINE and a["top_s"] > 60 and a["mah"] - a["bg"] > 0.01 * r["cap"]
            vs = "YOUR USE" if pakai else tm_drain.VERDICT[a["level"]].upper()
            sebab = tuple(tm_drain.causes(a, lama))
            b = [(a["part"].get(k, 0), w) for k, w in BAGIAN]
            isi.append((("buka", g["k"]) if a["uid"] % 100000 >= 10000 else None, (r["t0"], r["t1"], g["k"], g["nama"], ka, vs, a["mah"], sebab),
                        lambda g=g, a=a, av=av, vs=vs, sebab=sebab, b=b: L.baris_drain(g, av, a, sebab, b, terbesar, vs)))
        self.kolam["log"].isi(isi)
        self.kaki(len(apps) - n)

    def gambar_kejadian(self):
        L, isi = self.lukis, []
        for r in self.jurnal["reports"]:
            top = [self.nama_pkg(a["pkg"], a["uid"]) for a in r["apps"] if a["level"]][:3]
            tk = max((a["level"] for a in r["apps"]), default=0)
            isi.append((r["t1"], ("laporan", r["t0"]), "baterai", ("hijau", "kuning", "merah")[tk], f"Used {persen(100 * r['used'] / r['cap'])} in {lama(r['t1'] - r['t0'])}",
                        "Suspects: " + ", ".join(top) if top else "No app drained the battery in the background"))
            for t, dur, uid, tag, pkg in r["stretches"][:3]:
                isi.append((t + dur, None, "jam", "biru", f"Awake for {lama(dur)}, screen off",
                            (self.nama_pkg(pkg, uid) + (f" · {tag}" if tag else "")) if uid is not None else "No wake lock on record"))
        rupa = {"lock": ("gembok", "oranye"), "drain": ("petir", "merah"), "aksi": ("silang", "ungu"), "galat": ("awas", "kuning")}
        for e in self.jurnal["events"]:
            isi.append((e["t"], None, *rupa.get(e["k"], ("info", "redup")), e["judul"], e["ket"]))
        isi = sorted((x for x in isi if self.cocok(x[4], x[5])), key=lambda x: -x[0])
        n, hasil, hari = self.batas["log"], [], None
        for t, aksi, ik, wr, s, ket in isi[:n]:
            h = tanggal(t)
            if h != hari:
                hari = h
                hasil.append((None, ("hari", h), lambda h=h: L.judul(h)))
            hasil.append((aksi, (ik, wr, s, ket, jam(t)), lambda ik=ik, wr=wr, s=s, ket=ket, t=t, aksi=aksi: L.baris_log(ik, wr, s, ket, jam(t), bool(aksi))))
        if not hasil:
            hasil = [(None, "kosong", lambda: L.catatan("Nothing matches." if self.cari else "Nothing here yet. Drain reports, wake locks that stay, and apps you stop will show up here."))]
        self.kolam["log"].isi(hasil)
        self.kaki(len(isi) - n)

    def a_bagian(self, b):
        self.bagian, self.batas["log"] = b, HALAMAN
        if b == "laporan":
            self.laporan = self.laporan_kini
        self.gambar()

    def a_laporan(self, t0):
        r = next((x for x in self.jurnal["reports"] if x["t0"] == t0), None)
        if r:
            self.laporan, self.bagian = {**r, "pilih": "Earlier report"}, "laporan"
            self.gambar()

    # ---------- detail page ----------
    def grup_rinci(self):
        return next((g for g in (self.d or {}).get("grup", ()) if g["k"] == self.kunci_rinci), None)

    def alasan(self, g):
        a, d = [], self.d
        inti = g["cpu"] * len(d["cpu"]["inti"] or [0] * 8) / 100
        latar = g["jenis"] in ("app", "sistem") and g["adj"] > 100
        if g["cpu"] >= 0.3:
            a.append(f"Uses {persen(g['cpu'])} CPU" + (" although it is not open" if latar else ""))
        if g["cpu"] >= 0.3 and inti and g["ma"] / inti / max(0.05, d["neraca"]["skala"]) > 170:
            a.append("Runs on the big cores at a high clock, so every second of CPU costs more")
        w = g.get("wl")
        if w and w["cpu"]:
            a.append("Wake lock: keeps the phone awake" + (f" for {lama(w['ms'] / 1000)} now" if w["ms"] else " now") + " (" + ", ".join(w["cpu"][:2]) + ")")
        if w and w["screen"]:
            a.append("Keeps the screen on (" + ", ".join(w["screen"][:2]) + ")")
        if w and w["total"] and w["total"] >= 60:
            a.append(f"Held wake locks for {lama(w['total'])} in total since the last full charge")
        x = next((x for x in (self.laporan or {}).get("apps", ()) if g["k"] == f"a:{x['uid']}"), None)
        if x and x["mah"] >= 0.5:
            a.append(f"Drain report: {ang(x['mah'], 1)} mAh, {ang(x['bg'], 1)} of it in the background ({', '.join(tm_drain.causes(x, lama)[:3])})")
        if g["ram"] > 0.06 * d["ram"]["total"]:
            a.append(f"Large in RAM ({ukuran(g['ram'])}): other apps have to reload more often")
        if g.get("mah") and g["mah"] > 0.004 * d["neraca"]["kap"]:
            a.append(f"Its CPU used ≈ {ang(g['mah'], 0)} mAh since the phone started ({ang(100 * g['mah'] / d['neraca']['kap'], 1)}% of a full battery)")
        if not a:
            a.append("Uses almost no CPU right now" + (" and holds no wake lock" if w else ""))
        t = g["tingkat"][0]
        if g["jenis"] == "ini":
            s = "This is the app you are looking at. Its load ends when you close the window."
        elif x and x["level"] and g["jenis"] == "app":
            s = tm_drain.advice(x, "app")
        elif g["jenis"] == "app" and t >= 2:
            s = "Restrict its battery use in App info, or force stop it if you do not need it now."
        elif t >= 2:
            s = "Normal for a moment. If it stays like this, try restarting the phone." if g["jenis"] != "chroot" else "Stop its processes below if you no longer need them."
        else:
            s = "All good, nothing to do."
        return a, s

    def gambar_rinci(self):
        L, g, u = self.lukis, self.grup_rinci(), self.lukis.u
        isi = (self.g_dampak, self.g_ubin, self.g_tepi4, self.g_henti, self.g_info, self.g_proses)
        if not g:
            self.g_id.isi("hilang", lambda: L.catatan("This app is not running any more.", "info", "hijau", "No processes"))
            for x in isi:
                x.tampil(False)
            self.isi_proses([], None)
            return
        av, ka = self.rupa(g, 128)
        d = self.d
        self.g_id.isi((g["k"], g["nama"], ka, L.keadaan(g)), lambda: L.identitas(g, av))
        a, s = self.alasan(g)
        self.g_dampak.isi((g["nilai"], tuple(a), s, persen(g["porsi"]), ang(g["ma"])), lambda: L.dampak(g, g["nilai"], g["tingkat"], g["jam"], a, s))
        inti = len(d["cpu"]["inti"]) or 8
        pss = [self.pss[p[0]] for p in g["p"] if p[0] in self.pss]
        swap = sum(x[1] for x in pss)
        ubin = [("cip", "CPU", persen(g["cpu"]), f"like {ang(g['cpu'] * inti, 0)}% of one core", "biru"),
                ("ram", "RAM", ukuran(g["ram"]), f"{ang(100 * g['ram'] / d['ram']['total'], 1)}% of the RAM" + (f" · swap {ukuran(swap)}" if swap > 2 ** 20 else ""), "ungu"),
                ("baterai", "Current", f"{ang(g['ma'], 1)} mA", "matched to the real current" if d["neraca"]["terukur"] else "estimated by the model", "oranye"),
                ("jam", "CPU since boot", lama(g["cpu_s"]), f"≈ {ang(g['mah'], 1)} mAh", "aksen") if g.get("cpu_s") else
                ("daftar", "Processes", str(g["n"]), "running now", "aksen")]
        w = g.get("wl")
        if w:
            t = f"{lama(w['total'])} since last charge" if w["total"] else "none since last charge"
            ubin.append(("gembok", "Wake lock", "Held now" if w["cpu"] else "Screen lock" if w["screen"] else "Just released" if w["ago"] is not None else "Not held", t,
                         "oranye" if w["cpu"] else "kuning" if w["screen"] or w["ago"] is not None else "hijau"))
            x = next((x for x in (self.laporan or {}).get("apps", ()) if g["k"] == f"a:{x['uid']}"), None)
            ubin.append(("log", "Drain score", f"{x['score']} · {tm_drain.VERDICT[x['level']]}" if x else "0 · Fine", f"{ang(x['bg'], 1)} mAh in the background" if x else "nothing in the report",
                         ("hijau", "kuning", "merah")[x["level"] if x else 0]) if g["k"].startswith("a:") else ("daftar", "Processes", str(g["n"]), "running now", "aksen"))
        self.g_ubin.isi(tuple(ubin), lambda: L.ubin(ubin))
        w2 = (L.W - u(44)) // 2
        if g["pkg"] and d["root"]:
            y = self.yakin and self.yakin[0] == ("henti", g["k"])
            gaya, t = ("mati", "Protected") if g["lindung"] else ("yakin", "Tap again to stop") if y else ("bahaya", "Force stop")
            self.g_tepi4.isi(0, lambda: L.kanvas(u(70), u(22)))
            self.g_henti.isi((gaya, t), lambda: L.tombol(w2, t, gaya))
            self.g_info.isi(0, lambda: L.tombol(w2, "App info"))
        else:
            for x in (self.g_tepi4, self.g_henti, self.g_info):
                x.tampil(False)
        boleh = g["jenis"] in ("app", "chroot") and (g["pkg"] == "com.termux" or not g["lindung"])
        ps = sorted(g["p"], key=lambda p: (-round(p[2], 1), -p[3], p[0]))
        self.g_proses.isi((g["n"], boleh, bool(ps)), lambda: L.judul(f"Processes ({g['n']})", "tap × twice to stop one" if boleh else ""))
        self.isi_proses(ps[:30], g if ps else None, boleh)
        kurang = [p[0] for p in g["p"] if p[0] not in self.pss][:40]
        if kurang and g["jenis"] != "kernel":
            self.pss.update({p: (0, 0) for p in kurang})
            self.mesin.minta("rinci", self.terima_pss, pids=kurang)

    def terima_pss(self, r):
        self.pss.update({int(k): v for k, v in r.get("pss", {}).items()})
        if self.hal == "rinci":
            self.gambar_rinci()

    def isi_proses(self, ps, g, boleh=False):
        L = self.lukis
        for i, p in enumerate(ps):
            if i == len(self.b_proses):
                b = tg.LinearLayout(self.a, self.k_proses, vertical=False)
                b.setlinearlayoutparams(0)
                self.b_proses.append((Gambar(self, b, cepat=True), Gambar(self, b, ("diam",))))
            x, s = self.b_proses[i]
            sub = f"PID {p[0]} · {jamak(p[4], 'thread')} · {({'R': 'running', 'S': 'sleeping', 'D': 'waiting for disk', 'T': 'stopped', 'Z': 'zombie', 'I': 'idle'}).get(p[5], p[5])}"
            x.isi((boleh, p[1], sub, persen(p[2]), ukuran(p[3])), lambda p=p, sub=sub: L.baris_proses(p, g, boleh, sub))
            if boleh:
                y = bool(self.yakin and self.yakin[0] == ("bunuh", p[0]))
                s.atur(("bunuh", p[0], p[6]))
                s.isi(y, lambda y=y: L.tombol_silang(y))
            else:
                s.tampil(False)
        for x, s in self.b_proses[len(ps):]:
            x.tampil(False), s.tampil(False)

    # ---------- settings page ----------
    def gambar_setelan(self):
        L, s = self.lukis, self.set
        pabrik = self.d["neraca"]["pabrik"] if self.d else True
        jeda, tema = f"{s['jeda']} s", {"ikut": "System", "gelap": "Dark", "terang": "Light"}[s["tema"]]
        isi = [(None, "j1", lambda: L.judul("What to read"))]
        for k, ik, j, ket, mati in (
                ("root", "perisai", "Root mode", "Reads every process, wake locks and the power data of each app, and can stop apps. When off, only the processes of "
                 f"{INDUK} are visible.", False),
                ("sistem", "android", "System processes", "Also list built-in apps and the core services of Android.", not s["root"]),
                ("kernel", "cip", "Kernel threads", "Show the load of the Linux kernel as one group. Needs System processes.", not s["root"] or not s["sistem"])):
            isi.append((("ubah", k) if not mati else None, (k, s[k], mati), lambda ik=ik, j=j, ket=ket, k=k, mati=mati: L.saklar(ik, j, ket, s[k], mati)))
        isi += [(None, "j2", lambda: L.judul("Appearance")),
                (("ganti", "jeda"), ("jeda", jeda), lambda: self.pilihan("segar", "Refresh", jeda, "Tap to change: every 2, 3, 5 or 10 seconds. Slower uses less battery.")),
                (("ganti", "tema"), ("tema", tema), lambda: self.pilihan("tema", "Theme", tema, "Tap to change: follow the system, dark or light.")),
                (("ganti", "tutup"), ("tutup", s["tutup"]), lambda: self.pilihan("petir", "When minimized", f"{s['tutup']} min" if s["tutup"] else "Pause",
                    "Reading stops at once. After this time the app also closes itself, so that nothing keeps running. Tap to change: 1, 5, 30 minutes, or only pause.")),
                (None, "j3", lambda: L.judul("How battery load is calculated")),
                (None, ("algo", pabrik), lambda: L.catatan(
                    "1. The kernel records how long each app used the CPU at each frequency. Each frequency is multiplied by its current (mA) from " +
                    ("the power profile made by the vendor of this phone.\n" if pabrik else "a generic curve, because this phone has no vendor profile.\n") +
                    "2. The result is matched with the battery current that is really measured, together with screen and GPU.\n"
                    "3. The score 0-100 combines percent per hour and wake locks, and weighs apps in the background more.\n"
                    "Numbers per app are estimates; only the total current is measured directly.", "baterai", "aksen")),
                (None, "j4", lambda: L.judul("How the drain analyzer judges")),
                (None, "algo2", lambda: L.catatan(
                    "It compares the battery statistics of Android with those of the last time you opened this window; nothing runs in between.\n"
                    "Only hidden use counts: energy with the screen off, and all of it if you never opened the app. That becomes percent per hour, plus points "
                    "for keeping the phone awake, waking it often, or using twice its usual amount.\n"
                    "Score 25 = Watch, 50 = Drainer.", "log", "aksen"))]
        y = bool(self.yakin and self.yakin[0] == ("hapus_log",))
        isi.append((("hapus_log",), ("hapus_log", y), lambda: self.tengah(L.tombol(L.W - L.u(44), "Tap again to clear the log" if y else "Clear the log", "yakin" if y else "bahaya"))))
        self.kolam_setelan.isi(isi)

    def pilihan(self, ikon, judul, nilai, ket):
        L, u = self.lukis, self.lukis.u
        im = L.saklar(ikon, judul, ket, False)
        y = im.height // 2 + u(6)
        L.kotak(im, L.W - u(168), y - u(40), u(130), u(80), u(20), "kartu")
        L.teks(im, L.W - u(62), y, nilai, 29, "aksen", 700, kanan=True)
        return im

    # ---------- touches ----------
    def k_klik(self, vid, t):
        g = self.sentuh.get(vid)
        if not g:
            return
        aksi = g.lama if g.lama and t - g.ganti < 0.35 else g.aksi    # the row has just changed: use what was on it before
        if aksi:
            getattr(self, "a_" + aksi[0])(*aksi[1:])

    def a_diam(self):
        pass

    def a_akses(self):
        self.set["root"] = True
        tulis_json(SETELAN, self.set)
        self.d = None
        self.ganti_mesin()
        self.gambar()

    def a_jeda(self):
        self.jeda = not self.jeda
        self.berikut = 0.0
        self.gambar()

    def a_cari(self):
        self.cari_buka = not self.cari_buka
        self.kotak_cari.setvisibility(TAMPAK if self.cari_buka else HILANG)
        if self.cari_buka:
            self.kotak_cari.focus(True)
        else:
            self.cari = ""
            self.kotak_cari.settext("")
            self.a.hidesoftkeyboard()
        self.gambar()

    def a_tab(self, t):
        if t == self.tab:
            return
        self.k_tab[self.tab].setvisibility(HILANG)
        self.k_tab[t].setvisibility(TAMPAK)
        self.b_urut.setvisibility(HILANG if t in ("baterai", "log") else TAMPAK)
        self.tab, self.batas[t] = t, HALAMAN
        self.gambar()
        if t == "baterai":
            self.minta_riwayat()
        elif t == "proses":
            self.berikut = 0.0

    def minta_riwayat(self):
        if self.mesin.siap:
            self.mesin.minta("riwayat", self.terima_riwayat)

    def a_urut(self, u):
        self.set["urut"] = u
        if self.tab != "aplikasi":                        # tapped on the wake lock card
            self.a_tab("aplikasi")
        tulis_json(SETELAN, self.set)
        self.gambar()

    def a_lagi(self):
        self.batas[self.tab] += HALAMAN
        self.gambar()

    def pindah(self, hal):
        if self.hal == "utama":
            self.gulir = self.gulung.getscrollposition()[1]
        self.k[self.hal].setvisibility(HILANG)
        self.hal, self.yakin = hal, None
        if self.cari_buka:
            self.a.hidesoftkeyboard()
        self.kotak_cari.setvisibility(TAMPAK if self.cari_buka and hal == "utama" else HILANG)
        self.gambar()
        self.k[hal].setvisibility(TAMPAK)
        self.gulung.setscrollposition(0, self.gulir if hal == "utama" else 0, False)

    def a_buka(self, k):
        if not any(g["k"] == k for g in (self.d or {}).get("grup", ())) and not (k.startswith("a:") and self.tab in ("baterai", "log")):
            return
        self.kunci_rinci, self.pss = k, {}
        self.pindah("rinci")
        self.berikut = 0.0

    def a_setelan(self):
        self.pindah("setelan")

    def a_kembali(self):
        self.pindah("utama")
        self.berikut = min(self.berikut, time.monotonic() + 0.5)

    def a_ubah(self, k):
        self.set[k] = not self.set[k]
        tulis_json(SETELAN, self.set)
        if k == "root":
            self.d = None
            self.ganti_mesin()
        self.berikut = 0.0
        self.gambar()

    def a_ganti(self, k):
        pilih = {"jeda": (2, 3, 5, 10), "tema": ("ikut", "gelap", "terang"), "tutup": (1, 5, 30, 0)}[k]
        self.set[k] = pilih[(pilih.index(self.set[k]) + 1) % len(pilih)] if self.set[k] in pilih else pilih[0]
        tulis_json(SETELAN, self.set)
        if k == "tema" and self.gelap() != self.mode_gelap:
            self.bangun()
        else:
            self.gambar()

    def pastikan(self, apa):
        """Whatever stops or deletes something needs two taps within 4 seconds."""
        if self.yakin and self.yakin[0] == apa and time.monotonic() < self.yakin[1]:
            self.yakin = None
            return True
        self.yakin = (apa, time.monotonic() + 4)
        self.gambar()
        return False

    def a_hapus_log(self):
        if self.pastikan(("hapus_log",)):
            self.jurnal = {"reports": [], "events": []}
            tulis_json(JURNAL, self.jurnal)
            self.c.toast("Log cleared")
            self.gambar()

    def sesudah(self, r, g=None, judul=""):
        pesan = r.get("pesan") or r.get("galat") or "Done"
        self.c.toast(pesan)
        if g:
            self.catat("aksi" if r.get("ok") else "galat", g["nama"], judul, pesan, g["pkg"], 0)
        self.berikut = 0.0

    def a_henti(self):
        g = self.grup_rinci()
        if not g or not g["pkg"]:
            return
        if g["lindung"]:
            self.c.toast("Protected: stopping it would break the phone or close this app", True)
        elif self.pastikan(("henti", g["k"])):
            self.mesin.minta("henti", lambda r: self.sesudah(r, g, f"Force stop: {g['nama']}"), pkg=g["pkg"], user=g["uid"] // 100000)
            self.gambar()

    def a_info_app(self):
        g = self.grup_rinci()
        if g and g["pkg"]:
            self.mesin.minta("setelan", lambda r: None, pkg=g["pkg"], user=g["uid"] // 100000)

    def a_bunuh(self, pid, mulai):
        if self.pastikan(("bunuh", pid)):
            g = self.grup_rinci()
            self.mesin.minta("bunuh", lambda r: self.sesudah(r, g, f"Stop process {pid}" + (f" of {g['nama']}" if g else "")), pid=pid, mulai=mulai)
            self.gambar()

    # ---------- events from Android ----------
    def k_teks(self, s):
        s = s.strip().lower()
        if s != self.cari:
            self.cari = s
            self.batas[self.tab] = HALAMAN
            self.gambar()

    def k_tarik(self):
        self.berikut = 0.0
        if self.hal == "utama" and self.tab == "baterai":
            self.minta_riwayat()
        elif self.hal == "utama" and self.tab == "log" and self.mesin.siap and not (self.laporan or {}).get("pilih"):
            self.minta_drain()
        elif self.jeda and not self.sibuk and self.mesin.siap:
            self.ambil()
        elif not self.mesin.siap or self.hal == "setelan":
            self.tarik.setrefreshing(False)

    def k_kembali(self):
        if self.hal != "utama":
            self.a_kembali()
        elif self.cari_buka:
            self.a_cari()
        else:
            self.a.finish()

    def k_tampak(self, ya):
        if ya and not self.tampak:
            self.berikut = 0.0
            if self.lelap:
                self.lelap = False
                self.mesin = Mesin(self.mesin.root, self.q)
        elif self.tampak and not ya:
            self.sembunyi = time.monotonic()
        self.tampak = ya

    def k_konfigurasi(self):
        lebar = self.akar.getdimensions()[0]
        if self.gelap() != self.mode_gelap or abs(lebar - self.lukis.W) > 4:
            self.bangun()

    def peristiwa(self, ev):
        E, t, v = tg.Event, ev.type, ev.value if isinstance(ev.value, dict) else {}
        if t == E.click:
            self.q.put(("klik", v["id"], time.monotonic()))
        elif t == E.text:
            self.q.put(("teks", v.get("text", "")))
        elif t == E.refresh:
            self.q.put(("tarik",))
        elif t == E.back:
            self.q.put(("kembali",))
        elif t in (E.resume, E.start):
            self.q.put(("tampak", True))
        elif t in (E.stop,):
            self.q.put(("tampak", False))
        elif t == E.config:
            threading.Timer(0.3, lambda: self.q.put(("konfigurasi",))).start()
        elif t == E.destroy and v.get("aid") == self.a.aid:
            return False
        return True

    def tutup(self):
        self.hidup = False
        self.mesin.tutup()


def main():
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    os.makedirs(SIMPAN, exist_ok=True)
    with tg.Connection() as c:
        app = None
        for i in range(3):                                # Android sometimes closes the first window at once
            try:
                app = App(c)
                break
            except RuntimeError as e:
                log("cannot open the window:", e)
                time.sleep(0.6)
        if not app:
            c.toast("Task Manager could not open, please try again", True)
            return
        try:
            threading.Thread(target=app.jalan, daemon=True).start()
            for ev in c.events():
                if not app.peristiwa(ev):
                    break
        except ConnectionError as e:
            log(e)
        finally:
            app.tutup()
    log("done")


if __name__ == "__main__":
    main()
