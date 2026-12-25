"""Live power model.

1. CPU    : /proc/uid_time_in_state records how long every app used the CPU at every frequency. Each frequency is multiplied by
            its current (mA) from the power_profile.xml made by the phone's vendor. A second on a big core at 2.8 GHz costs far
            more than a second on a small core at 300 MHz, and a plain CPU percentage cannot tell the two apart.
2. Screen : base current + brightness. GPU: load x frequency.
3. Match  : the sum is compared with the battery current that is really measured. If the model is too high everything is scaled
            down; if it is too low the rest is shown as "Modem, standby, other".
"""
import glob, math
import tm_apk

GPU_PENUH_MA = 700.0                                      # estimate for a GPU at 100% and full clock


class Daya:
    def __init__(self):
        self.p = {}
        tempat = ("/vendor/overlay/framework*.apk", "/vendor/overlay/*/framework*.apk", "/product/overlay/framework*.apk",
                  "/product/overlay/*/framework*.apk", "/odm/overlay/framework*.apk", "/system/framework/framework-res.apk")
        for pola in tempat:
            for f in sorted(glob.glob(pola)):
                p = tm_apk.profil_daya(f)
                if p.get("battery.capacity", 0) > 1000 and any(k.startswith("cpu.core_power") for k in p):
                    self.p = p
                    break
            if self.p:
                break
        self.pabrik = bool(self.p)
        self.kapasitas = self.p.get("battery.capacity", 4000.0)
        self.layar_nyala = self.p.get("screen.on.display0", self.p.get("screen.on", 100.0))
        self.layar_penuh = self.p.get("screen.full.display0", self.p.get("screen.full", 250.0))
        self.siaga = self.p.get("cpu.awake", 8.0) + self.p.get("cpu.idle", 5.0)
        if self.layar_nyala < 5:
            self.layar_nyala, self.layar_penuh = 100.0, 250.0
        self.rata = self.ma(0, 1200000)
        self._bobot = (None, None)

    def ma(self, kluster, khz):
        """Current of one busy core at khz (interpolated, and extrapolated for overclocked kernels)."""
        f, m = self.p.get(f"cpu.core_speeds.cluster{kluster}"), self.p.get(f"cpu.core_power.cluster{kluster}")
        if not f or not m or len(f) != len(m):            # no vendor profile: a generic big.LITTLE curve
            return (30 + 50 * (khz / 1.8e6) ** 2) if kluster == 0 else (60 + 340 * (khz / 2.8e6) ** 2.4)
        if khz <= f[0]:
            return m[0]
        for i in range(1, len(f)):
            if khz <= f[i]:
                return m[i - 1] + (m[i] - m[i - 1]) * (khz - f[i - 1]) / (f[i] - f[i - 1])
        return m[-1] * (khz / f[-1]) ** 2

    def bobot(self, frek):
        """Column frequencies of uid_time_in_state -> mA per column. A new cluster starts where the frequency drops again."""
        if self._bobot[0] != frek:
            k, lama, b = 0, 0, []
            for f in frek:
                if f <= lama:
                    k += 1
                b.append(self.ma(k, f))
                lama = f
            self._bobot = (frek, b)
        return self._bobot[1]

    def neraca(self, bat, terang, gpu, cpu_ma, dt):
        """Where the battery current goes right now (mA). skala = correction of the model against the measured current."""
        layar = self.layar_nyala + self.layar_penuh * terang if terang else 0.0
        g = 0.0
        if gpu and gpu["maks"]:
            g = GPU_PENUH_MA * gpu["persen"] / 100 * (gpu["mhz"] / gpu["maks"]) ** 1.5
        model = layar + g + cpu_ma
        ukur = bat.get("ma") if bat.get("status") in ("Discharging", "Not charging") else None
        if ukur and ukur > 5:
            total, skala = ukur, min(1.0, 0.97 * ukur / model) if model else 1.0
        else:                                             # charging: the measured current flows in, so use the model only
            total, skala = model + self.siaga, 1.0
            ukur = None
        kap = bat.get("kap") or self.kapasitas
        return {"total": round(total, 1), "terukur": ukur is not None, "skala": skala if dt else 1.0, "layar": round(layar * skala, 1),
                "gpu": round(g * skala, 1), "cpu": round(cpu_ma * skala, 1), "lain": round(max(0.0, total - model * skala), 1),
                "jam": round(100 * total / kap, 2) if kap else None, "kap": kap, "pabrik": self.pabrik,
                "layar_ada": terang is not None}


def dampak(ma, kap, adj=0, wl=(), depan=False):
    """Score 0-100 and its level. Background use weighs more because it goes unnoticed and continues while the screen is off;
    a wake lock held right now adds points because it keeps the phone from sleeping."""
    jam = 100 * ma / kap if kap else 0
    berat = jam * (1.0 if depan else 1.6)
    nilai = 100 * (1 - math.exp(-berat / 2.2)) + (18 if wl else 0)
    nilai = min(100, round(nilai))
    tingkat = 0 if nilai < 8 else 1 if nilai < 28 else 2 if nilai < 60 else 3
    return nilai, tingkat, jam


TINGKAT = ("Light", "Normal", "Heavy", "Draining")
