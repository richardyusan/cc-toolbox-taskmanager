"""Wake locks: who keeps the phone awake right now, who did a moment ago, and for how long in total.

Four sources, because none of them is complete on its own:
  dumpsys power                   locks held at this instant, plus Android's Wake Lock Log (every acquire/release)
  dumpsys batterystats            total time per app since the last full charge, jobs and syncs charged to the real app
  dumpsys suspend_control_internal   native locks (HALs, daemons) with their PID
  /sys/power/wake_lock            kernel locks taken by root scripts; Android itself does not know about these
"""
import re, time

PARTIAL, SCREEN = "cpu", "screen"
LEVELS = {"PARTIAL_WAKE_LOCK": PARTIAL, "FULL_WAKE_LOCK": SCREEN, "SCREEN_BRIGHT_WAKE_LOCK": SCREEN, "SCREEN_DIM_WAKE_LOCK": SCREEN}
RECENT_S = 120


def duration_ms(s):
    """'-1h2m3s45ms' -> 3723045"""
    unit = {"d": 86400000, "h": 3600000, "m": 60000, "s": 1000, "ms": 1}
    return sum(int(n) * unit[u] for n, u in re.findall(r"(\d+)(ms|[dhms])", s))


def work_source_uids(s):
    """uids a WorkSource charges: every plain entry, and the first (= originating) uid of every WorkChain."""
    plain, _, chains = s.partition(" chains=")
    return [int(x) for x in re.findall(r"(?:^|, )(\d+)", plain)] + [int(x) for x in re.findall(r"WorkChain\{\((\d+)", chains or s)]


def held(text):
    """Locks in force in `dumpsys power`: [{uids, pid, tag, kind, ms}]. Locks Android disabled (Doze, cached apps) do not count."""
    m = re.search(r"^Wake Locks: size=\d+\n((?:[ \t]+\S.*\n)*)", text, re.M)
    out = []
    for line in m[1].splitlines() if m else ():
        x = re.match(r"\s+(\w+)\s+'(.*)'(.*?)\(uid=(\d+)(?: pid=(\d+))?(?: ws=(.*))?\)\s*$", line)
        if not x or x[1] not in LEVELS or " DISABLED" in x[3]:
            continue
        uids = work_source_uids(x[6][len("WorkSource{"):]) if x[6] and x[6].startswith("WorkSource{") else []
        acq = re.search(r"ACQ=(\S+)", x[3])
        out.append({"uids": sorted(set(uids)) or [int(x[4])], "pid": int(x[5] or 0), "tag": x[2], "kind": LEVELS[x[1]],
                    "ms": duration_ms(acq[1]) if acq else 0})
    return out


def recent(text, now=None, window=RECENT_S):
    """Wake Lock Log -> {owner uid: seconds since its last acquire or release}, only events younger than window."""
    now = now or time.time()
    i = text.rfind("\nWake Lock Log\n")
    out, year = {}, time.localtime(now).tm_year
    for line in reversed(text[i:].splitlines()) if i >= 0 else ():
        x = re.match(r"\s+(\d\d-\d\d \d\d:\d\d:\d\d)\.(\d{3}) - (\d+) .*?- (ACQ|REL) (.*)$", line)
        if not x:
            continue
        t = time.mktime(time.strptime(f"{year}-{x[1]}", "%Y-%m-%d %H:%M:%S")) + int(x[2]) / 1000
        if t > now + 86400:                               # log written before New Year
            t = time.mktime(time.strptime(f"{year - 1}-{x[1]}", "%Y-%m-%d %H:%M:%S")) + int(x[2]) / 1000
        if now - t > window:
            break
        if x[4] == "ACQ" and "(partial" not in x[5]:
            continue
        out.setdefault(int(x[3]), max(0.0, now - t))
    return out


def totals(text):
    """batterystats --checkin -> {uid: ms with at least one partial wake lock since the last full charge}"""
    return {int(u): int(ms) for u, ms in re.findall(r"^9,(\d+),l,awl,(\d+)", text, re.M)}


def native(text):
    """suspend_control_internal --wakelocks -> [(name, pid)] active native locks, without Android's own summary locks."""
    out = []
    for line in text.splitlines():
        c = [x.strip() for x in line.split("|")]
        if len(c) > 6 and c[3] == "Native" and c[4] == "Active" and not c[1].startswith("PowerManager"):
            out.append((c[1], int(c[2]) if c[2].isdigit() else 0))
    return out


def kernel(text):
    """/sys/power/wake_lock lists the locks active right now, separated by spaces."""
    return [x for x in text.split() if not x.startswith("PowerManager")]


def match_script(name, groups):
    """A kernel lock has no owner on record: find the running script whose name fits (night_backup -> night-backup)."""
    def plain(s):
        return re.sub(r"[^a-z0-9]", "", s.lower())
    n = plain(name)
    cand = [(0 if plain(g["nama"]) == n else 1 if plain(g["nama"]).startswith(n) else 2, len(g["nama"]), g["k"]) for g in groups
            if n and len(n) > 2 and n in plain(g["nama"])]
    return min(cand)[2] if cand else None
