#!/usr/bin/env python3
"""Tests without a phone or a window: power model, wake locks, drain analyzer, vector icons and every drawing.

    python3 tests/test.py"""
import io, os, sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../termux/bin/taskmanager"))
import tm_daya, tm_drain as D, tm_lukis as L, tm_vektor, tm_wakelock as W
from PIL import Image


def test_power():
    d = tm_daya.Daya()
    b = d.bobot([300000, 1766400, 825600, 2803200])
    assert b[0] < b[1] and b[2] < b[3] and b[3] > b[1], b                  # big cores at a high clock cost the most
    n = d.neraca({"ma": 300, "status": "Discharging", "kap": 4000}, 0.3, None, 50, 3)
    assert n["terukur"] and abs(n["layar"] + n["gpu"] + n["cpu"] + n["lain"] - 300) < 1, n
    n = d.neraca({"ma": 60, "status": "Discharging", "kap": 4000}, 1.0, {"persen": 90, "mhz": 700, "maks": 710}, 500, 3)
    assert n["skala"] < 1 and n["layar"] + n["gpu"] + n["cpu"] <= 60.5, n   # the model must not exceed the measured current
    n = d.neraca({"ma": 2500, "status": "Charging", "kap": 4000}, 0.3, None, 50, 3)
    assert not n["terukur"] and n["total"] < 1000, n                        # charging current is not consumption
    assert d.neraca({"persen": None, "status": ""}, None, None, 0, 0)["total"] > 0
    v = [tm_daya.dampak(x, 4000)[0] for x in (0, 5, 20, 80, 400)]
    assert v == sorted(v) and v[0] == 0 and v[-1] == 100, v
    assert tm_daya.dampak(10, 4000, wl=["x"])[0] > tm_daya.dampak(10, 4000)[0] > tm_daya.dampak(10, 4000, depan=True)[0]


POWER = """
Wake Locks: size=8
  PARTIAL_WAKE_LOCK              'plain' ACQ=-1m2s3ms LONG (uid=10111 pid=4242)
  PARTIAL_WAKE_LOCK              'no pid' ACQ=-5ms (uid=10112)
  PARTIAL_WAKE_LOCK              '*job*/com.a/.B' ACQ=-2s0ms (uid=1000 pid=900 ws=WorkSource{10113 com.a, 1010114 com.b})
  PARTIAL_WAKE_LOCK              'chain' ACQ=-2s0ms (uid=1000 pid=900 ws=WorkSource{ chains=WorkChain{(10115, x), (1000, y)}})
  PARTIAL_WAKE_LOCK              'dozing' DISABLED ACQ=-9s0ms (uid=10116 pid=77)
  SCREEN_BRIGHT_WAKE_LOCK        'video' ACQ=-3s0ms (uid=10117 pid=78)
  PROXIMITY_SCREEN_OFF_WAKE_LOCK 'near' ACQ=-3s0ms (uid=10118 pid=79)
  DOZE_WAKE_LOCK                 'doze' ACQ=-3s0ms (uid=1000 pid=900)

Suspend Blockers: size=4
"""


def test_wake_locks():
    h = {x["tag"]: x for x in W.held(POWER)}
    assert set(h) == {"plain", "no pid", "*job*/com.a/.B", "chain", "video"}, set(h)       # disabled, proximity and doze do not count
    assert h["plain"]["uids"] == [10111] and h["plain"]["pid"] == 4242 and h["plain"]["ms"] == 62003
    assert h["no pid"]["uids"] == [10112] and h["no pid"]["pid"] == 0
    assert h["*job*/com.a/.B"]["uids"] == [10113, 1010114]                               # charged to the apps, not to Android
    assert h["chain"]["uids"] == [10115]
    assert h["video"]["kind"] == "screen" and h["plain"]["kind"] == "cpu"
    assert W.held("Wake Locks: size=0\n\n") == [] and W.held("") == []
    now = time.time()
    stamp = lambda ago: time.strftime("%m-%d %H:%M:%S.000", time.localtime(now - ago))
    log = "\nWake Lock Log\n" + "".join(f"  {stamp(a)} - {u} (x) - {e}\n" for a, u, e in (
        (900, 10001, "ACQ old (partial)"), (50, 10002, "ACQ a (partial)"), (40, 10002, "REL a"), (20, 10003, "ACQ s (full)"))) + "  -\n  Events: 4\n"
    r = W.recent(log, now)
    assert set(r) == {10002} and 39 <= r[10002] <= 42, r
    assert W.totals("9,10002,l,awl,5000,20\n9,0,l,awl,7,0\n") == {10002: 5000, 0: 7}
    assert W.kernel("night_backup PowerManagerService.WakeLocks\n") == ["night_backup"]
    g = [{"k": "c:python", "nama": "python"}, {"k": "c:night-backup", "nama": "night-backup"}]
    assert W.match_script("night_backup", g) == "c:night-backup" and W.match_script("other", g) is None


def stats(uid_lines, events, start=1.7e12):
    head = f"9,0,l,bt,1,1,1,1,1,{start:.0f},1,1\n9,0,l,gcf,300000,1800000,800000,2800000\n"
    return head + "".join(x + "\n" for x in uid_lines) + '9,hsp,1,10001,"game"\n9,hsp,2,10002,"*sync*,x"\n' + "".join(f"9,h,{e}\n" for e in events)


def test_drain():
    ma = lambda f: [30, 90, 60, 400]
    t = stats(['9,10001,l,ctf,A,4,0,3600000,0,0,0,0,0,0', '9,10002,l,ctf,A,4,0,0,0,360000,0,0,0,360000', "9,10002,l,awl,1800000,1700000",
               '9,10002,l,wua,*walarm*:a,b,90', '9,10002,l,jb,"x,y",60000,3,60000,3', "9,10002,l,nt,0,1048576,0,0,1,1,0,0,30000000,2"],
              ["0:TIME:1700000000000", "0,Bl=80,Bcc=3200,+r,+S,+Etp=1", "3600000,Bcc=3000,Bl=75", "0,-S,-r,-Etp=1", "3600000,+r,+w=2", "1000,-r", "1000,+r",
               "1800000,-r,-w=2", "1799000,Bcc=2900,Bl=72", "400,Bcc=2400", "10,Bcc=2900", "0,+S"])
    start, u = D.counters(t, ma)
    assert start == 1.7e9 and u[10001][0] == 90 and u[10001][1] == 0 and u[10002][:2] == [40, 40], u
    assert u[10002][4:8] == [1800, 90, 60, 30] and u[10002][9] == 1, u
    h = D.history(t, start)
    assert h["on_s"] == 3600 and abs(h["off_s"] - 7201.4) < 0.1 and abs(h["awake_s"] - 1801) < 1, h
    assert abs(h["on_mah"] - 200) < 1 and abs(h["off_mah"] - 100) < 1, h                 # the 500 mAh jump of the gauge is ignored
    assert h["top"] == {10001: 3600.0} and h["lv0"] == 80 and h["lv1"] == 72
    assert [x[1:] for x in h["stretches"]] == [[1802, 10002, "*sync*,x"]], h["stretches"]
    assert h["curve"][0][1:] == [80, 1, 0] and h["curve"][-1][1:] == [72, 1, 0]
    p = {"awake": 14, "radio": 120, "gps": 50, "idle": 5, "screen": 100}
    r = D.analyse(u, {}, h, start, 4000, p)
    game, sync = (next(a for a in r["apps"] if a["uid"] == x) for x in (10001, 10002))
    assert game["mah"] == 90 and game["bg"] == 0 and game["level"] == D.FINE, game        # playing a game is not a drain
    assert sync["level"] == D.DRAIN and r["apps"][0] is sync and sync["bg"] == sync["mah"] > 40, sync
    assert abs(r["screen"] + r["apps_mah"] + r["rest"] - r["used"]) < 0.5 and r["used"] == 300
    assert "woke phone 90×" in D.causes(sync, L.lama) and "sleeping" in D.advice(sync, "app") and D.advice(game, "app") == "No action needed."
    half = D.history(t, start + 1800)                                                    # start in the middle of a stretch
    assert half["on_s"] == 1800 and half["begin"] == start + 1800
    again = D.analyse(u, {str(k): v for k, v in u.items()}, half, start + 1800, 4000, p)  # nothing changed since the snapshot
    assert again["apps"] == [] and D.analyse({}, {}, D.history("", 5), 5, 4000, p)["used"] == 0
    assert D.judge(0)[0] == 0 and D.judge(0.1)[1] == D.FINE and D.judge(1)[1] == D.DRAIN and D.judge(3, mah=0.5)[1] == D.FINE
    assert D.judge(0.3, ratio=4)[0] > D.judge(0.3)[0] and D.judge(0.1, awake_share=0.5)[1] >= D.WATCH
    assert D.baseline([r, r]) == {} and D.baseline([r, r, r])[10002] == sync["rate"]


def test_vector():
    t = [p for s, _ in tm_vektor.jalur("M4,4h16v16h-16zM8 8 8,16 16,16 16 8Z") for p in s]
    assert (20.0, 20.0) in t and (16.0, 8.0) in t, t
    assert tm_vektor.jalur("M12 2a10 10 0 1010 10A10 10 0 0012 2z")[0][1]   # arc flags without spaces
    isi = [("vector", {}), ("path", {tm_vektor.JALUR: (3, 0, "M0,0H24V24H0ZM8,8V16H16V8Z"), tm_vektor.ISI: (0x1c, 0xff00ff00, "")})]
    im = tm_vektor.gambar(isi, 48, lambda v: (0, 255, 0, 255) if v else None)
    assert im.getpixel((2, 2))[3] == 255 and im.getpixel((24, 24))[3] == 0  # a hole stays a hole


def test_drawings():
    wl = dict(cpu=["x" * 90], screen=[], ms=9e9, ago=0, total=999999)
    g = dict(k="a:1", nama="An app with an extraordinarily long name indeed 中文 😀", pkg="a.b", jenis="app", uid=1010001, n=99, cpu=100.0,
             ram=6 << 30, ma=2000.0, porsi=100.0, adj=900, wl=wl, nilai=100, tingkat=(3, "Draining"), jam=50.0, p=[])
    kosong = dict(g, nama="", pkg="", jenis="kernel", uid=0, n=1, cpu=0.0, ram=0, ma=0.0, porsi=0.0, adj=9999, wl=None, nilai=0, tingkat=(0, "Light"), jam=0.0)
    n0 = dict(total=0, layar=0, gpu=0, cpu=0, lain=0, jam=None, layar_ada=False)
    d0 = dict(cpu=dict(persen=0.0, mhz=[], suhu=None, utuh=False), ram=dict(total=0, pakai=0, swap_total=0, swap=0), bat=dict(persen=None, status=""), neraca=n0)
    d1 = dict(cpu=dict(persen=100.0, mhz=[1766, 2803, 2841], suhu=99.0, utuh=True), ram=dict(total=6 << 30, pakai=6 << 30, swap_total=4 << 30, swap=4 << 30),
              bat=dict(persen=100, status="Full", suhu=60.0), neraca=dict(total=5000, layar=2000, gpu=2000, cpu=900, lain=100, jam=125.0, layar_ada=True))
    r0 = D.analyse({}, {}, D.history("", 5), 5, 4000, dict(awake=1, radio=1, gps=1, idle=1, screen=1))
    r1 = dict(r0, t1=10 ** 6, used=9999.0, on_mah=5e3, off_mah=5e3, on_s=5e5, off_s=5e5, awake_s=5e5, charged=9999, screen=3e3, apps_mah=3e3, rest=4e3,
              curve=[[5, 100, 1, 0], [6, 100, 0, 1], [5000, 0, 1, 1], [10 ** 6, 50, 0, 0]])
    a = dict(level=2, mah=9999.0, score=100, bg=1.0)
    for W_, s, gelap in ((1080, 1.0, True), (1080, 1.0, False), (720, 0.667, True), (2246, 1.0, True), (1440, 1.33, False)):
        l = L.Lukis(W_, s, gelap)
        gb = [l.ringkasan(d0, [], []), l.ringkasan(d1, [0, 100] * 30, [0] * 60), l.neraca(d0), l.neraca(d1), l.catatan("x " * 200, judul="y" * 90)]
        gb += [l.drain_atas(r, "t " * 60, "v " * 90, w) for r in (r0, r1) for w in ("merah", "hijau")] + [l.strip("gembok", "oranye", "x " * 90, "y " * 90)]
        gb += [l.baris_log("log", "biru", "x " * 90, "y " * 90, "00:00", b) for b in (True, False)]
        for x in (g, kosong):
            av = l.avatar(x, None, 96)
            gb += [l.baris(x, av, x["tingkat"], 6 << 30, m) for m in ("baterai", "cpu", "ram", "wake")] + [l.identitas(x, l.avatar(x, b"broken", 128))]
            gb += [l.dampak(x, x["nilai"], x["tingkat"], x["jam"], ["reason " * 30], "advice " * 30)]
            gb += [l.baris_riwayat(x, av, x["porsi"], "1 mAh", "note", [("CPU", 0, "biru")], 0, x["tingkat"])]
            gb += [l.baris_drain(x, av, dict(a, level=n), ["why"] * 60 + ["y " * 200], [(1, "biru"), (0, "ungu")], 0, "DRAINER") for n in range(3)]
            gb += [l.baris_proses([1, "/a/b/" + "c" * 200, 100.0, 1 << 33, 999, "S", 0], x, True), l.riwayat_atas("a", "b", "c", [("x", 0, "biru")])]
        for im in gb:
            assert im.mode == "RGB" and 0 < im.width <= W_ and im.height > 0
            assert Image.open(io.BytesIO(L.png(im))).convert("RGB").tobytes() == im.tobytes()
    pill = lambda **k: (L.Lukis.lock(dict(wl=dict(dict(cpu=[], screen=[], ago=None), **k))) or [""])[0]
    assert [pill(), pill(ago=5), pill(screen=["v"]), pill(cpu=["x"], ago=5)] == ["NO WAKE LOCK", "RECENT LOCK", "SCREEN LOCK", "WAKE LOCK"]
    assert L.Lukis.lock(dict(wl=None)) is None                              # without root nobody knows, so nothing is claimed
    assert (L.persen(0.04), L.persen(1.25), L.persen(42.4), L.ang(1234.5)) == ("0%", "1.2%", "42%", "1,234.5")
    assert (L.lama(8), L.lama(252), L.lama(11520), L.lama(97200), L.jamak(1, "process"), L.jamak(3, "process")) == ("8s", "4m 12s", "3h 12m", "1d 3h", "1 process", "3 processes")


for name, f in list(globals().items()):
    if name.startswith("test_"):
        f()
        print("ok ", name)
