#!/data/data/com.termux/files/usr/bin/python
"""Data collector of Task Manager. The GUI starts it once (through su in root mode); it waits for one-line JSON requests
on stdin and answers each with one line on stdout. Between requests it sleeps completely: no polling, no wake lock.

    python tm_data.py [--all]       print one sample (for testing)
"""
import base64, glob, json, math, os, re, signal, subprocess, sys, threading, time
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tm_apk, tm_drain, tm_wakelock
from tm_daya import Daya

HZ, HAL = os.sysconf("SC_CLK_TCK"), os.sysconf("SC_PAGE_SIZE")
INTI = os.cpu_count() or 8
BAT = "/sys/class/power_supply/"
ROOT = os.getuid() == 0
SEMENTARA = ("zygote", "zygote64", "<pre-initialized>", "usap32", "usap64", "app_process", "app_process64", "main")
# Packages that break the phone, or close this very app, when they are stopped
LINDUNG = {"android", "com.android.systemui", "com.termux", "com.termux.gui", "com.android.phone", "com.android.shell",
           "com.android.providers.settings", "com.android.providers.media.module", "com.google.android.providers.media.module",
           "com.android.permissioncontroller", "com.android.bluetooth", "com.android.nfc", "com.android.se"}
NAMA_SISTEM = {"system_server": "Android System", "surfaceflinger": "SurfaceFlinger (display)", "zygote": "Zygote",
               "zygote64": "Zygote", "usap32": "Zygote", "usap64": "Zygote", "webview_zygote": "WebView Zygote",
               "servicemanager": "Service Manager", "logd": "Logd (system log)", "audioserver": "Audio server",
               "cameraserver": "Camera server", "netd": "Netd (network)", "init": "Init", "lmkd": "LMKD (low memory killer)",
               "installd": "Installd", "vold": "Vold (storage)", "adbd": "ADB", "statsd": "Statsd", "rild": "Modem (RIL)",
               "mediaserver": "Media server", "wpa_supplicant": "Wi-Fi", "ksud": "KernelSU", "tombstoned": "Tombstoned"}


def baca(p, bawaan=""):
    try:
        with open(p, "rb") as f:
            return f.read().decode("utf-8", "replace")
    except OSError:
        return bawaan


def angka(p):
    try:
        return int(baca(p).strip())
    except ValueError:
        return None


def perintah(*a, batas=20):
    try:
        env = {k: v for k, v in os.environ.items() if not k.startswith("LD_")}
        return subprocess.run(a, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=batas, env=env).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""


class Paket:
    """uid <-> package <-> APK file, read again only when the package list changed."""

    def __init__(self):
        self.cap, self.kunci = None, threading.Lock()
        self.apk, self.per_uid, self.luar = {}, {}, set()

    def segarkan(self):
        try:
            cap = os.stat("/data/system/packages.list").st_mtime_ns
        except OSError:
            cap = 0
        with self.kunci:
            if cap == self.cap:
                return
            apk, per_uid, luar = {}, {}, set()
            for semua in (("--user", "all"), ()):
                for br in perintah("/system/bin/pm", "list", "packages", "-f", "-U", *semua).splitlines():
                    m = re.match(r"package:(.*\.apk)=(\S+)\s+uid:([\d,]+)", br)
                    if m:
                        apk[m[2]] = m[1]
                        for u in m[3].split(","):
                            per_uid.setdefault(int(u), []).append(m[2])
                if apk:
                    luar = {x[8:].split()[0] for x in perintah("/system/bin/pm", "list", "packages", "-3", *semua).splitlines()
                            if x.startswith("package:")}
                    break
            if not apk:
                self.cap = cap if self.apk else None
                return
            self.apk, self.per_uid, self.luar, self.cap = apk, per_uid, luar, cap
            return True


class Pengumpul:
    def __init__(self):
        self.paket, self.daya = Paket(), Daya()
        self.stat, self.tetap, self.kpid = {}, {}, set()   # pid -> ticks; pid -> fixed facts; kernel thread pids
        self.uidt, self.cpu0, self.t0, self.putaran = {}, None, 0, 0
        self.wl, self.wl_t = None, 0                      # wake locks right now
        self.awl, self.awl_seen, self.awl_t = {}, {}, 0   # uid -> seconds held since the last charge; uid -> last time that grew
        self.bs, self.bs_t, self.bs_kunci = "", 0, threading.Lock()
        self.bat_api, self.bat_t = {}, 0
        self.saya, self.ma, self.pss, self.kunci = {os.getpid()}, None, {}, {}
        self.uid_termux = os.stat("/data/data/com.termux").st_uid % 100000 if os.path.exists("/data/data/com.termux") else -1
        self.root_saya = self._root(1) if ROOT else "/"
        self.zona = self._zona()

    # ---------- device ----------
    @staticmethod
    def _root(pid):
        try:
            s = os.stat(f"/proc/{pid}/root/")
            return s.st_dev, s.st_ino
        except OSError:
            return None

    @staticmethod
    def _zona():
        for pola in (r"cpu-1-0-usr|cpu4-gold-usr|cpu-1-0", r"cpu.*usr", r"cpu|soc|mtktscpu"):
            for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*")):
                if re.search(pola, baca(z + "/type").strip(), re.I) and angka(z + "/temp"):
                    return z + "/temp"
        return None

    def cpu(self):
        br = [x.split() for x in baca("/proc/stat").splitlines() if x.startswith("cpu")]
        kini = [(sum(map(int, x[1:9])), int(x[4]) + int(x[5])) for x in br]
        lama, self.cpu0 = self.cpu0, kini
        if not kini:
            return None, [], 0
        if not lama or len(lama) != len(kini):
            return 0.0, [0.0] * (len(kini) - 1), 0
        p = []
        for (a, i), (a0, i0) in zip(kini, lama):
            d = a - a0
            p.append(max(0.0, min(100.0, 100 * (1 - (i - i0) / d))) if d > 0 else 0.0)
        return p[0], p[1:], kini[0][0] - lama[0][0]

    @staticmethod
    def ram():
        m = {k: int(v) * 1024 for k, v in re.findall(r"^(\w+):\s+(\d+)", baca("/proc/meminfo"), re.M)}
        tot = m.get("MemTotal", 0)
        return {"total": tot, "pakai": tot - m.get("MemAvailable", m.get("MemFree", 0)),
                "swap_total": m.get("SwapTotal", 0), "swap": m.get("SwapTotal", 0) - m.get("SwapFree", 0)}

    def baterai(self):
        d = {"persen": angka(BAT + "battery/capacity"), "status": baca(BAT + "battery/status").strip()}
        if d["persen"] is None:
            return self._baterai_api()
        ma, v, s = (angka(BAT + "battery/" + x) for x in ("current_now", "voltage_now", "temp"))
        if ma is not None:                                # microampere; some phones report milliampere
            d["ma"] = abs(ma) / 1000 if abs(ma) > 20000 else abs(ma)
        d["v"] = v / 1e6 if v else None
        d["suhu"] = s / 10 if s is not None else None
        penuh = angka(BAT + "battery/charge_full") or angka(BAT + "bms/charge_full")
        d["kap"] = penuh / 1000 if penuh and penuh > 500000 else self.daya.kapasitas
        isi = angka(BAT + "battery/charge_counter") or angka(BAT + "bms/charge_counter")
        d["isi"] = isi / 1000 if isi else None
        return d

    def _baterai_api(self):
        """Without root /sys is closed: use termux-battery-status (Termux:API), at most every 30 seconds."""
        if time.monotonic() - self.bat_t > 30 or not self.bat_t:
            self.bat_t = time.monotonic()

            def ambil():
                try:
                    x = json.loads(baca(os.environ["TM_BATTERY"]) if "TM_BATTERY" in os.environ else
                                   perintah("/data/data/com.termux/files/usr/bin/termux-battery-status", batas=8))
                except ValueError:
                    return
                ma = abs(x.get("current") or 0)
                self.bat_api = {"persen": x.get("percentage"), "status": str(x.get("status", "")).capitalize(),
                                "suhu": x.get("temperature"), "ma": ma / 1000 if ma > 20000 else ma or None,
                                "v": None, "isi": None, "kap": self.daya.kapasitas}
            threading.Thread(target=ambil, daemon=True).start()
        return self.bat_api or {"persen": None, "status": "", "kap": self.daya.kapasitas}

    def batterystats(self, umur=20):
        """`batterystats -c`: counters and history. Never --checkin: that one hands out and deletes a report meant for Google Play."""
        with self.bs_kunci:
            if not self.bs_t or time.monotonic() - self.bs_t > umur:
                self.bs, self.bs_t = perintah("/system/bin/dumpsys", "batterystats", "-c", batas=40), time.monotonic()
            return self.bs

    # ---------- wake locks ----------
    def baca_lock(self):
        """Refreshes the locks held right now (at most every 4 s) and the totals per app (every 90 s, in the background)."""
        kini = time.monotonic()
        if not self.wl_t or kini - self.wl_t > 4:
            t = perintah("/system/bin/dumpsys", "power")
            self.wl_t = kini
            self.wl = {"held": tm_wakelock.held(t), "recent": tm_wakelock.recent(t), "kernel": tm_wakelock.kernel(baca("/sys/power/wake_lock")),
                       "native": tm_wakelock.native(perintah("/system/bin/dumpsys", "suspend_control_internal", "--wakelocks"))} \
                if "Wake Locks: size=" in t else None
        if not self.awl_t or kini - self.awl_t > 90:
            pertama, self.awl_t = not self.awl_t, kini

            def total():
                awl = {u: ms / 1000 for u, ms in tm_wakelock.totals(self.batterystats()).items()}
                if awl:
                    if not pertama:                       # jobs and syncs run in the name of Android; here they count for the app
                        self.awl_seen.update({u: time.monotonic() for u, s in awl.items() if s > self.awl.get(u, 0) + 0.05})
                    self.awl = awl
            threading.Thread(target=total, daemon=True).start()

    def pasang_lock(self, grup, milik):
        """Gives every group g["wl"]: None = unknown (no root), else {cpu: [tags], screen: [tags], ms, ago, total}.
        milik: pid -> group key. Returns every lock in force: [group key, package, tag, kind, ms]."""
        if ROOT:
            self.baca_lock()
        if not ROOT or not self.wl:
            for g in grup.values():
                g["wl"] = None
            return None
        per_uid = {}
        for g in grup.values():
            g["wl"] = {"cpu": [], "screen": [], "ms": 0, "ago": None, "total": None}
            if g["jenis"] not in ("ini", "kernel", "chroot"):
                per_uid.setdefault(g["uid"], []).append(g)
        for x in per_uid.values():
            x.sort(key=lambda g: -g["ram"])               # several processes share a system uid: the largest speaks for it

        def grup_uid(uid, pid=0):
            g = grup.get(f"a:{uid}") or grup.get(milik.get(pid))
            return g if g and g["uid"] == uid else (per_uid.get(uid) or [None])[0]
        semua = []

        def pegang(g, uid, tag, jenis, ms):
            if g:
                if tag not in g["wl"][jenis]:
                    g["wl"][jenis].append(tag)
                g["wl"]["ms"] = max(g["wl"]["ms"], ms)
            pkg = g["pkg"] if g else min(self.paket.per_uid.get(uid, [""]), key=len)
            semua.append([g["k"] if g else "", pkg, tag, jenis, ms])
        for x in self.wl["held"]:
            for uid in x["uids"]:
                pegang(grup_uid(uid, x["pid"]), uid, x["tag"], x["kind"], x["ms"])
        for nama, pid in self.wl["native"]:
            pegang(grup.get(milik.get(pid)), -1, nama, "cpu", 0)
        for nama in self.wl["kernel"]:
            k = tm_wakelock.match_script(nama, [g for g in grup.values() if g["jenis"] == "chroot" or g["uid"] == 0])
            pegang(grup.get(k) or grup.get("kernel"), -1, nama, "cpu", 0)
        kini = time.monotonic()
        lalu = dict(self.wl["recent"])
        for uid, t in self.awl_seen.items():
            if kini - t < tm_wakelock.RECENT_S:
                lalu[uid] = min(lalu.get(uid, 1e9), kini - t)
        for uid, s in lalu.items():
            g = grup_uid(uid)
            if g:
                g["wl"]["ago"] = round(s)
        for uid, s in self.awl.items():
            g = grup_uid(uid)
            if g:
                g["wl"]["total"] = round(s)
        return semua

    # ---------- processes ----------
    def _uid_waktu(self):
        """/proc/uid_time_in_state -> {uid: (total seconds, mAh)} since boot, weighted per CPU frequency."""
        br = baca("/proc/uid_time_in_state").splitlines()
        if len(br) < 2:
            return {}
        bobot = self.daya.bobot([int(x) for x in br[0].split()[1:]])
        hasil = {}
        for x in br[1:]:
            uid, _, sisa = x.partition(":")
            v = [int(y) for y in sisa.split()]
            tot = sum(v)
            if tot:
                hasil[int(uid)] = (tot / HZ, sum(a * b for a, b in zip(v, bobot) if a) / HZ / 3600)
        return hasil

    def _tetap(self, pid, comm, mulai, ppid):
        """Facts that stay the same while a process lives: uid, command line, inside a chroot or not."""
        t = self.tetap.get(pid)
        if t and t[0] == mulai and t[1] == comm:
            return t
        try:
            uid = os.stat(f"/proc/{pid}").st_uid
        except OSError:
            return None
        cmd = [x for x in baca(f"/proc/{pid}/cmdline").split("\0") if x]
        akar = self._root(pid) if ROOT and uid < 10000 and cmd else None
        chroot = bool(akar and self.root_saya and akar != self.root_saya)
        t = (mulai, comm, uid, cmd, chroot)
        if (cmd[0] if cmd else comm) not in SEMENTARA:
            self.tetap[pid] = t
        return t

    def _kunci(self, pid, uid, cmd, comm, chroot):
        """Process -> (group key, name, package, kind)."""
        if pid in self.saya:
            return "ini", "Task Manager (this app)", "", "ini"
        arg0 = cmd[0].strip() if cmd else comm
        pengguna, app = divmod(uid, 100000)
        pkg = arg0.split(":")[0]
        if app >= 90000 or 10000 <= app < 20000 or pkg in self.paket.apk:
            if app >= 90000:                              # isolated process of an app (a Chrome tab, say)
                asal = next((u for u, p in self.paket.per_uid.items() if pkg in p and u // 100000 == pengguna), None)
                if asal is None:
                    return f"n:{pkg}", pkg, "", "sistem"
                uid, app = asal, asal % 100000
            if app < 10000:                               # app sharing a system uid, such as Settings
                return f"s:{uid}:{pkg}", pkg, pkg, "sistem"
            punya = self.paket.per_uid.get(uid, [])
            if app == self.uid_termux:
                utama = "com.termux"
            else:
                utama = pkg if pkg in punya and len(punya) == 1 else min(punya, key=len) if punya else pkg
            luar = any(p in self.paket.luar for p in punya) if punya else not ROOT
            return f"a:{uid}", utama, utama, "app" if luar else "sistem"
        nama = os.path.basename(arg0) or comm
        if re.fullmatch(r"v?[\d.]+", nama):               # e.g. .../tool/versions/2.1.352
            bagian = [x for x in arg0.split("/") if x and x != "versions" and not re.fullmatch(r"v?[\d.]+", x)]
            nama = bagian[-1] if bagian else comm
        if chroot:
            if re.match(r"(python|node|bash|sh|perl|ruby)[\d.]*$", nama) and len(cmd) > 1:
                skrip = next((x for x in cmd[1:] if not x.startswith("-")), "")
                nama = os.path.basename(skrip)[:28] if skrip and "\n" not in skrip and " " not in skrip else nama
            return f"c:{nama}", nama, "", "chroot"
        return f"n:{nama}", NAMA_SISTEM.get(nama, nama), "", "sistem"

    def _ram(self, pid, mulai, jatah):
        """RAM of a process = PSS. Reading PSS is expensive, so it is kept and read again only when the size changed; in between
        it is estimated from RSS. jatah = [seconds left] for expensive reads in this sample."""
        try:
            with open(f"/proc/{pid}/statm", "rb") as f:
                rss = int(f.read().split()[1])
        except (OSError, IndexError):
            return 0
        x = self.pss.get(pid)
        if x and x[0] == mulai and abs(rss - x[1]) <= max(512, x[1] * 0.08):
            return x[2]
        if jatah[0] > 0:
            t = time.monotonic()
            m = re.search(r"^Pss:\s+(\d+)", baca(f"/proc/{pid}/smaps_rollup"), re.M)
            jatah[0] -= time.monotonic() - t
            if m:
                self.pss[pid] = (mulai, rss, int(m[1]) * 1024)
                return self.pss[pid][2]
        return int(x[2] * rss / x[1]) if x and x[0] == mulai and x[1] else rss * HAL // 3

    def sampel(self, o):
        """o: sistem, kernel (bool), pids (None | group key | "*"), gui (pid of the window)."""
        if self.paket.segarkan() or (o.get("gui") and int(o["gui"]) not in self.saya):
            self.saya = {os.getpid(), int(o.get("gui") or 0)}
            self.kunci.clear()
        jatah = [0.03 if self.t0 else 0.25]
        kini = time.monotonic()
        dt = kini - self.t0 if self.t0 else 0
        self.t0 = kini
        persen, inti, tik = self.cpu()
        tik_total = tik or max(1.0, dt * HZ * INTI)
        stat, grup, milik, jml, jml_kernel = {}, {}, {}, 0, 0
        mau, kernel, total_ram = o.get("pids"), o.get("kernel"), self.ram()
        self.putaran += 1
        lahir = time.clock_gettime(time.CLOCK_BOOTTIME) - dt - 0.5    # started later = really new; monotonic does not count sleep
        ada = {int(p) for p in os.listdir("/proc") if p.isdigit()}
        self.kpid &= ada if self.putaran % 100 else set()  # pids get reused: check them again now and then
        for pid in ada:
            if pid in self.kpid and not kernel:
                jml_kernel += 1
                continue
            try:
                with open(f"/proc/{pid}/stat", "rb") as f:
                    s = f.read()
            except OSError:
                continue
            i = s.rfind(b")")
            comm, r = s[s.find(b"(") + 1:i].decode("utf-8", "replace"), s[i + 2:].split()
            ppid, tick, thr, mulai = int(r[1]), int(r[11]) + int(r[12]), int(r[17]), int(r[19])
            stat[pid] = (tick, mulai)
            lama = self.stat.get(pid)
            d = (tick - lama[0] if lama and lama[1] == mulai else tick if self.stat and mulai / HZ > lahir else 0)
            if ppid == 2 or pid == 2:
                self.kpid.add(pid)
                jml_kernel += 1
                if not kernel:
                    continue
                uid, ram, adj = 0, 0, -1000
                k = ("kernel", "Linux kernel", "", "kernel")
                cmd = []
            else:
                t = self._tetap(pid, comm, mulai, ppid)
                if not t:
                    continue
                jml += 1
                _, _, uid, cmd, chroot = t
                k = self.kunci.get(pid)
                if not k or k[0] is not t:                # a new t object = another process or a changed identity
                    k = self.kunci[pid] = (t, self._kunci(pid, uid, cmd, comm, chroot))
                k = k[1]
                ram = self._ram(pid, mulai, jatah)
                adj = angka(f"/proc/{pid}/oom_score_adj") if k[3] in ("app", "sistem") and uid >= 1000 else -1000
            g = grup.get(k[0])
            if not g:
                g = grup[k[0]] = {"k": k[0], "nama": k[1], "pkg": k[2], "jenis": k[3], "uid": uid, "n": 0, "tik": 0,
                                  "ram": 0, "adj": 9999, "p": []}
            milik[pid] = k[0]
            g["n"] += 1
            g["tik"] += d
            g["ram"] += ram
            if adj is not None:
                g["adj"] = min(g["adj"], adj)
            if mau == "*" or mau == k[0]:
                g["p"].append([pid, (cmd[0] if cmd else comm)[:80], round(100 * d / tik_total, 2), ram, thr, r[0].decode(), mulai])
        self.stat = stat
        for simpan in (self.tetap, self.pss, self.kunci):
            for p in [p for p in simpan if p not in stat]:
                del simpan[p]

        # power: CPU per uid weighted by frequency, then matched with the battery current that is really measured
        uidt = self._uid_waktu()
        delta = {u: (s - self.uidt[u][0], m - self.uidt[u][1]) for u, (s, m) in uidt.items() if u in self.uidt} if self.uidt else {}
        self.uidt = uidt
        bat, layar = self.baterai(), self._layar()
        if bat.get("ma") is not None:                     # arus sesaat meloncat-loncat: dihaluskan (~12 detik)
            sama = self.ma and self.ma[1] == bat["status"] and dt < 60
            self.ma = (self.ma[0] + (bat["ma"] - self.ma[0]) * (1 - math.exp(-dt / 12)) if sama else bat["ma"], bat["status"])
            bat["ma"] = round(self.ma[0], 1)
        gpu = self._gpu()
        tot_s = sum(x[0] for x in delta.values())
        ef_umum = sum(x[1] for x in delta.values()) * 3600 / tot_s if tot_s > 0 else self.daya.rata
        lock = self.pasang_lock(grup, milik)
        for g in grup.values():
            s = g["tik"] / HZ
            du = delta.get(g["uid"])
            if g["k"].startswith("a:") and du and dt:     # includes short processes that are already gone
                s = max(s, min(du[0], s * 1.5 + 0.3))
            ef = du[1] * 3600 / du[0] if du and du[0] > 0.02 else ef_umum
            g["cpu"] = min(100.0, 100 * s * HZ / tik_total) if dt else 0.0
            g["ma"] = s * ef / dt if dt else 0.0
            if g["k"].startswith("a:") and g["uid"] in uidt:
                g["cpu_s"], g["mah"] = (round(x, 2) for x in uidt[g["uid"]])
        neraca = self.daya.neraca(bat, layar, gpu, sum(g["ma"] for g in grup.values()), dt)
        tampil, tutup = [], [0, 0.0, 0.0, 0]
        for g in grup.values():
            g["ma"] *= neraca["skala"]
            g["porsi"] = 100 * g["ma"] / neraca["total"] if neraca["total"] else 0.0
            if g["jenis"] == "sistem" and not o.get("sistem"):
                tutup = [tutup[0] + g["n"], tutup[1] + g["cpu"], tutup[2] + g["porsi"], tutup[3] + g["ram"]]
                continue
            g["lindung"] = g["pkg"] in LINDUNG or g["jenis"] == "ini"
            g.pop("tik")
            for x in ("cpu", "ma", "porsi"):
                g[x] = round(g[x], 2)
            tampil.append(g)
        return {"t": time.time(), "dt": round(dt, 2), "root": ROOT, "nproses": jml, "nkernel": jml_kernel,
                "cpu": {"persen": persen if persen is not None else round(sum(g["cpu"] for g in tampil), 1), "inti": inti,
                        "mhz": self._mhz(), "suhu": (angka(self.zona) or 0) / 1000 if self.zona else None,
                        "utuh": persen is not None},
                "ram": total_ram, "bat": bat, "neraca": neraca, "gpu": gpu, "tutup": tutup, "grup": tampil, "lock": lock,
                "nyala": float((baca("/proc/uptime") or "0").split()[0]) or time.clock_gettime(time.CLOCK_BOOTTIME)}

    @staticmethod
    def _mhz():
        return [(angka(p + "/scaling_cur_freq") or 0) // 1000 for p in sorted(glob.glob("/sys/devices/system/cpu/cpufreq/policy*"))]

    @staticmethod
    def _gpu():
        x = re.match(r"\s*(\d+)", baca("/sys/class/kgsl/kgsl-3d0/gpu_busy_percentage"))
        f, m = angka("/sys/class/kgsl/kgsl-3d0/gpuclk"), angka("/sys/class/kgsl/kgsl-3d0/max_gpuclk")
        return {"persen": int(x[1]), "mhz": (f or 0) // 1000000, "maks": (m or 0) // 1000000} if x else None

    @staticmethod
    def _layar():
        for d in sorted(glob.glob("/sys/class/backlight/*")):
            v, m = angka(d + "/brightness"), angka(d + "/max_brightness")
            if v is not None and m:
                return v / m
        return None

    # ---------- other requests ----------
    def info(self, o):
        path = self.paket.apk.get(o["pkg"])
        if not path:
            return {"pkg": o["pkg"], "nama": "", "ikon": "", "cap": ""}
        cap = path.split("/")[-2] if path.startswith("/data") else str(int(os.stat(path).st_mtime)) + path
        if o.get("cap") == cap:
            return {"pkg": o["pkg"], "sama": True}
        nama, png, penuh = tm_apk.info(path, o.get("uk", 96))
        return {"pkg": o["pkg"], "nama": nama, "ikon": base64.b64encode(png).decode(), "penuh": penuh, "cap": cap}

    def rinci(self, o):
        """Real RAM (PSS + swap) of some pids; expensive, so only for the detail page."""
        hasil = {}
        for pid in o["pids"][:40]:
            m = dict(re.findall(r"^(\w+):\s+(\d+)", baca(f"/proc/{int(pid)}/smaps_rollup"), re.M))
            if m:
                hasil[pid] = [int(m.get("Pss", 0)) * 1024, int(m.get("SwapPss", m.get("Swap", 0))) * 1024]
        return {"pss": hasil}

    def riwayat(self, _):
        """Long-term use: CPU energy per uid since boot + what batterystats noted since the last full charge."""
        self.paket.segarkan()
        pakai, jam = {}, 0.0
        if ROOT:
            uid = None
            for br in perintah("/system/bin/dumpsys", "batterystats", "--usage").splitlines():
                m = re.match(r"\s+UID (\S+): ([\d.E-]+)", br)
                if m:
                    x = re.match(r"u(\d+)a(\d+)$", m[1])
                    uid = int(x[1]) * 100000 + 10000 + int(x[2]) if x else int(m[1]) if m[1].isdigit() else None
                elif uid is not None and re.match(r"\s{6,}\w+=", br):
                    d = pakai.setdefault(uid, {})
                    for k, v in re.findall(r"(\w+)=([\d.E-]+)", br):
                        d[k] = d.get(k, 0) + float(v)
                    uid = None
                else:
                    uid = None
            m = re.search(r"^9,0,l,bt,\d+,(\d+),", self.batterystats(), re.M)
            jam = int(m[1]) / 3.6e6 if m else 0
        nama = {}
        cpu = self._uid_waktu()
        for u in set(cpu) | set(pakai):
            nama[u] = self.pemilik(u)
        return {"cpu": {u: [round(s, 1), round(m, 3)] for u, (s, m) in cpu.items()}, "pakai": pakai, "jam_bat": jam,
                "jam_nyala": time.clock_gettime(time.CLOCK_BOOTTIME) / 3600, "nama": nama, "bat": self.baterai()}

    def pemilik(self, uid):
        """uid -> [main package, kind]"""
        p = self.paket.per_uid.get(uid, [])
        return ["com.termux" if "com.termux" in p else min(p, key=len) if p else "", "app" if any(x in self.paket.luar for x in p) else "sistem"]

    def isi_root(self, lama):
        """uid 0 is many programs in one: name those that used the most CPU in the last `lama` seconds (as far as they still run)."""
        kini, pakai = time.clock_gettime(time.CLOCK_BOOTTIME), {}
        for pid, (t, k) in dict(self.kunci).items():
            if t[2] == 0 and pid in self.stat:
                tik, mulai = self.stat[pid]
                umur = max(1.0, kini - mulai / HZ)
                pakai[k[1]] = pakai.get(k[1], 0) + tik / HZ * min(1.0, lama / umur)
        tot = sum(pakai.values())
        return [n for n, v in sorted(pakai.items(), key=lambda x: -x[1])[:3] if v > 0.15 * tot]

    def drain(self, o):
        """Battery report since the snapshot o["prev"], or since the last full charge if that is later or there is no snapshot.
        "snap" is the snapshot to compare with next time."""
        if not ROOT:
            return {"gagal": "root"}
        self.paket.segarkan()
        teks = self.batterystats(5)
        mulai, kini = tm_drain.counters(teks, self.daya.bobot)
        if not kini or not mulai:
            return {"gagal": "batterystats"}
        lama = o.get("prev") or {}
        sah = lama.get("v") == 2 and abs(lama["start"] - mulai) < 120 and lama["t"] > mulai
        sejak = lama["t"] if sah else mulai
        d, hist = self.daya, tm_drain.history(teks, sejak)
        r = tm_drain.analyse(kini, lama["u"] if sah else {}, hist, sejak, self.baterai().get("kap") or d.kapasitas,
                             {"awake": d.siaga, "radio": d.p.get("radio.active", 120.0), "gps": d.p.get("gps.on", 50.0),
                              "idle": d.siaga / 2, "screen": d.layar_nyala + 0.35 * d.layar_penuh}, o.get("usual"))
        r["kind"], r["late"] = "run" if sah else "charge", r["t0"] - sejak > 900      # late: Android dropped the oldest history
        for a in r["apps"]:
            a["pkg"], a["kind"] = self.pemilik(a["uid"])
            if a["uid"] == 0:
                a["who"] = self.isi_root(r["t1"] - r["t0"])
        for x in r["stretches"]:
            x.append(self.pemilik(x[2])[0] if x[2] is not None else "")
        return {"report": r, "snap": {"v": 2, "t": round(time.time(), 1), "start": mulai, "u": kini}}

    def henti(self, o):
        pkg, user = o["pkg"], int(o["user"])
        if not ROOT:
            return {"ok": False, "pesan": "Root mode is needed"}
        if pkg in LINDUNG or not re.fullmatch(r"[\w.]+", pkg) or pkg not in self.paket.apk:
            return {"ok": False, "pesan": "This app is protected"}
        perintah("/system/bin/am", "force-stop", "--user", str(user), pkg)
        time.sleep(0.4)
        uid = next((u for u, p in self.paket.per_uid.items() if pkg in p and u // 100000 == user), None)
        sisa = [p for p in os.listdir("/proc") if p.isdigit() and baca(f"/proc/{p}/cmdline").split("\0")[0].split(":")[0] == pkg
                and self._uid(p) == uid]
        return {"ok": not sisa, "pesan": "App stopped" if not sisa else "The app restarted right away"}

    @staticmethod
    def _uid(pid):
        try:
            return os.stat(f"/proc/{pid}").st_uid
        except OSError:
            return -1

    def bunuh(self, o):
        """Stops one process. Only of ordinary apps, Termux or the chroot; the core of Android is refused."""
        pid, mulai = int(o["pid"]), int(o["mulai"])
        s = baca(f"/proc/{pid}/stat")
        if not s or int(s[s.rfind(")") + 2:].split()[19]) != mulai:
            return {"ok": True, "pesan": "The process is already gone"}
        t = self._tetap(pid, s[s.find("(") + 1:s.rfind(")")], mulai, 0)
        jenis = self._kunci(pid, t[2], t[3], t[1], t[4]) if t else ("", "", "", "")
        if pid < 2 or pid in self.kpid or jenis[3] not in ("app", "chroot") or jenis[2] in LINDUNG - {"com.termux"}:
            return {"ok": False, "pesan": "This process is protected"}
        try:
            os.kill(pid, signal.SIGTERM)
            for _ in range(15):
                time.sleep(0.1)
                if not os.path.exists(f"/proc/{pid}"):
                    return {"ok": True, "pesan": "Process stopped"}
            os.kill(pid, signal.SIGKILL)
            return {"ok": True, "pesan": "Process killed"}
        except ProcessLookupError:
            return {"ok": True, "pesan": "Process stopped"}
        except OSError as e:
            return {"ok": False, "pesan": e.strerror or "Failed"}

    def setelan(self, o):
        if not re.fullmatch(r"[\w.]+", o["pkg"]):
            return {"ok": False}
        perintah("/system/bin/am", "start", "--user", str(int(o["user"])), "-a", "android.settings.APPLICATION_DETAILS_SETTINGS",
                 "-d", "package:" + o["pkg"])
        return {"ok": True}


def layani():
    """Answers requests until stdin closes (the window is gone), then ends too."""
    p, tulis = Pengumpul(), threading.Lock()
    keluar = os.fdopen(os.dup(1), "w", encoding="utf-8")
    CEPAT, lambat = ("sampel",), threading.Lock()

    def jawab(q):
        try:
            if q["cmd"] not in ("sampel", "info", "rinci", "riwayat", "drain", "henti", "bunuh", "setelan"):
                raise ValueError("unknown request")
            if q["cmd"] in CEPAT:
                r = getattr(p, q["cmd"])(q)
            else:
                with lambat:
                    r = getattr(p, q["cmd"])(q)
        except Exception as e:
            r = {"galat": f"{type(e).__name__}: {e}"[:200]}
        try:
            with tulis:
                keluar.write(json.dumps({"id": q.get("id"), "r": r}, separators=(",", ":")) + "\n")
                keluar.flush()
        except (OSError, ValueError):
            os._exit(0)

    with tulis:
        keluar.write(json.dumps({"id": 0, "r": {"root": ROOT, "pid": os.getpid()}}) + "\n")
        keluar.flush()
    for br in sys.stdin:
        try:
            q = json.loads(br)
        except ValueError:
            continue
        if q["cmd"] in CEPAT:
            jawab(q)
        else:
            threading.Thread(target=jawab, args=(q,), daemon=True).start()


if __name__ == "__main__":
    if "--layani" in sys.argv:
        try:
            layani()
        except BrokenPipeError:                       # the window closed while the collector was starting
            os._exit(0)
    else:
        p = Pengumpul()
        o = {"sistem": "--all" in sys.argv, "kernel": "--all" in sys.argv}
        p.sampel(o)
        time.sleep(3)
        t, c = time.monotonic(), time.process_time()
        d = p.sampel(o)
        t, c = time.monotonic() - t, time.process_time() - c
        for g in sorted(d["grup"], key=lambda g: -g["porsi"])[:25]:
            print(f"{g['porsi']:6.2f}% bat {g['ma']:7.2f} mA {g['cpu']:6.2f}% cpu {g['ram'] >> 20:5d} MB {g['n']:3d}p {g['adj']:5d} {g['jenis']:7s} {g['nama'][:32]:32s} {g['wl']}")
        d.pop("grup")
        print(json.dumps(d, indent=None))
        print(f"cost of a sample: {t * 1000:.0f} ms, cpu {c * 1000:.0f} ms")
