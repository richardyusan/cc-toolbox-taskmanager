"""Drain analyzer: what happened to the battery since the last time Task Manager was open.

Nothing runs in the background for this. Android already records everything; `dumpsys batterystats -c` hands over one text with
  * the battery history: every change of charge level, screen, CPU sleep, charger and foreground app, with timestamps
  * counters per app since the last full charge: CPU time per frequency (total and screen off), wake locks, alarms, radio, GPS
A snapshot of those counters is kept when the window opens. The difference to the next snapshot is one report.

How an app is judged (judge):
  1. Energy in mAh from the CPU time at each frequency, time it kept the phone awake, mobile radio and GPS.
  2. Only what it used behind your back counts: screen-off energy, plus everything if it was never on screen.
     Battery spent while you were using an app is "your use", not a drain.
  3. That becomes percent of the battery per hour, on a curve that flattens out: 0.2 %/h scores 25, 0.5 %/h 51, 1 %/h 76.
  4. Points are added for keeping the phone awake, for waking it up often, and for using far more than the same app usually does.
"""
import math, re

FINE, WATCH, DRAIN = 0, 1, 2
VERDICT = ("Fine", "Watch", "Drainer")
FIELDS = ("mah", "off", "cpu_s", "cpu_off_s", "awake_s", "wakeups", "job_s", "radio_s", "gps_s", "mb")
SLEEP_GAP = 3                                             # a pause this short does not end an awake stretch


def counters(text, weights):
    """-> (start of the counters in epoch seconds, {uid: [FIELDS]}). weights(freqs) -> mA per frequency column."""
    start = re.search(r"^9,0,l,bt,\d+,\d+,\d+,\d+,\d+,(\d+)", text, re.M)
    freqs = re.search(r"^9,0,l,gcf,([\d,]+)", text, re.M)
    w = weights([int(x) for x in freqs[1].split(",")]) if freqs else []
    out = {}
    for uid, kind, rest in re.findall(r"^9,(\d+),l,(awl|wua|jb|sy|nt|sr|ctf|cpu),(.*)$", text, re.M):
        a = out.setdefault(int(uid), dict.fromkeys(FIELDS, 0.0))
        try:
            if kind == "ctf":
                c = rest.split(",")
                n = int(c[1])
                if c[0] == "A" and n == len(w):
                    total, off = ([int(x) for x in c[i:i + n]] for i in (2, 2 + n))
                    a["mah"], a["off"] = (sum(x * y for x, y in zip(t, w)) / 3.6e6 for t in (total, off))
                    a["cpu_s"], a["cpu_off_s"] = sum(total) / 1000, sum(off) / 1000
            elif kind == "cpu" and not a["cpu_s"] and not w:       # no per-frequency data: assume a mid frequency
                u, s = rest.split(",")[:2]
                a["cpu_s"] = (int(u) + int(s)) / 1000
                a["mah"] = a["cpu_s"] * 60 / 3600
            elif kind == "awl":
                a["awake_s"] = int(rest.split(",")[0]) / 1000
            elif kind == "wua":
                a["wakeups"] += int(rest.rsplit(",", 1)[1])
            elif kind in ("jb", "sy"):
                a["job_s"] += int(rest.rsplit(",", 4)[1]) / 1000
            elif kind == "nt":
                c = [int(x) for x in rest.split(",")[:9]]
                a["mb"], a["radio_s"] = sum(c[:4]) / 1048576, c[8] / 1e6
            elif kind == "sr" and rest.startswith("-10000,"):
                a["gps_s"] = int(rest.split(",")[1]) / 1000
        except (ValueError, IndexError):
            continue
    return int(start[1]) / 1000 if start else 0, {u: [round(a[k], 4) for k in FIELDS] for u, a in out.items() if any(a.values())}


def history(text, since=0.0):
    """Battery history from `since` (epoch seconds) on, reduced to sums, a curve and the longest awake stretches."""
    pool = {}
    for m in re.finditer(r'^9,hsp,(\d+),(\d+),"(.*)"$', text, re.M):
        pool[m[1]] = (int(m[2]), m[3])
    h = {"begin": None, "end": None, "on_s": 0.0, "off_s": 0.0, "plug_s": 0.0, "awake_s": 0.0, "on_mah": 0.0, "off_mah": 0.0,
         "charged_mah": 0.0, "lv0": None, "lv1": None, "curve": [], "top": {}, "last_top": {}, "stretches": []}
    t, since = 0.0, since * 1000
    screen = running = plug = False
    level = charge = top = lock = None
    wait_on = wait_off = 0.0                              # seconds since the last charge reading, screen on and off
    wait_plug = False
    st = None                                             # current awake stretch: [start, last awake moment, {lock: ms}]

    def close():
        nonlocal st
        if st and st[1] - st[0] >= 60000:
            who = max(st[2], key=st[2].get) if st[2] else None
            uid, tag = pool.get(who, (None, ""))
            h["stretches"].append([round(st[0] / 1000), round((st[1] - st[0]) / 1000), uid, tag])
        st = None

    def point():
        if t >= since and level is not None:
            p = [round(t / 1000), level, int(screen), int(plug)]
            if not h["curve"] or h["curve"][-1][1:] != p[1:]:
                h["curve"].append(p)

    for line in text.splitlines():
        if not line.startswith("9,h,"):
            continue
        items = line[4:].split(",")
        head = items[0].split(":")
        try:
            dt = int(head[0])
        except ValueError:
            continue
        t0, t = t, t + dt
        if len(head) > 1:
            if head[-2] == "TIME":
                t = float(head[-1])
            if t0 < 1e11 or "SHUTDOWN" in head or "START" in head or "RESET" in head:
                close()
                continue
        if t > since and t > t0 > 1e11:
            d = (t - max(t0, since)) / 1000
            if h["begin"] is None:
                h["begin"], h["lv0"] = max(t0, since) / 1000, level
                point()
            if plug:
                h["plug_s"] += d
                wait_plug = True
            elif screen:
                h["on_s"] += d
                wait_on += d
            else:
                h["off_s"] += d
                wait_off += d
                if running:
                    h["awake_s"] += d
            if screen and top in pool:
                u = pool[top][0]
                h["top"][u] = h["top"].get(u, 0) + d
            if st and running and lock:
                st[2][lock] = st[2].get(lock, 0) + t - max(t0, since)
            if running and st:
                st[1] = t
        if screen and top in pool:
            h["last_top"][pool[top][0]] = round(t / 1000)
        if len(items) == 1:
            continue
        look = False
        for x in items[1:]:
            if x == "+r" or x == "-r":
                running = x == "+r"
            elif x == "+S" or x == "-S":
                screen, look = x == "+S", True
            elif x == "+BP" or x == "-BP":
                plug, look = x == "+BP", True
            elif x[:3] == "Bl=":
                level, look = int(x[3:]), True
            elif x[:4] == "Bcc=":
                c = int(x[4:])
                if charge is not None and t >= since:
                    d, wait = charge - c, wait_on + wait_off
                    if wait_plug or plug:
                        h["charged_mah"] += max(0, -d) if -d < 200 + 6000 * (wait + 3600) / 3600 else 0
                    elif 0 < d <= 15 + 3000 * wait / 3600:            # larger jumps are the fuel gauge correcting itself
                        on = wait_on * 8 / (wait_on * 8 + wait_off) if wait else float(screen)
                        h["on_mah"] += d * on
                        h["off_mah"] += d * (1 - on)
                charge, wait_on, wait_off, wait_plug = c, 0.0, 0.0, plug
            elif x[:3] == "+w=":
                lock = x[3:]
            elif x[:3] == "-w=":
                lock = None if lock == x[3:] else lock
            elif x[:5] == "+Etp=":
                top = x[5:]
            elif x[:5] == "-Etp=":
                top = None if top == x[5:] else top
        if look:
            point()
        if screen or plug or t < since:
            close()
        elif running:
            if st and t - st[1] > SLEEP_GAP * 1000:
                close()
            st = st or [t, t, {}]
    close()
    h["end"], h["lv1"] = t / 1000 if t > 1e11 else None, level
    point()
    if h["end"] and h["curve"] and h["curve"][-1][0] < round(h["end"]):
        h["curve"].append([round(h["end"]), *h["curve"][-1][1:]])
    h["stretches"].sort(key=lambda x: -x[1])
    h["stretches"] = h["stretches"][:6]
    h["curve"] = thin(h["curve"])
    return h


def thin(curve, most=160):
    """Keep every change of screen or charger, and drop level points in between only when there are too many."""
    if len(curve) <= most:
        return curve
    step = (curve[-1][0] - curve[0][0]) / most
    out = [curve[0]]
    for p in curve[1:-1]:
        if p[0] - out[-1][0] >= step:
            out.append(p)
    return out + [curve[-1]]


def judge(rate, awake_share=0.0, wakeups_h=0.0, ratio=None, mah=99.0):
    """rate = background use in percent of the battery per hour -> (score 0-100, verdict)."""
    s = 100 * (1 - math.exp(-rate / 0.7))
    s += 25 * min(1.0, awake_share / 0.25) + 10 * min(1.0, wakeups_h / 30)
    if ratio and ratio >= 2 and rate >= 0.05:
        s += min(20, 5 * ratio)
    if mah < 2:                                           # too little energy to blame anyone, however short the period was
        s = min(s, 20)
    s = min(100, round(s))
    return s, DRAIN if s >= 50 else WATCH if s >= 25 else FINE


def analyse(now, prev, hist, since, cap, power, usual=None):
    """now, prev: {uid: [FIELDS]}, prev taken at `since`. hist: history(text, since). -> the report without app names.
    power: mA of "awake" (CPU on but idle), "radio", "gps", "idle" (standby), "screen" (average brightness)"""
    usual = usual or {}
    begin, end = hist["begin"] or since, hist["end"] or since
    cover = min(1.0, (end - begin) / (end - since)) if end > since else 1.0     # Android may have dropped the oldest history
    on_s, off_s, awake = hist["on_s"], hist["off_s"], hist["awake_s"]
    hours = max(1 / 60, (end - begin) / 3600)
    raw = {}
    for uid, v in now.items():
        p = prev.get(uid) or prev.get(str(uid)) or [0.0] * len(FIELDS)
        a = {k: max(0.0, x - y) * cover for k, x, y in zip(FIELDS, v, p)}
        if any(a.values()):
            a["awake_s"] = min(a["awake_s"], awake)
            raw[int(uid)] = a
    held = sum(a["awake_s"] for a in raw.values())
    fair = min(1.0, awake / held) if held else 0.0        # several apps can hold the phone awake at the same moment
    off_share = off_s / (on_s + off_s) if on_s + off_s else 0.0
    used = hist["on_mah"] + hist["off_mah"]
    screen = power["screen"] * on_s / 3600
    # "radio active" also covers the long idle tail of LTE, so radio only gets what CPU, screen, GPS and standby leave over
    radio = sum(a["radio_s"] for a in raw.values()) * power["radio"] / 3600
    known = screen + power["idle"] * (on_s + off_s) / 3600 + sum(a["mah"] + a["awake_s"] * fair * power["awake"] / 3600 +
                                                                a["gps_s"] * power["gps"] / 3600 for a in raw.values())
    radio = min(1.0, max(0.0, used - known) / radio) if used > 1 and radio else 0.2
    apps = []
    for uid, a in raw.items():
        top_s = hist["top"].get(uid, 0.0)
        part = {"cpu": a["mah"], "awake": a["awake_s"] * fair * power["awake"] / 3600, "radio": a["radio_s"] * radio * power["radio"] / 3600,
                "gps": a["gps_s"] * power["gps"] / 3600}
        total = sum(part.values())
        hidden = total if not top_s else min(total, a["off"] + part["awake"] + (part["radio"] + part["gps"]) * off_share)
        apps.append({"uid": uid, "mah": total, "bg": hidden, "part": part, "top_s": round(top_s), "last": hist["last_top"].get(uid),
                     **{k: round(a[k], 2) for k in FIELDS[2:]}})
    model = sum(a["mah"] for a in apps) + screen
    scale = min(1.0, used / model) if used > 1 and model else 1.0
    for a in apps:
        a["mah"], a["bg"] = a["mah"] * scale, a["bg"] * scale
        a["part"] = {k: round(v * scale, 2) for k, v in a["part"].items() if v * scale >= 0.005}
        h = hours if not a["top_s"] else max(0.25, off_s / 3600)
        a["rate"] = 100 * a["bg"] / cap / h
        u = usual.get(a["uid"]) or usual.get(str(a["uid"]))
        a["ratio"] = round(a["rate"] / u, 1) if u and u > 0.005 else None
        a["share"] = a["awake_s"] / off_s if off_s > 60 else 0.0
        a["score"], a["level"] = judge(a["rate"], a["share"], a["wakeups"] / hours, a["ratio"], a["bg"])
        for k, n in (("mah", 2), ("bg", 2), ("rate", 3), ("share", 3)):
            a[k] = round(a[k], n)
    apps = sorted((a for a in apps if a["mah"] >= 0.05), key=lambda a: (-a["level"], -a["bg"], -a["mah"]))
    cpu = sum(a["mah"] for a in apps)
    screen *= scale
    return {"t0": round(begin), "t1": round(end), "cap": round(cap), "used": round(used, 1), "on_mah": round(hist["on_mah"], 1),
            "off_mah": round(hist["off_mah"], 1), "on_s": round(on_s), "off_s": round(off_s), "plug_s": round(hist["plug_s"]),
            "charged": round(hist["charged_mah"]), "awake_s": round(awake), "lv0": hist["lv0"], "lv1": hist["lv1"], "curve": hist["curve"],
            "stretches": hist["stretches"], "screen": round(screen, 1), "apps_mah": round(cpu, 1),
            "rest": round(max(0.0, used - cpu - screen), 1), "apps": apps[:60]}


def baseline(reports):
    """Usual background rate per app: the median over earlier reports, once there are at least three."""
    seen = {}
    for r in reports:
        if r["t1"] - r["t0"] >= 1800:
            for a in r["apps"]:
                seen.setdefault(a["uid"], []).append(a["rate"])
    return {u: sorted(v)[len(v) // 2] for u, v in seen.items() if len(v) >= 3}


def causes(a, dur):
    """Why: short phrases, biggest first. dur formats seconds."""
    p, out = a["part"], []
    never = not a["top_s"]
    s = a["cpu_s"] if never else a["cpu_off_s"]
    if s >= 1:
        out.append((p.get("cpu", 0), f"CPU {dur(s)}" + ("" if never else " with screen off")))
    if a["awake_s"] >= 20:
        out.append((p.get("awake", 0) + a["share"] * 20, f"kept awake {dur(a['awake_s'])}"))
    if a["radio_s"] >= 20:
        out.append((p.get("radio", 0), f"mobile data {dur(a['radio_s'])}"))
    if a["gps_s"] >= 10:
        out.append((p.get("gps", 0), f"GPS {dur(a['gps_s'])}"))
    if a["wakeups"] >= 5:
        out.append((a["wakeups"] / 50, f"woke phone {a['wakeups']:.0f}×"))
    out = (["mostly " + ", ".join(a["who"])] if a.get("who") else []) + [t for _, t in sorted(out, reverse=True)]
    if a.get("ratio") and a["ratio"] >= 2:
        out.insert(1, f"{a['ratio']:.1f}× its usual")
    if a["top_s"] >= 1:
        out.append(f"on screen {dur(a['top_s'])}")
    return out or ["almost nothing"]


def advice(a, kind):
    """One sentence on what to do about it. kind: app, sistem, chroot, ..."""
    if a["level"] == FINE:
        return "No action needed."
    if kind != "app":
        return "Part of the system. Normal in short bursts; if it stays like this, restart the phone."
    p = a["part"]
    main = max(p, key=p.get) if p else "cpu"
    if a["share"] >= 0.1:
        return "It keeps the phone from sleeping. In App info, set its battery use to Restricted."
    if main == "gps":
        return "It uses GPS in the background. Set its location permission to Only while using the app."
    if main == "radio":
        return "It keeps the mobile radio on. Turn off background data for it in App info."
    if not a["top_s"]:
        return "You did not open it in this period, yet it kept working. Restrict its battery use, or uninstall it if you do not need it."
    return "It keeps working after you leave it. Set its battery use to Restricted in App info."
