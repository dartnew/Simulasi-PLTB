"""Animasi PLTB: model pemutaran data per jam (Playback), adegan turbin (TurbineScene), dan diagram aliran daya.

Dioptimalkan untuk stabilitas tinggi dan beban CPU ringan di laptop (Ubuntu/Linux & Windows).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import gui_theme as T
from . import hybrid as HY
from .m1_wind_energy import power_curve

try:
    import tkinter as tk
except Exception:  # pragma: no cover
    tk = None

BLADE_PROFILE = (
    (0.06, 0.045), (0.22, 0.105), (0.55, 0.055), (1.0, 0.014),
    (1.0, -0.010), (0.55, -0.032), (0.22, -0.048), (0.06, -0.028),
)


def blade_points(cx: float, cy: float, length: float, angle: float, chord_scale: float = 1.0) -> list[float]:
    cs, sn = math.cos(angle), math.sin(angle)
    pts = []
    for u, v in BLADE_PROFILE:
        uu = u * length
        vv = v * length * chord_scale
        pts.append(cx + uu * cs - vv * sn)
        pts.append(cy + uu * sn + vv * cs)
    return pts


STATUS_TEXT = {
    "stop": ("BERHENTI  |  di bawah cut-in (< 3 m/s)", T.MUTED),
    "run": ("BEROPERASI  |  daya parsial (kurva kubik)", T.GREEN),
    "rated": ("DAYA NOMINAL  |  di atas rated speed", T.AMBER),
    "cutout": ("CUT-OUT  |  angin terlalu kencang, turbin berhenti", T.RED),
}


# =========================================================================== model pemutaran (tanpa tkinter)
class Playback:
    """Memutar deret waktu per jam (angin, daya PLTB, beban, SMR) sebagai animasi dengan posisi pecahan jam."""

    RPM_MIN, RPM_MAX = 12.0, 24.0

    def __init__(self, index: pd.DatetimeIndex, v: np.ndarray, load: np.ndarray, turbine: dict, utc_offset: float = 8.0,
                 tsr: float = 7.0, smr_min: float = 200.0, smr_max: float = 300.0):
        self.index = index
        self.v = np.asarray(v, float)
        self.L = np.asarray(load, float)
        self.tb = turbine
        self.rated = turbine["rated_kw"] * turbine.get("units", 1)
        self.R = turbine["rotor_diameter_m"] / 2.0
        self.tsr = tsr
        self.offset = utc_offset
        self.smr_min, self.smr_max = smr_min, smr_max
        self.p = power_curve(self.v, self.rated, turbine["cut_in_ms"], turbine["rated_speed_ms"], turbine["cut_out_ms"])
        b = HY.balance(self.p, self.L, smr_min, smr_max)
        self.smr_h, self.sur_h, self.def_h = b["smr"], b["surplus"], b["deficit"]
        self.used_h = b["pltb_direct"]
        z = np.zeros(1)
        self.cum = {k: np.concatenate([z, np.cumsum(a)]) for k, a in (
            ("e_pltb", self.p), ("e_load", self.L), ("e_used", self.used_h),
            ("e_smr", self.smr_h), ("e_sur", self.sur_h), ("e_def", self.def_h),
        )}
        self.hourly = {
            "e_pltb": self.p, "e_load": self.L, "e_used": self.used_h,
            "e_smr": self.smr_h, "e_sur": self.sur_h, "e_def": self.def_h,
        }
        self.n = len(self.v)
        # Mulai di jam pertama yang anginnya cukup (v >= cut_in) agar saat dibuka turbin langsung aktif
        ci = float(turbine["cut_in_ms"])
        active_idx = np.where(self.v >= ci)[0]
        self.pos = float(active_idx[0]) if len(active_idx) > 0 else 0.0
        self.speed = 24.0
        self.playing = True  # Otomatis berjalan saat aplikasi dibuka
        self.loop = True
        self.angle = 0.0
        self.start_pos = self.pos
        self._month_cache: dict = {}

    def seek_fraction(self, frac: float):
        self.pos = float(min(max(frac, 0.0), 1.0)) * (self.n - 2)
        self.start_pos = self.pos

    def seek_date(self, ts: pd.Timestamp):
        i = int(self.index.searchsorted(ts))
        self.pos = float(min(max(i, 0), self.n - 2))
        self.start_pos = self.pos

    def advance(self, dt_real: float):
        dt_clamped = max(0.005, min(float(dt_real), 0.1))
        if self.playing:
            self.pos += self.speed * dt_clamped
            if self.pos >= self.n - 2:
                if self.loop:
                    self.pos = 0.0
                    self.start_pos = 0.0
                else:
                    self.pos = float(self.n - 2)
                    self.playing = False
        st = self.state()
        # Hitung kecepatan sudut putaran rotor (derajat/detik)
        deg_s = st["visual_deg_per_s"]
        if not self.playing and st["mode"] in ("run", "rated"):
            # Tetap berputar pelan (idle preview) saat dijeda agar tampilan tetap hidup
            deg_s = max(25.0, deg_s * 0.25)
        self.angle = (self.angle + math.radians(deg_s) * dt_clamped) % (2.0 * math.pi)
        return st

    def _interp(self, arr, i, f):
        return arr[i] * (1.0 - f) + arr[i + 1] * f

    def state(self) -> dict:
        i = min(max(int(self.pos), 0), self.n - 2)
        f = self.pos - i
        v = self._interp(self.v, i, f)
        load = float(self._interp(self.L, i, f))
        ci, rv, co = self.tb["cut_in_ms"], self.tb["rated_speed_ms"], self.tb["cut_out_ms"]
        p = float(power_curve(np.array([v]), self.rated, ci, rv, co)[0])
        if v < ci:
            mode, rpm = "stop", 0.0
        elif v < rv:
            mode, rpm = "run", min(max(self.tsr * v / self.R * 60.0 / (2.0 * math.pi), self.RPM_MIN), self.RPM_MAX)
        elif v < co:
            mode, rpm = "rated", self.RPM_MAX
        else:
            mode, rpm = "cutout", 0.0

        ts = self.index[i] + (self.index[i + 1] - self.index[i]) * f
        local = ts + pd.Timedelta(hours=self.offset)
        need = load - p
        smr = min(max(need, self.smr_min), self.smr_max)
        supply = p + smr
        dP = supply - load
        s0 = int(self.start_pos)
        e = {k: float(self.cum[k][i] + self.hourly[k][i] * f - self.cum[k][s0]) for k in self.cum}
        ramp = float(self.p[i] - self.p[i - 1]) if i > 0 else 0.0
        ramp_load = float(self.L[i] - self.L[i - 1]) if i > 0 else 0.0

        # Kecepatan visual rotor yang nyaman dilihat mata (90 - 220 derajat/detik saat beroperasi)
        visual_deg_s = (rpm * 9.5) if rpm > 0 else 0.0

        return {
            "ts_utc": ts, "ts_local": local, "v": float(v), "p": p, "load": load, "mode": mode, "rpm": rpm,
            "visual_deg_per_s": visual_deg_s, "smr": smr, "supply": supply, "dP": dP,
            "ramp": ramp, "ramp_load": ramp_load,
            "direct": min(p, load), "surplus": max(dP, 0.0), "deficit": max(-dP, 0.0),
            "hour_local": local.hour + local.minute / 60.0, "pos": self.pos,
            "frac_pos": self.pos / max(self.n - 2, 1), **e,
        }

    def operating_point(self):
        st = self.state()
        return st["p"], st["load"]

    def window(self, hours: float, npts: int = 240) -> dict:
        end = self.pos
        start = max(0.0, end - hours)
        xs = np.linspace(start, end, npts)
        i = np.minimum(xs.astype(int), self.n - 2)
        f = xs - i
        v = self.v[i] * (1 - f) + self.v[i + 1] * f
        p = power_curve(v, self.rated, self.tb["cut_in_ms"], self.tb["rated_speed_ms"], self.tb["cut_out_ms"])
        L = self.L[i] * (1 - f) + self.L[i + 1] * f
        smr = np.clip(L - p, self.smr_min, self.smr_max)
        dP = p + smr - L
        ih = np.maximum(i, 1)
        return {
            "x": (xs - end).tolist(), "v": v.tolist(), "p": p.tolist(), "load": L.tolist(), "smr": smr.tolist(),
            "supply": (p + smr).tolist(), "surplus": np.clip(dP, 0, None).tolist(),
            "deficit": (-np.clip(-dP, 0, None)).tolist(),
            "ramp_p": (self.p[ih] - self.p[ih - 1]).tolist(), "ramp_l": (self.L[ih] - self.L[ih - 1]).tolist(),
        }

    def monthly_energy(self, year: int, key: str = "e_pltb") -> tuple[list[float], int]:
        if year not in self._month_cache:
            b = []
            for m in range(1, 13):
                st = int(self.index.searchsorted(pd.Timestamp(year, m, 1)))
                en = int(self.index.searchsorted(pd.Timestamp(year + (m == 12), (m % 12) + 1, 1)))
                b.append((st, en))
            self._month_cache[year] = b
        cum, hr = self.cum[key], self.hourly[key]

        def E(x):
            x = min(max(x, 0.0), self.n - 1.0)
            i = int(x)
            return float(cum[i] + (hr[i] * (x - i) if i < self.n else 0.0))

        vals, cur = [], -1
        for m, (st, en) in enumerate(self._month_cache[year]):
            if self.pos <= st:
                vals.append(0.0)
            else:
                vals.append((E(min(self.pos, en)) - E(st)) / 1e3)
                if self.pos < en:
                    cur = m
        return vals, cur


# =========================================================================== adegan turbin (RINGAN & STABIL)
class TurbineScene(tk.Canvas if tk else object):
    """Adegan turbin ringan: langit, awan paralaks, aliran angin bergelombang, ombak laut,
    bukit berangin, dan rotor berputar mulus tanpa membebani CPU laptop."""

    def __init__(self, parent, hub_height=69.0, rotor_d=60.9):
        super().__init__(parent, bg=T.BG, highlightthickness=0, height=220)
        self.hub_height, self.rotor_d = hub_height, rotor_d
        self.anim_time = 0.0
        self._internal_angle = 0.0  # Cadangan sudut internal agar rotor tidak pernah macet

        # 4 awan ringan
        self.clouds = [
            {"x": 0.15, "y": 0.16, "scale": 1.00, "speed": 0.85},
            {"x": 0.48, "y": 0.24, "scale": 0.78, "speed": 0.60},
            {"x": 0.80, "y": 0.14, "scale": 1.10, "speed": 1.00},
            {"x": 0.30, "y": 0.31, "scale": 0.65, "speed": 0.48},
        ]
        # 14 garis aliran angin (jumlah optimal agar mulus 60 FPS di laptop)
        self.streaks = [
            {
                "x": (i * 0.37) % 1.0,
                "y": 0.11 + 0.64 * ((i * 0.6180339) % 1.0),
                "amp": 2.2 + (i % 3) * 1.1,
                "phase": i * 1.2,
                "speed_mult": 0.85 + (i % 4) * 0.12,
            }
            for i in range(14)
        ]
        # 16 partikel udara melesat
        self.particles = [
            {
                "x": (i * 0.29) % 1.0,
                "y": 0.10 + 0.66 * ((i * 0.4142135) % 1.0),
                "speed_mult": 0.95 + (i % 4) * 0.16,
            }
            for i in range(16)
        ]
        self.stars = [
            ((i * 7919) % 997 / 997.0, (i * 104729) % 991 / 991.0 * 0.52, i * 0.8)
            for i in range(25)
        ]
        self.last_state = None
        self.title_text = ""

    def set_geometry(self, hub_height, rotor_d):
        self.hub_height, self.rotor_d = hub_height, rotor_d

    def render(self, st: dict, angle: float, dt: float):
        # Lindungi dari panggilan berulang sebelum widget siap
        if not self.winfo_exists():
            return

        dt_safe = max(0.005, min(float(dt), 0.08))
        self.anim_time += dt_safe

        w = max(self.winfo_width(), 320)
        h = max(self.winfo_height(), 140)
        ground_y = h * 0.84
        hour = float(st.get("hour_local", 12.0))
        day = max(0.0, min(1.0, 0.5 + 0.8 * math.sin(2.0 * math.pi * (hour - 6.0) / 24.0)))
        v = float(st.get("v", 0.0))
        rpm_now = float(st.get("rpm", 0.0))

        # Pastikan sudut putar selalu maju jika angin bertiup (mengatasi jika caller mengirim angle statis)
        if rpm_now > 0.1:
            self._internal_angle = (self._internal_angle + math.radians(rpm_now * 9.5) * dt_safe) % (2.0 * math.pi)
        render_angle = angle if abs(angle) > 1e-6 else self._internal_angle

        self.delete("all")

        # --- 1. Langit (12 pita gradasi - jauh lebih ringan namun tetap mulus)
        top = T.mix("#050a1a", "#2f6fb3", day)
        hor = T.mix("#14233f", "#cfe9f7", day)
        bands = 12
        for k in range(bands):
            y0 = ground_y * k / bands
            y1 = ground_y * (k + 1) / bands + 1
            self.create_rectangle(0, y0, w, y1, fill=T.mix(top, hor, (k / (bands - 1)) ** 1.35), outline="")

        # --- 2. Bintang berkelip saat malam
        if day < 0.50:
            for sx, sy, sph in self.stars:
                twinkle = 0.5 + 0.5 * math.sin(self.anim_time * 3.0 + sph)
                star_col = T.mix("#ffffff", top, min(1.0, day * 1.7 + (1.0 - twinkle) * 0.45))
                self.create_oval(sx * w - 1.2, sy * h - 1.2, sx * w + 1.2, sy * h + 1.2, fill=star_col, outline="")

        # --- 3. Matahari / Bulan
        pulse = 2.0 * math.sin(self.anim_time * 2.0)
        if 6.0 <= hour <= 18.0:
            fr = (hour - 6.0) / 12.0
            sx = w * (0.08 + 0.84 * fr)
            sy = ground_y - math.sin(math.pi * fr) * h * 0.58
            self.create_oval(sx - 26 - pulse, sy - 26 - pulse, sx + 26 + pulse, sy + 26 + pulse,
                             fill=T.mix("#fff3b0", hor, 0.42), outline="")
            self.create_oval(sx - 15, sy - 15, sx + 15, sy + 15, fill="#ffe27a", outline="")
        else:
            fr = ((hour - 18.0) % 24.0) / 12.0
            sx = w * (0.08 + 0.84 * fr)
            sy = ground_y - math.sin(math.pi * fr) * h * 0.50
            self.create_oval(sx - 13, sy - 13, sx + 13, sy + 13, fill="#dbe7f5", outline="")
            self.create_oval(sx - 6, sy - 15, sx + 15, sy + 6, fill=top, outline="")

        # --- 4. Awan bergerak paralaks mengikuti kecepatan angin
        cloud_vel = (0.016 + 0.015 * v) * dt_safe / 6.0
        col_cloud = T.mix("#ffffff", top, 0.42 + 0.42 * (1.0 - day))
        for cl in self.clouds:
            cl["x"] = (cl["x"] + cloud_vel * cl["speed"]) % 1.36
            cx = (cl["x"] - 0.18) * w
            cy = h * cl["y"]
            sc = cl["scale"]
            for dx, dy, rx in ((-32 * sc, 3 * sc, 32 * sc), (0, -5 * sc, 40 * sc), (34 * sc, 4 * sc, 30 * sc)):
                self.create_oval(cx + dx - rx, cy + dy - 13 * sc, cx + dx + rx, cy + dy + 13 * sc,
                                 fill=col_cloud, outline="")

        # --- 5. Aliran angin bergelombang (tanpa smooth=True agar sangat ringan di CPU)
        n_streak = int(min(len(self.streaks), 3 + v * 1.1)) if v > 0.2 else 0
        speed_px = 70.0 + v * 54.0
        streak_col = T.mix("#ffffff", top, 0.54 - 0.12 * day)
        for k in range(n_streak):
            sk = self.streaks[k]
            sk["x"] = (sk["x"] + (speed_px * sk["speed_mult"] * dt_safe) / (w + 220)) % 1.0
            x_start = sk["x"] * (w + 220) - 110
            y_base = h * sk["y"]
            ln = 34.0 + v * 5.0
            # 5 titik segmen lurus ringan membentuk gelombang angin halus
            pts_line = []
            for s_i in range(5):
                px = x_start + (ln * s_i * 0.25)
                py = y_base + sk["amp"] * math.sin(px * 0.04 - self.anim_time * 5.0 + sk["phase"])
                pts_line.extend((px, py))
            self.create_line(*pts_line, fill=streak_col, width=1.4 + min(v, 14.0) / 11.0)

        n_part = int(min(len(self.particles), v * 1.3)) if v > 0.5 else 0
        part_col = T.mix("#e0f2fe", top, 0.45 - 0.1 * day)
        for k in range(n_part):
            pt = self.particles[k]
            pt["x"] = (pt["x"] + (speed_px * 1.25 * pt["speed_mult"] * dt_safe) / (w + 100)) % 1.0
            px = pt["x"] * (w + 100) - 50
            py = h * pt["y"] + 2.0 * math.sin(self.anim_time * 4.0 + k)
            self.create_line(px, py, px + 6.0, py, fill=part_col, width=1.6)

        # --- 6. Laut dengan ombak bergerak
        sea_col = T.mix("#0c3b5a", "#06121f", 1.0 - day)
        self.create_rectangle(0, ground_y - 6, w, h, fill=sea_col, outline="")
        wave_col = T.mix("#38bdf8", sea_col, 0.65)
        wave_t = self.anim_time * (1.2 + v * 0.25)
        for row in range(2):
            wy_base = ground_y + 5 + row * ((h - ground_y) * 0.42)
            if wy_base < h - 2:
                for col_i in range(6):
                    wx = ((col_i / 5.5 + row * 0.2 + wave_t * 0.025) % 1.15 - 0.08) * w
                    wy = wy_base + 1.5 * math.sin(wave_t + col_i + row)
                    self.create_line(wx, wy, wx + 28 + row * 8, wy, fill=wave_col, width=1.3)

        # --- 7. Daratan & bukit dengan goyangan angin
        sway = min(v * 0.28, 4.5) * math.sin(self.anim_time * (2.5 + v * 0.35))
        pts = [0, h]
        for i in range(0, 25):  # 25 titik poligon cukup mulus dan 2x lebih ringan
            x = w * i / 24.0
            hill = 12.0 * math.sin(i / 24.0 * math.pi * 2.2 + 0.8) + 6.0 * math.sin(i * 1.4)
            wind_ripple = sway * math.sin(i * 0.85 - self.anim_time * 3.0) * 0.45
            pts.extend((x, ground_y - 10.0 - hill + wind_ripple))
        pts.extend((w, h))
        land_col = T.mix("#1f6b45", "#0b2a1c", 1.0 - day)
        self.create_polygon(*pts, fill=land_col, outline="")

        # --- 8. Turbin Angin (Menara, Nacelle, Rotor & Bilah Berputar)
        Rpx = max(22.0, min(h * 0.22, w * 0.11, 76.0))
        top_clearance = 66.0
        tower_space = max(22.0, ground_y - top_clearance - Rpx)
        tower_px = tower_space * min(max(self.hub_height / 70.0, 0.0), 1.0)
        bx = w * 0.42
        hub_y = ground_y - tower_px
        base_w, top_w = max(Rpx * 0.17, 9.0), max(Rpx * 0.075, 4.0)

        # Menara 3D ringan
        tower_light = T.mix("#e8edf5", "#243248", 1.0 - day * 0.8)
        tower_dark = T.mix("#b8c4d4", "#172030", 1.0 - day * 0.8)
        self.create_polygon(bx - base_w, ground_y, bx + base_w, ground_y, bx + top_w, hub_y, bx - top_w, hub_y,
                            fill=tower_light, outline="")
        self.create_polygon(bx, ground_y, bx + base_w, ground_y, bx + top_w, hub_y, bx, hub_y,
                            fill=tower_dark, outline="")

        # Nacelle
        nac_col = T.mix("#cfd8e6", "#2a3a55", 1.0 - day * 0.85)
        self.create_rectangle(bx - Rpx * 0.12, hub_y - Rpx * 0.055, bx + Rpx * 0.22, hub_y + Rpx * 0.055,
                              fill=nac_col, outline="")

        # Lingkaran sapuan tipis saat rotor berputar
        if rpm_now > 1.0:
            sweep_col = T.mix("#ffffff", top, 0.86)
            self.create_oval(bx - Rpx * 0.96, hub_y - Rpx * 0.96, bx + Rpx * 0.96, hub_y + Rpx * 0.96,
                             outline=sweep_col, width=1.0, dash=(4, 6))

        # 3 Bilah Rotor berputar
        blade_col = T.mix("#f4f7fb", "#3b4f72", 1.0 - day * 0.85)
        blade_edge = T.mix(blade_col, "#000000", 0.35)
        for b in range(3):
            b_angle = render_angle + b * 2.0 * math.pi / 3.0 - math.pi / 2.0
            self.create_polygon(*blade_points(bx, hub_y, Rpx, b_angle),
                                fill=blade_col, outline=blade_edge)

        # Hub tengah
        mode_col = {"stop": T.MUTED, "run": T.GREEN, "rated": T.AMBER, "cutout": T.RED}.get(st.get("mode", "stop"), T.MUTED)
        self.create_oval(bx - Rpx * 0.075, hub_y - Rpx * 0.075, bx + Rpx * 0.075, hub_y + Rpx * 0.075,
                         fill=mode_col, outline="#ffffff", width=1.5)

        # Rumput bergoyang di kaki menara
        grass_col = T.mix("#34d399", land_col, 0.45)
        for g_i in range(-3, 4):
            gx = bx + g_i * 11
            gy = ground_y - 2
            tip_x = gx + sway * 1.4 + (g_i * 1.5)
            self.create_line(gx, gy, tip_x, gy - 8 - (abs(g_i) % 3) * 2, fill=grass_col, width=1.6)

        # --- 9. Dimensi & label
        dx = max(Rpx * 1.35, bx - Rpx * 1.28)
        self.create_line(dx, ground_y, dx, hub_y, fill=T.AMBER, arrow="both")
        self.create_text(dx - 6, (ground_y + hub_y) / 2, text=f"hub {T.fmt(self.hub_height, 0)} m",
                         anchor="e", fill=T.AMBER, font=T.F(9, "bold"))
        self.create_line(bx - Rpx, hub_y - Rpx - 12, bx + Rpx, hub_y - Rpx - 12,
                         fill=T.MUTED, arrow="both", dash=(3, 3))
        self.create_text(bx + Rpx + 12, hub_y + Rpx * 0.48, text=f"rotor \u00d8 {T.fmt(self.rotor_d, 1)} m",
                         anchor="w", fill=T.TEXT, font=T.F(8))

        # --- 10. Kartu status di pojok
        txt, col = STATUS_TEXT.get(st.get("mode", "stop"), STATUS_TEXT["stop"])
        self.create_rectangle(12, 12, 12 + 9 * len(txt) * 0.78 + 28, 40, fill=T.mix(col, T.BG, 0.8), outline=col)
        self.create_text(24, 26, text=txt, anchor="w", fill=col, font=T.F(10, "bold"))
        self.create_text(w - 14, 22, text=st["ts_local"].strftime("%d %b %Y  %H:%M") + " WITA",
                         anchor="e", fill=T.TEXT, font=T.F(13, "bold"))
        self.create_text(w - 14, 42, text=st["ts_utc"].strftime("%Y-%m-%d %H:%M") + " UTC",
                         anchor="e", fill=T.MUTED, font=T.F(9))
        self.create_text(w - 14, h - 12, text="RPM perkiraan ilustrasi; putaran layar diperlambat",
                         anchor="e", fill=T.SUBTLE, font=T.F(8))
        self.create_text(14, h - 12, text=f"RPM \u2248 {T.fmt(rpm_now, 1)}",
                         anchor="w", fill=T.TEAL, font=T.F(10, "bold"))


# =========================================================================== diagram alur komponen (angin sampai beban)
class PlantDiagram(tk.Canvas if tk else object):
    """Alur daya: Angin -> Rotor -> Generator -> Konverter -> Trafo -> Titik sambung -> Beban, SMR masuk di titik sambung."""

    BLOCKS = ["ANGIN", "ROTOR", "GENERATOR", "KONVERTER", "TRAFO", "TITIK SAMBUNG", "BEBAN"]

    def __init__(self, parent, smr_min=200.0, smr_max=300.0):
        super().__init__(parent, bg=T.CARD, highlightthickness=0, height=150)
        self.smr_min, self.smr_max = smr_min, smr_max
        self.phase = 0.0
        self.smr_phase = 0.0

    def _block(self, x, y, w, h, title, value, sub, color, active=True):
        col = color if active else T.SUBTLE
        self.create_rectangle(x, y, x + w, y + h, fill=T.mix(col, T.CARD, 0.84 if active else 0.9), outline=col, width=2 if active else 1)
        self.create_text(x + w / 2, y + 12, text=title, fill=col, font=T.F(8, "bold"))
        self.create_text(x + w / 2, y + h * 0.50, text=value, fill=T.TEXT if active else T.MUTED, font=T.F(12, "bold"))
        self.create_text(x + w / 2, y + h - 12, text=sub, fill=T.MUTED, font=T.F(7))

    def _arrow(self, x1, y1, x2, y2, power, ref, color, flow=True, phase_val=0.0):
        if power < 0.5:
            self.create_line(x1, y1, x2, y2, fill=T.BORDER, width=2, dash=(4, 3), arrow="last")
            return
        wd = 2 + 9 * min(power / ref, 1.0) ** 0.6
        self.create_line(x1, y1, x2, y2, fill=T.mix(color, T.CARD, 0.45), width=wd, arrow="last",
                         arrowshape=(10 + wd * 0.4, 12 + wd * 0.4, 4 + wd * 0.3))
        if flow:
            for k in range(3):
                ph = (phase_val + k / 3.0) % 1.0
                px = x1 + (x2 - x1) * ph
                py = y1 + (y2 - y1) * ph
                self.create_oval(px - 3.2, py - 3.2, px + 3.2, py + 3.2, fill="#ffffff", outline=color, width=1.2)

    def render(self, st: dict, dt: float = 0.033):
        if not self.winfo_exists():
            return
        self.delete("all")
        dt_safe = max(0.005, min(float(dt), 0.08))
        w, h = max(self.winfo_width(), 520), max(self.winfo_height(), 145)
        self.phase = (self.phase + dt_safe * (0.45 + min(st["p"], 900) / 900.0 * 1.4)) % 1.0
        self.smr_phase = (self.smr_phase + dt_safe * (0.45 + min(st["smr"], self.smr_max) / max(self.smr_max, 1.0) * 1.1)) % 1.0

        n, gap, pad = len(self.BLOCKS), 10, 10
        bw = (w - 2 * pad - (n - 1) * gap) / n
        bh = min(62, max(42, (h - 58) / 2))
        y = 24
        mode_col = {"stop": T.MUTED, "run": T.GREEN, "rated": T.AMBER, "cutout": T.RED}[st["mode"]]
        running = st["mode"] in ("run", "rated")
        pitch = {"stop": "pitch: bilah diam", "run": "pitch: optimal", "rated": "pitch: batasi daya", "cutout": "pitch: bendera"}[st["mode"]]
        P = st["p"]
        vals = [
            (f"{T.fmt(st['v'], 1)} m/s", "WSC 69 m", T.BLUE, True),
            (f"{T.fmt(st['rpm'], 1)} rpm", pitch, mode_col, running),
            (f"{T.fmt(P, 0)} kW", "sinkron multi-kutub", T.GREEN, running),
            (f"{T.fmt(P, 0)} kW", "AC-DC-AC, 50 Hz", T.TEAL, running),
            (f"{T.fmt(P, 0)} kW", "690 V ke jaringan", T.PURPLE, running),
            (f"{T.fmt(st['supply'], 0)} kW", "PLTB + SMR", T.AMBER, True),
            (f"{T.fmt(st['load'], 0)} kW", "sintetis (asumsi)", T.ORANGE, True),
        ]
        pos = []
        for i, (title, (val, sub, col, act)) in enumerate(zip(self.BLOCKS, vals)):
            x = pad + i * (bw + gap)
            pos.append(x)
            self._block(x, y, bw, bh, title, val, sub, col, act)
        ref = max(self.smr_max + 900.0, 1000.0)
        powers = [None, P, P, P, P, st["supply"]]
        cols = [T.BLUE, mode_col, T.GREEN, T.TEAL, T.PURPLE, T.AMBER]
        for i in range(n - 1):
            x1, x2 = pos[i] + bw, pos[i + 1]
            pw = st["v"] * 20 if powers[i] is None else powers[i]
            is_flowing = (st["v"] > 0.3 if powers[i] is None else powers[i] > 0.5)
            self._arrow(x1 + 1, y + bh / 2, x2 - 1, y + bh / 2, pw, ref if powers[i] is not None else 600,
                        cols[i], flow=is_flowing, phase_val=self.phase)

        sx = pos[5]
        sy = y + bh + 20
        self._block(sx - bw * 0.2, sy, bw * 1.4, bh, "SMR (DASAR)", f"{T.fmt(st['smr'], 0)} kW",
                    f"rentang {T.fmt(self.smr_min, 0)}-{T.fmt(self.smr_max, 0)} kW (asumsi)", T.BLUE, True)
        self._arrow(sx + bw / 2, sy, sx + bw / 2, y + bh + 1, st["smr"], ref, T.BLUE,
                    flow=(st["smr"] > 0.5), phase_val=self.smr_phase)

        if st["surplus"] > 0.5:
            txt, col = f"SURPLUS {T.fmt(st['surplus'], 0)} kW (belum ada BESS)", T.AMBER
        elif st["deficit"] > 0.5:
            txt, col = f"DEFISIT {T.fmt(st['deficit'], 0)} kW (pasokan kurang)", T.RED
        else:
            txt, col = "SEIMBANG", T.GREEN
        self.create_text(pad + 4, sy + 10, text=txt, anchor="w", fill=col, font=T.F(10, "bold"))
        self.create_text(pad + 4, sy + 27, text="Daya bruto; rugi-rugi tiap blok belum dimodelkan.", anchor="w", fill=T.SUBTLE, font=T.F(7))
        self.create_text(pad + 4, 12, text="ALUR DAYA  EWT DW61  (penggerak langsung, tanpa gearbox)", anchor="w", fill=T.MUTED, font=T.F(8, "bold"))