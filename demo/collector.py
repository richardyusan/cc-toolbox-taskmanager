#!/usr/bin/env python3
"""Stand-in for tm_data.py with invented apps and numbers: for screenshots, and to try the window without root.
Started by demo/run.sh. The drain report goes through the real analyzer (tm_drain.py)."""
import base64, io, json, math, os, random, sys, time
sys.dont_write_bytecode = True
sys.path[:0] = [p for p in (os.environ.get("TM_APP", ""), os.path.join(os.path.dirname(os.path.abspath(__file__)), "../termux/bin/taskmanager")) if p]
import tm_drain
from PIL import Image, ImageDraw
from tm_lukis import huruf

GB, MB, CAP = 1 << 30, 1 << 20, 4000
# name, package, uid, processes, CPU %, RAM MB, adj, wake lock tags, held ms, seconds since the last lock, total seconds, colours
APPS = [
    ("Maps", "demo.maps", 10201, 3, 5.6, 486, 200, ["navigation:gps"], 1284000, 0, 2710, "#34D399", "#059669"),
    ("Music", "demo.music", 10202, 2, 1.9, 214, 200, ["AudioMix", "playback"], 372000, 0, 5160, "#FB7185", "#E11D48"),
    ("Browser", "demo.browser", 10203, 6, 2.8, 742, 700, [], 0, None, 96, "#60A5FA", "#2563EB"),
    ("Chat", "demo.chat", 10204, 2, 0.9, 268, 900, [], 0, 34, 1420, "#4ADE80", "#16A34A"),
    ("Photos", "demo.photos", 10205, 1, 0.5, 331, 905, [], 0, 71, 388, "#FBBF24", "#EA580C"),
    ("Mail", "demo.mail", 10206, 1, 0.1, 158, 910, [], 0, None, 204, "#38BDF8", "#0284C7"),
    ("Weather", "demo.weather", 10207, 1, 0.1, 97, 915, [], 0, None, 41, "#A5B4FC", "#4F46E5"),
    ("Fitness", "demo.fitness", 10208, 2, 0.3, 143, 250, [], 0, None, 890, "#F472B6", "#BE185D"),
    ("Shop", "demo.shop", 10209, 1, 0.0, 188, 935, [], 0, None, 655, "#FDBA74", "#C2410C"),
    ("Notes", "demo.notes", 10210, 1, 0.0, 84, 940, [], 0, None, 0, "#FDE047", "#CA8A04"),
]
NAMA = {a[1]: a for a in APPS}
random.seed(7)
T0 = time.time()


def ikon(nama, a, b, n=144):
    im = Image.composite(Image.new("RGB", (n, n), b), Image.new("RGB", (n, n), a), Image.linear_gradient("L").resize((n, n)))
    ImageDraw.Draw(im).text((n / 2, n / 2), nama[0], font=huruf(round(n * 0.62), 700), fill="#FFFFFF", anchor="mm")
    b = io.BytesIO()
    im.save(b, "PNG")
    return base64.b64encode(b.getvalue()).decode()


def getar(x, s=0.25):
    return x * (1 + s * math.sin(time.time() / 7 + x * 9) + s * (random.random() - 0.5))


def sampel(o):
    g = []
    for i, (n, p, uid, k, cpu, ram, adj, wl, ms, ago, tot, *_) in enumerate(APPS):
        g.append(dict(k=f"a:{uid}", nama=n, pkg=p, jenis="app", uid=uid, n=k, cpu=round(getar(cpu), 2), ram=ram * MB, adj=adj, cpu_s=round(tot * 1.7 + 60),
                      mah=round(tot * 0.011 + 0.8, 1), lindung=False, wl=dict(cpu=wl, screen=[], ms=ms + (time.time() - T0) * 1000 * bool(wl), ago=ago, total=tot)))
    g.append(dict(k="ini", nama="Task Manager (this app)", pkg="", jenis="ini", uid=10104, n=2, cpu=round(getar(1.2), 2), ram=92 * MB, adj=0, lindung=True, wl=dict(cpu=[], screen=[], ms=0, ago=None, total=None)))
    tutup = [168, round(getar(4.1), 1), 9.4, 2.1 * GB]
    if o.get("sistem"):
        g.append(dict(k="n:system_server", nama="Android System", pkg="", jenis="sistem", uid=1000, n=1, cpu=round(getar(2.6), 2), ram=412 * MB, adj=-900, lindung=True, wl=dict(cpu=[], screen=[], ms=0, ago=12, total=1830)))
        g.append(dict(k="n:surfaceflinger", nama="SurfaceFlinger (display)", pkg="", jenis="sistem", uid=1000, n=1, cpu=round(getar(1.5), 2), ram=61 * MB, adj=-1000, lindung=True, wl=dict(cpu=[], screen=[], ms=0, ago=None, total=None)))
        tutup = [0, 0, 0, 0]
    layar, gpu = 148.0, round(getar(24), 1)
    for x in g:
        x["ma"] = round(x["cpu"] * 13.5, 1)
    cpu = sum(x["ma"] for x in g) + tutup[1] * 9
    total = round(layar + gpu + cpu + 41, 1)
    for x in g:
        x["porsi"] = round(100 * x["ma"] / total, 2)
        x["p"] = []
        if o.get("pids") in ("*", x["k"]):
            for i in range(x["n"]):
                b = x["pkg"] or x["nama"]
                x["p"].append([4000 + x["uid"] % 1000 * 7 + i, b + ("", ":push", ":service", ":render", ":gpu", ":worker")[i], round(x["cpu"] * (0.7 if not i else 0.3 / max(1, x["n"] - 1)), 2),
                               round(x["ram"] * (0.6 if x["n"] > 1 and not i else 1 if x["n"] == 1 else 0.4 / (x["n"] - 1))), 38 + 11 * i, "S" if i else "R", 1])
    lock = [[x["k"], x["pkg"], t, "cpu", x["wl"]["ms"]] for x in g for t in x["wl"]["cpu"]]
    persen = round(sum(x["cpu"] for x in g) + tutup[1], 1)
    return dict(t=time.time(), dt=3.0, root=True, nproses=214, nkernel=310, lock=lock, tutup=tutup, grup=g, nyala=190000.0,
                cpu=dict(persen=persen, inti=[persen] * 8, mhz=[1228, 1766], suhu=41.0, utuh=True),
                ram=dict(total=8 * GB, pakai=int(4.7 * GB), swap_total=4 * GB, swap=1 * GB),
                bat=dict(persen=68, status="Discharging", ma=total, suhu=33.0, kap=CAP),
                neraca=dict(total=total, terukur=True, skala=1.0, layar=layar, gpu=gpu, cpu=round(cpu, 1), lain=41.0, jam=round(100 * total / CAP, 2), kap=CAP, pabrik=True, layar_ada=True))


def info(o):
    n, p, *_, a, b = NAMA[o["pkg"]]
    return dict(pkg=p, nama=n, ikon=ikon(n, a, b), penuh=True, cap="demo5")


def kurva(t0, t1, lv, layar):
    """A level curve: fast while the screen is on, slow while it is off."""
    out, t = [], t0
    while t < t1:
        on = any(a <= (t - t0) / (t1 - t0) < b for a, b in layar)
        out.append([round(t), round(lv), int(on), 0])
        lv -= (0.115 if on else 0.019) * (t1 - t0) / 60 / 90
        t += (t1 - t0) / 90
    return out + [[round(t1), round(lv), 1, 0]]


def laporan(t0, t1, lv, layar, bobot):
    #        mAh   off  cpu_s cpu_off awake wakeups jobs radio gps  MB
    u = {10201: [96, 71, 2300, 1720, 2710, 14, 40, 610, 2380, 41], 10209: [43, 43, 1130, 1130, 4655, 212, 610, 540, 0, 63],
         10204: [21, 12, 640, 350, 1420, 58, 120, 480, 0, 38], 10202: [34, 26, 1010, 760, 5160, 3, 8, 220, 0, 122],
         10203: [118, 3, 3100, 90, 96, 4, 22, 900, 0, 310], 10205: [16, 11, 420, 300, 388, 9, 340, 60, 0, 240],
         10206: [6, 5, 160, 130, 204, 31, 90, 150, 0, 9], 10208: [9, 7, 260, 200, 890, 44, 30, 20, 60, 2],
         10207: [2.2, 2.1, 60, 55, 41, 12, 20, 30, 0, 4], 1000: [58, 40, 1700, 1200, 1830, 160, 0, 40, 0, 6], 0: [31, 22, 900, 640, 0, 0, 0, 30, 0, 1]}
    d, on = t1 - t0, sum(b - a for a, b in layar)
    c = kurva(t0, t1, lv, layar)
    mah = (c[0][1] - c[-1][1]) / 100 * CAP
    h = dict(begin=t0, end=t1, on_s=on * d, off_s=(1 - on) * d, awake_s=0.27 * (1 - on) * d, plug_s=0, charged_mah=0, on_mah=mah * 0.64, off_mah=mah * 0.36,
             lv0=lv, lv1=c[-1][1], curve=c, top={10203: 2900, 10201: 1100, 10204: 1500, 10202: 240, 10206: 200, 10205: 260}, last_top={},
             stretches=[[round(t0 + 0.61 * d), 1260, 10209, "*job*/demo.shop/.SyncService", "demo.shop"], [round(t0 + 0.32 * d), 840, 10201, "navigation:gps", "demo.maps"]])
    r = tm_drain.analyse({k: [x * bobot.get(k, 1) * 0.68 for x in v] for k, v in u.items()}, {}, h, t0, CAP, dict(awake=14, radio=90, gps=50, idle=6, screen=190),
                         {10209: 0.12, 10204: 0.09, 10202: 0.1})
    r.update(kind="run", late=False)
    for a in r["apps"]:
        n = next((x[1] for x in APPS if x[2] == a["uid"]), "")
        a["pkg"], a["kind"] = n, "app" if n else "sistem"
    return r


def drain(o):
    kini = time.time()
    return {"report": laporan(kini - 7.4 * 3600, kini, 86, ((0.04, 0.13), (0.42, 0.47), (0.78, 0.86), (0.985, 1)), {10209: 2.1, 10201: 1.1}), "snap": {"v": 2, "t": kini, "start": kini - 90000, "u": {}}}


def riwayat(o):
    u = {str(a[2]): [a[10] * 1.7, a[10] * 0.09 + 20] for a in APPS}
    pakai = {"10201": {"cpu": 9, "screen": 60, "wakelock": 14, "sensors": 21}, "10203": {"cpu": 22, "screen": 210}, "10204": {"cpu": 8, "screen": 120, "wakelock": 6},
             "10202": {"cpu": 5, "wakelock": 25}, "10205": {"cpu": 4, "screen": 30, "camera": 26}}
    return dict(cpu=u, pakai=pakai, jam_bat=14.0, jam_nyala=52.8, nama={str(a[2]): [a[1], "app"] for a in APPS}, bat=dict(kap=CAP))


def jurnal(p):
    """Earlier reports and events, so that the event log has something to show."""
    k = time.time()
    r = [laporan(k - 29 * 3600, k - 21 * 3600, 97, ((0.1, 0.2), (0.7, 0.8)), {10209: 0.1, 10201: 0.05}), laporan(k - 20.5 * 3600, k - 9 * 3600, 71, ((0, 0.05), (0.92, 1)), {10209: 0.4, 10201: 0.02})]
    e = [dict(t=round(k - 7.1 * 3600), k="aksi", nama="Shop", pkg="demo.shop", judul="Force stop: Shop", ket="App stopped"),
         dict(t=round(k - 7.3 * 3600), k="drain", nama="Shop", pkg="demo.shop", judul="Shop drains in the background", ket="≈ 164 mA · 4.1% per hour · CPU 9.8%"),
         dict(t=round(k - 240), k="lock", nama="Maps", pkg="demo.maps", judul="Maps keeps the phone awake", ket="navigation:gps · held for 21m 24s")]
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump({"reports": r, "events": e}, open(p, "w"))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--journal"]:
        jurnal(sys.argv[2])
        sys.exit()
    lain = dict(henti=lambda o: dict(ok=True, pesan="App stopped"), bunuh=lambda o: dict(ok=True, pesan="Process stopped"), setelan=lambda o: dict(ok=True),
                rinci=lambda o: dict(pss={str(p): [0, 12 * MB] for p in o["pids"]}))
    cmd = dict(sampel=sampel, info=info, drain=drain, riwayat=riwayat, **lain)
    print(json.dumps({"id": 0, "r": {"root": True, "pid": os.getpid()}}), flush=True)
    for br in sys.stdin:
        q = json.loads(br)
        print(json.dumps({"id": q["id"], "r": cmd[q["cmd"]](q)}), flush=True)
