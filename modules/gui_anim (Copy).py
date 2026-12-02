"""Animasi PLTB: model pemutaran data per jam (Playback), adegan turbin (TurbineScene), dan diagram aliran daya.

Catatan penting (ditampilkan juga di antarmuka):
  * Daya turbin = kurva daya pendekatan akademik (sama dengan Modul 1) pada kecepatan angin hasil interpolasi linear antar jam.
  * RPM rotor hanya PERKIRAAN ilustrasi dari tip-speed ratio asumsi; tidak memengaruhi daya atau energi.
  * Putaran di layar sengaja diperlambat agar terlihat.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import gui_theme as T
from . import hybrid as HY
from .m1_wind_energy import power_curve

try:  # tkinter hanya dibutuhkan oleh kelas tampilan; Playback dapat diuji tanpa tkinter
    import tkinter as tk
except Exception:  # pragma: no cover
    tk = None

BLADE_PROFILE = ((0.06, 0.05), (0.20, 0.11), (0.55, 0.06), (1.0, 0.015),
                 (1.0, -0.010), (0.55, -0.035), (0.20, -0.05), (0.06, -0.03))


def blade_points(cx, cy, length, angle, chord_scale=1.0):
    cs, sn = math.cos(angle), math.sin(angle)
    pts = []
    for u, v in BLADE_PROFILE:
        uu, vv = u * length, v * length * chord_scale
        pts.append(cx + uu * cs - vv * sn)
        pts.append(cy + uu * sn + vv * cs)
    return pts


STATUS_TEXT = {
    "stop": ("BERHENTI  |  di bawah cut-in", T.MUTED),
    "run": ("BEROPERASI  |  daya parsial (kurva kubik)", T.GREEN),
    "rated": ("DAYA NOMINAL  |  di atas rated speed", T.AMBER),
    "cutout": ("CUT-OUT  |  angin terlalu kencang, turbin berhenti", T.RED),
}


# =========================================================================== model pemutaran (tanpa tkinter)
class Playback:
    """Memutar deret waktu per jam (angin, daya PLTB, beban, SMR) sebagai animasi dengan posisi pecahan jam.

    Neraca per jam: SMR mengikuti kebutuhan (beban - PLTB) di dalam [smr_min, smr_max] (ASUMSI model akademik);
    surplus/defisit dihitung terhadap pasokan PLTB + SMR. Antar jam dihaluskan linear HANYA untuk tampilan;
    penjumlahan energi memakai nilai per jam.
    """

    RPM_MIN, RPM_MAX = 12.0, 24.0  # rentang kecepatan putar rotor DW61 (datasheet, kira-kira); hanya untuk ilustrasi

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
            ("e_pltb", self.p), ("e_load", self.L), ("e_used", self.used_h), ("e_smr", self.smr_h), ("e_sur", self.sur_h), ("e_def", self.def_h))}
        self.hourly = {"e_pltb": self.p, "e_load": self.L, "e_used": self.used_h, "e_smr": self.smr_h, "e_sur": self.sur_h, "e_def": self.def_h}
        self.n = len(self.v)
        self.pos = 0.0
        self.speed = 24.0  # jam data per detik nyata
        self.playing = False
        self.loop = True
        self.angle = 0.0
        self.start_pos = 0.0
        self._month_cache: dict = {}

    # --- kontrol
    def seek_fraction(self, frac: float):
        self.pos = float(min(max(frac, 0.0), 1.0)) * (self.n - 2)
        self.start_pos = self.pos

    def seek_date(self, ts: pd.Timestamp):
        i = int(self.index.searchsorted(ts))
        self.pos = float(min(max(i, 0), self.n - 2))
        self.start_pos = self.pos

    def advance(self, dt_real: float):
        if self.playing:
            self.pos += self.speed * dt_real
            if self.pos >= self.n - 2:
                if self.loop:
                    self.pos = 0.0
                    self.start_pos = 0.0
                else:
                    self.pos = float(self.n - 2)
                    self.playing = False
        st = self.state()
        self.angle = (self.angle + math.radians(st["visual_deg_per_s"]) * dt_real) % (2 * math.pi)
        return st

    # --- keadaan pada posisi sekarang
    def _interp(self, arr, i, f):
        return arr[i] * (1 - f) + arr[i + 1] * f

    def state(self) -> dict:
        i = int(self.pos)
        f = self.pos - i
        v = self._interp(self.v, i, f)
        load = float(self._interp(self.L, i, f))
        ci, rv, co = self.tb["cut_in_ms"], self.tb["rated_speed_ms"], self.tb["cut_out_ms"]
        p = float(power_curve(np.array([v]), self.rated, ci, rv, co)[0])
        if v < ci:
            mode, rpm = "stop", 0.0
        elif v < rv:
            mode, rpm = "run", min(max(self.tsr * v / self.R * 60 / (2 * math.pi), self.RPM_MIN), self.RPM_MAX)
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
        return {"ts_utc": ts, "ts_local": local, "v": float(v), "p": p, "load": load, "mode": mode, "rpm": rpm,
                "visual_deg_per_s": rpm * 6.0 * 0.5, "smr": smr, "supply": supply, "dP": dP, "ramp": ramp, "ramp_load": ramp_load,
                "direct": min(p, load), "surplus": max(dP, 0.0), "deficit": max(-dP, 0.0),
                "hour_local": local.hour + local.minute / 60.0, "pos": self.pos, "frac_pos": self.pos / max(self.n - 2, 1), **e}

    def operating_point(self):
        """(PLTB kW, beban kW) pada saat ini, dipakai sebagai titik awal simulasi frekuensi."""
        st = self.state()
        return st["p"], st["load"]

    def window(self, hours: float, npts: int = 240) -> dict:
        """Potongan deret untuk grafik berjalan sampai posisi sekarang (x = jam relatif terhadap sekarang)."""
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
        return {"x": (xs - end).tolist(), "v": v.tolist(), "p": p.tolist(), "load": L.tolist(), "smr": smr.tolist(),
                "supply": (p + smr).tolist(), "surplus": np.clip(dP, 0, None).tolist(), "deficit": (-np.clip(-dP, 0, None)).tolist(),
                "ramp_p": (self.p[ih] - self.p[ih - 1]).tolist(), "ramp_l": (self.L[ih] - self.L[ih - 1]).tolist()}

    def monthly_energy(self, year: int, key: str = "e_pltb") -> tuple[list[float], int]:
        """Energi (MWh) per bulan pada tahun `year` sampai posisi sekarang (bulan yang belum tiba = 0) dan indeks bulan berjalan."""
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


# =========================================================================== adegan turbin
class TurbineScene(tk.Canvas if tk else object):
    """Adegan turbin: langit (siang/malam mengikuti jam lokal), awan, garis angin, menara setinggi hub, rotor berputar."""

    def __init__(self, parent, hub_height=69.0, rotor_d=60.9):
        # Tinggi awal disediakan agar canvas tidak runtuh saat jendela aplikasi pendek.
        super().__init__(parent, bg=T.BG, highlightthickness=0, height=220)
        self.hub_height, self.rotor_d = hub_height, rotor_d
        self.cloud_phase = [0.1, 0.45, 0.8]
        self.streak_phase = [i / 16.0 for i in range(16)]
        self.stars = [((i * 7919) % 997 / 997.0, (i * 104729) % 991 / 991.0 * 0.55) for i in range(40)]
        self.last_state = None
        self.title_text = ""

    def set_geometry(self, hub_height, rotor_d):
        self.hub_height, self.rotor_d = hub_height, rotor_d

    def render(self, st: dict, angle: float, dt: float):
        self.delete("all")
        # Gunakan ukuran canvas aktual. Versi lama memaksa koordinat minimal 240 px,
        # sehingga saat ruang tab lebih pendek gambar dihitung lebih tinggi daripada
        # area canvas dan bagian bawah/atas turbin tampak terpotong.
        w = max(self.winfo_width(), 320)
        h = max(self.winfo_height(), 140)
        ground_y = h * 0.84
        hour = st["hour_local"]
        day = max(0.0, min(1.0, 0.5 + 0.8 * math.sin(2 * math.pi * (hour - 6) / 24)))
        # --- langit (gradasi pita)
        top = T.mix("#050a1a", "#2f6fb3", day)
        hor = T.mix("#14233f", "#cfe9f7", day)
        bands = 22
        for k in range(bands):
            y0, y1 = ground_y * k / bands, ground_y * (k + 1) / bands + 1
            self.create_rectangle(0, y0, w, y1, fill=T.mix(top, hor, (k / (bands - 1)) ** 1.4), outline="")
        if day < 0.55:  # bintang
            for sx, sy in self.stars:
                self.create_oval(sx * w, sy * h, sx * w + 1.6, sy * h + 1.6, fill=T.mix("#ffffff", top, day * 1.6), outline="")
        # --- matahari / bulan
        if 6 <= hour <= 18:
            fr = (hour - 6) / 12.0
            sx, sy = w * (0.08 + 0.84 * fr), ground_y - math.sin(math.pi * fr) * h * 0.58
            self.create_oval(sx - 26, sy - 26, sx + 26, sy + 26, fill=T.mix("#fff3b0", hor, 0.35), outline="")
            self.create_oval(sx - 15, sy - 15, sx + 15, sy + 15, fill="#ffe27a", outline="")
        else:
            fr = ((hour - 18) % 24) / 12.0
            sx, sy = w * (0.08 + 0.84 * fr), ground_y - math.sin(math.pi * fr) * h * 0.5
            self.create_oval(sx - 13, sy - 13, sx + 13, sy + 13, fill="#dbe7f5", outline="")
            self.create_oval(sx - 6, sy - 15, sx + 15, sy + 6, fill=top, outline="")
        # --- awan (bergeser mengikuti angin)
        v = st["v"]
        for k in range(len(self.cloud_phase)):
            self.cloud_phase[k] = (self.cloud_phase[k] + (0.01 + 0.012 * v) * dt * (0.6 + 0.2 * k) / 6.0) % 1.35
            cx, cy = (self.cloud_phase[k] - 0.15) * w, h * (0.14 + 0.1 * k)
            col = T.mix("#ffffff", top, 0.45 + 0.4 * (1 - day))
            for dx, dy, rx in ((-34, 4, 34), (0, -6, 42), (36, 5, 32)):
                self.create_oval(cx + dx - rx, cy + dy - 14, cx + dx + rx, cy + dy + 14, fill=col, outline="")
        # --- laut dan daratan
        self.create_rectangle(0, ground_y - 6, w, h, fill=T.mix("#0c3b5a", "#06121f", 1 - day), outline="")
        pts = [0, h]
        for i in range(0, 41):
            x = w * i / 40
            pts += [x, ground_y - 10 - 12 * math.sin(i / 40 * math.pi * 2.2 + 0.8) - 6 * math.sin(i * 0.9)]
        pts += [w, h]
        self.create_polygon(*pts, fill=T.mix("#1f6b45", "#0b2a1c", 1 - day), outline="")
        # --- garis angin
        n_streak = int(min(16, 2 + v * 1.1)) if v > 0.4 else 0
        speed_px = 50 + v * 38
        for k in range(n_streak):
            self.streak_phase[k] = (self.streak_phase[k] + speed_px * dt / (w + 200)) % 1.0
            x = self.streak_phase[k] * (w + 200) - 100
            y = h * (0.12 + 0.62 * ((k * 0.6180339) % 1.0))
            ln = 24 + v * 4
            self.create_line(x, y, x + ln, y, fill=T.mix("#ffffff", top, 0.62 - 0.1 * day), width=1.5 + min(v, 14) / 10)
        # --- turbin
        # Skala rotor dan menara adaptif terhadap ukuran canvas. Sisakan ruang
        # konsisten untuk label rotor, serta batasi radius agar tidak keluar sisi.
        Rpx = max(22.0, min(h * 0.22, w * 0.11, 76.0))
        top_clearance = 66.0
        tower_space = max(22.0, ground_y - top_clearance - Rpx)
        tower_px = tower_space * min(max(self.hub_height / 70.0, 0.0), 1.0)
        bx = w * 0.42
        hub_y = ground_y - tower_px
        base_w, top_w = max(Rpx * 0.17, 9), max(Rpx * 0.075, 4)
        self.create_polygon(bx - base_w, ground_y, bx + base_w, ground_y, bx + top_w, hub_y, bx - top_w, hub_y,
                            fill=T.mix("#e8edf5", "#243248", 1 - day * 0.8), outline="")
        nac_col = T.mix("#cfd8e6", "#2a3a55", 1 - day * 0.85)
        self.create_rectangle(bx - Rpx * 0.12, hub_y - Rpx * 0.055, bx + Rpx * 0.20, hub_y + Rpx * 0.055, fill=nac_col, outline="")
        blade_col = T.mix("#f4f7fb", "#3b4f72", 1 - day * 0.85)
        for b in range(3):
            self.create_polygon(*blade_points(bx, hub_y, Rpx, angle + b * 2 * math.pi / 3 - math.pi / 2), fill=blade_col, outline=T.mix(blade_col, "#000000", 0.35))
        mode_col = {"stop": T.MUTED, "run": T.GREEN, "rated": T.AMBER, "cutout": T.RED}[st["mode"]]
        self.create_oval(bx - Rpx * 0.075, hub_y - Rpx * 0.075, bx + Rpx * 0.075, hub_y + Rpx * 0.075, fill=mode_col, outline="#ffffff")
        # --- dimensi & label
        dx = max(Rpx * 1.35, bx - Rpx * 1.28)
        self.create_line(dx, ground_y, dx, hub_y, fill=T.AMBER, arrow="both")
        self.create_text(dx - 6, (ground_y + hub_y) / 2, text=f"hub {T.fmt(self.hub_height, 0)} m", anchor="e", fill=T.AMBER, font=T.F(9, "bold"))
        self.create_line(bx - Rpx, hub_y - Rpx - 12, bx + Rpx, hub_y - Rpx - 12, fill=T.MUTED, arrow="both", dash=(3, 3))
        # Label diameter ditempatkan di kanan rotor agar tidak bertabrakan dengan kartu status.
        self.create_text(bx + Rpx + 12, hub_y + Rpx * 0.48, text=f"rotor \u00d8 {T.fmt(self.rotor_d, 1)} m",
                         anchor="w", fill=T.TEXT, font=T.F(8))
        # --- kartu status di pojok
        txt, col = STATUS_TEXT[st["mode"]]
        self.create_rectangle(12, 12, 12 + 9 * len(txt) * 0.78 + 28, 40, fill=T.mix(col, T.BG, 0.8), outline=col)
        self.create_text(24, 26, text=txt, anchor="w", fill=col, font=T.F(10, "bold"))
        self.create_text(w - 14, 22, text=st["ts_local"].strftime("%d %b %Y  %H:%M") + " WITA", anchor="e", fill=T.TEXT, font=T.F(13, "bold"))
        self.create_text(w - 14, 42, text=st["ts_utc"].strftime("%Y-%m-%d %H:%M") + " UTC", anchor="e", fill=T.MUTED, font=T.F(9))
        self.create_text(w - 14, h - 12, text="RPM perkiraan ilustrasi; putaran layar diperlambat", anchor="e", fill=T.SUBTLE, font=T.F(8))
        self.create_text(14, h - 12, text=f"RPM \u2248 {T.fmt(st['rpm'], 1)}", anchor="w", fill=T.TEAL, font=T.F(10, "bold"))


# =========================================================================== diagram alur komponen (angin sampai beban)
class PlantDiagram(tk.Canvas if tk else object):
    """Alur daya: Angin -> Rotor (pitch) -> Generator (penggerak langsung) -> Konverter -> Trafo -> Titik sambung -> Beban, SMR masuk di titik sambung.

    Susunan komponen mengikuti EWT DW61 (tanpa gearbox, generator sinkron multi-kutub, konverter penuh back-to-back).
    Daya di tiap blok sama (bruto); rugi-rugi tiap blok TIDAK dimodelkan.
    """

    BLOCKS = ["ANGIN", "ROTOR", "GENERATOR", "KONVERTER", "TRAFO", "TITIK SAMBUNG", "BEBAN"]

    def __init__(self, parent, smr_min=200.0, smr_max=300.0):
        super().__init__(parent, bg=T.CARD, highlightthickness=0, height=150)
        self.smr_min, self.smr_max = smr_min, smr_max
        self.phase = 0.0

    def _block(self, x, y, w, h, title, value, sub, color, active=True):
        col = color if active else T.SUBTLE
        self.create_rectangle(x, y, x + w, y + h, fill=T.mix(col, T.CARD, 0.84 if active else 0.9), outline=col, width=2 if active else 1)
        self.create_text(x + w / 2, y + 12, text=title, fill=col, font=T.F(8, "bold"))
        self.create_text(x + w / 2, y + h * 0.50, text=value, fill=T.TEXT if active else T.MUTED, font=T.F(12, "bold"))
        self.create_text(x + w / 2, y + h - 12, text=sub, fill=T.MUTED, font=T.F(7))

    def _arrow(self, x1, y1, x2, y2, power, ref, color, flow=True):
        if power < 0.5:
            self.create_line(x1, y1, x2, y2, fill=T.BORDER, width=2, dash=(4, 3), arrow="last")
            return
        wd = 2 + 9 * min(power / ref, 1.0) ** 0.6
        self.create_line(x1, y1, x2, y2, fill=T.mix(color, T.CARD, 0.45), width=wd, arrow="last", arrowshape=(10 + wd * 0.4, 12 + wd * 0.4, 4 + wd * 0.3))
        if flow:
            for k in range(3):
                ph = (self.phase + k / 3.0) % 1.0
                self.create_oval(x1 + (x2 - x1) * ph - 3, y1 + (y2 - y1) * ph - 3, x1 + (x2 - x1) * ph + 3, y1 + (y2 - y1) * ph + 3, fill="#ffffff", outline="")

    def render(self, st: dict, dt: float = 0.033):
        self.delete("all")
        w, h = max(self.winfo_width(), 520), max(self.winfo_height(), 145)
        self.phase = (self.phase + dt * (0.3 + min(st["p"], 900) / 900.0 * 1.2)) % 1.0
        n, gap, pad = len(self.BLOCKS), 10, 10
        bw = (w - 2 * pad - (n - 1) * gap) / n
        bh = min(62, max(42, (h - 58) / 2))
        y = 24
        mode_col = {"stop": T.MUTED, "run": T.GREEN, "rated": T.AMBER, "cutout": T.RED}[st["mode"]]
        running = st["mode"] in ("run", "rated")
        pitch = {"stop": "pitch: bilah diam", "run": "pitch: optimal", "rated": "pitch: batasi daya", "cutout": "pitch: bendera"}[st["mode"]]
        P = st["p"]
        vals = [(f"{T.fmt(st['v'], 1)} m/s", "WSC 69 m", T.BLUE, True),
                (f"{T.fmt(st['rpm'], 1)} rpm", pitch, mode_col, running),
                (f"{T.fmt(P, 0)} kW", "sinkron multi-kutub", T.GREEN, running),
                (f"{T.fmt(P, 0)} kW", "AC-DC-AC, 50 Hz", T.TEAL, running),
                (f"{T.fmt(P, 0)} kW", "690 V ke jaringan", T.PURPLE, running),
                (f"{T.fmt(st['supply'], 0)} kW", "PLTB + SMR", T.AMBER, True),
                (f"{T.fmt(st['load'], 0)} kW", "sintetis (asumsi)", T.ORANGE, True)]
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
            self._arrow(x1 + 1, y + bh / 2, x2 - 1, y + bh / 2, pw, ref if powers[i] is not None else 600, cols[i], flow=(st["v"] > 0.5 if powers[i] is None else powers[i] > 0.5))
        # SMR di bawah titik sambung
        sx = pos[5]
        sy = y + bh + 20
        self._block(sx - bw * 0.2, sy, bw * 1.4, bh, "SMR (DASAR)", f"{T.fmt(st['smr'], 0)} kW", f"rentang {T.fmt(self.smr_min, 0)}-{T.fmt(self.smr_max, 0)} kW (asumsi)", T.BLUE, True)
        self._arrow(sx + bw / 2, sy, sx + bw / 2, y + bh + 1, st["smr"], ref, T.BLUE)
        # status neraca
        if st["surplus"] > 0.5:
            txt, col = f"SURPLUS {T.fmt(st['surplus'], 0)} kW (belum ada BESS)", T.AMBER
        elif st["deficit"] > 0.5:
            txt, col = f"DEFISIT {T.fmt(st['deficit'], 0)} kW (pasokan kurang)", T.RED
        else:
            txt, col = "SEIMBANG", T.GREEN
        self.create_text(pad + 4, sy + 10, text=txt, anchor="w", fill=col, font=T.F(10, "bold"))
        self.create_text(pad + 4, sy + 27, text="Daya bruto; rugi-rugi tiap blok belum dimodelkan.", anchor="w", fill=T.SUBTLE, font=T.F(7))
        self.create_text(pad + 4, 12, text="ALUR DAYA  EWT DW61  (penggerak langsung, tanpa gearbox)", anchor="w", fill=T.MUTED, font=T.F(8, "bold"))
