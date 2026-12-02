"""Komponen animasi Tkinter Canvas: adegan PLTB+SMR, meter frekuensi, dan scroll frame."""

from __future__ import annotations

import math
import tkinter as tk
from tkinter import ttk
from typing import Any

from .gui_theme import T, mix


class ScrollFrame(ttk.Frame):
    """Frame dengan scrollbar vertikal halus untuk panel parameter."""

    def __init__(self, parent: tk.Misc, width: int = 300) -> None:
        super().__init__(parent, style="Panel.TFrame")
        self.canvas = tk.Canvas(
            self, width=width, bg=T["PANEL"], highlightthickness=0, bd=0
        )
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas, style="Panel.TFrame")
        self.inner.bind(
            "<Configure>",
            lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.bind(
            "<Configure>",
            lambda e: self.canvas.itemconfigure(self._win, width=e.width),
        )
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.vsb.pack(side="right", fill="y")


class TurbineScene(tk.Canvas):
    """Visualisasi interaktif PLTB Semau, generator SMR, dan beban masyarakat."""

    def __init__(self, parent: tk.Misc, **kw: Any) -> None:
        super().__init__(parent, bg=T["BG"], highlightthickness=0, bd=0, **kw)
        self.angle = 0.0
        self.wind_ms = 6.0
        self.p_pltb = 180.0
        self.p_smr = 250.0
        self.load_kw = 225.0
        self.rated_kw = 900.0
        self.status = "Beroperasi normal"
        self.bind("<Configure>", lambda _e: self.redraw())

    def set_state(
        self,
        wind_ms: float,
        p_pltb: float,
        p_smr: float,
        load_kw: float,
        rated_kw: float,
        dt_anim: float = 0.05,
        status: str = "Beroperasi normal",
    ) -> None:
        self.wind_ms = float(wind_ms)
        self.p_pltb = float(p_pltb)
        self.p_smr = float(p_smr)
        self.load_kw = float(load_kw)
        self.rated_kw = max(1.0, float(rated_kw))
        self.status = status
        omega = 0.0 if self.p_pltb <= 0.1 else 0.4 + 2.2 * min(1.5, self.wind_ms / 11.5)
        self.angle = (self.angle + omega * dt_anim * 4.5) % (2.0 * math.pi)
        self.redraw()

    def redraw(self) -> None:
        self.delete("all")
        w = max(320, self.winfo_width())
        h = max(220, self.winfo_height())

        # Latar langit & bukit
        self.create_rectangle(0, 0, w, h, fill=T["BG"], outline="")
        ground_y = int(h * 0.78)
        self.create_rectangle(0, ground_y, w, h, fill="#0d1b2a", outline="")
        self.create_line(0, ground_y, w, ground_y, fill=T["BORDER"], width=2)

        # Turbin PLTB (kiri)
        tx = int(w * 0.25)
        hub_y = int(h * 0.36)
        tower_w = max(8, int(w * 0.015))
        self.create_polygon(
            tx - tower_w, ground_y,
            tx + tower_w, ground_y,
            tx + max(4, tower_w // 2), hub_y,
            tx - max(4, tower_w // 2), hub_y,
            fill="#94a3b8", outline=T["TEXT"], width=1,
        )
        blade_len = min(int(h * 0.28), int(w * 0.18))
        for k in range(3):
            ang = self.angle + k * (2.0 * math.pi / 3.0)
            bx = tx + blade_len * math.cos(ang)
            by = hub_y + blade_len * math.sin(ang)
            self.create_line(tx, hub_y, bx, by, fill=T["TEAL"], width=4, capstyle="round")
        self.create_oval(tx - 8, hub_y - 8, tx + 8, hub_y + 8, fill=T["TEXT"], outline=T["TEAL"], width=2)
        self.create_text(
            tx, ground_y + 18,
            text=f"PLTB: {self.p_pltb:.1f} kW ({self.wind_ms:.1f} m/s)",
            fill=T["TEAL"], font=("Segoe UI", 9, "bold"),
        )

        # SMR (tengah)
        sx = int(w * 0.54)
        sw, sh = 74, 54
        self.create_rectangle(
            sx - sw // 2, ground_y - sh, sx + sw // 2, ground_y,
            fill=T["CARD2"], outline=T["BLUE"], width=2,
        )
        self.create_text(sx, ground_y - sh // 2 - 6, text="SMR", fill=T["BLUE"], font=("Segoe UI", 10, "bold"))
        self.create_text(sx, ground_y - sh // 2 + 12, text=f"{self.p_smr:.1f} kW", fill=T["TEXT"], font=("Segoe UI", 9))

        # Beban masyarakat (kanan)
        lx = int(w * 0.82)
        bw, bh = 86, 62
        self.create_rectangle(
            lx - bw // 2, ground_y - bh, lx + bw // 2, ground_y,
            fill=T["CARD"], outline=T["AMBER"], width=2,
        )
        self.create_text(lx, ground_y - bh // 2 - 6, text="BEBAN", fill=T["AMBER"], font=("Segoe UI", 10, "bold"))
        self.create_text(lx, ground_y - bh // 2 + 12, text=f"{self.load_kw:.1f} kW", fill=T["TEXT"], font=("Segoe UI", 9))

        # Garis aliran daya
        bus_y = ground_y - 24
        self.create_line(tx + 16, bus_y, lx - bw // 2, bus_y, fill=T["GREEN"], width=3, arrow="last")
        self.create_line(sx, ground_y - sh, sx, bus_y, fill=T["BLUE"], width=2)
        self.create_text(w // 2, 22, text=self.status, fill=T["MUTED"], font=("Segoe UI", 9, "bold"))


class FreqMeter(tk.Canvas):
    """Indikator frekuensi grid untuk PID, FOPID, ZOA-PID, dan Hanya droop."""

    def __init__(self, parent: tk.Misc, **kw: Any) -> None:
        super().__init__(parent, bg=T["CARD"], highlightthickness=1, highlightbackground=T["BORDER"], **kw)
        self.f0 = 50.0
        self.band = 0.05
        self.values: dict[str, float] = {}
        self.bind("<Configure>", lambda _e: self.redraw())

    def set_freqs(self, f0: float, band: float, values: dict[str, float]) -> None:
        self.f0 = float(f0)
        self.band = float(band)
        self.values = dict(values)
        self.redraw()

    def redraw(self) -> None:
        self.delete("all")
        w = max(220, self.winfo_width())
        h = max(120, self.winfo_height())
        pad_x = 24
        y_mid = int(h * 0.45)

        f_min, f_max = self.f0 - 0.35, self.f0 + 0.35
        def _x(f: float) -> float:
            ratio = (f - f_min) / max(1e-6, f_max - f_min)
            return pad_x + max(0.0, min(1.0, ratio)) * (w - 2 * pad_x)

        # Pita toleransi +/- band
        x_lo = _x(self.f0 - self.band)
        x_hi = _x(self.f0 + self.band)
        self.create_rectangle(x_lo, y_mid - 14, x_hi, y_mid + 14, fill=mix(T["GREEN"], T["CARD"], 0.72), outline="")
        self.create_line(pad_x, y_mid, w - pad_x, y_mid, fill=T["BORDER"], width=2)
        self.create_line(_x(self.f0), y_mid - 18, _x(self.f0), y_mid + 18, fill=T["TEXT"], dash=(2, 2))
        self.create_text(pad_x, y_mid + 26, text=f"{f_min:.2f} Hz", fill=T["MUTED"], font=("Segoe UI", 8), anchor="w")
        self.create_text(_x(self.f0), y_mid + 26, text=f"{self.f0:.2f} Hz", fill=T["TEXT"], font=("Segoe UI", 8, "bold"))
        self.create_text(w - pad_x, y_mid + 26, text=f"{f_max:.2f} Hz", fill=T["MUTED"], font=("Segoe UI", 8), anchor="e")

        colors = {
            "PID konvensional": T["ORANGE"],
            "FOPID": T["TEAL"],
            "ZOA-PID": T["GREEN"],
            "Hanya droop": T["SUBTLE"],
        }
        for idx, (name, freq) in enumerate(self.values.items()):
            col = colors.get(name, T["BLUE"])
            xp = _x(freq)
            dy = -10 + idx * 6
            self.create_oval(xp - 5, y_mid + dy - 5, xp + 5, y_mid + dy + 5, fill=col, outline=T["BG"], width=1)
        self.create_text(10, 12, text="Pantauan Frekuensi Real-Time", fill=T["TEXT"], font=("Segoe UI", 9, "bold"), anchor="w")
