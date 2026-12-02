#!/usr/bin/env python3
"""PLTB Pulau Semau - Simulasi Terintegrasi (antarmuka jendela).

Cukup jalankan file ini (tombol Run di VS Code, atau  python PLTB_Semau_GUI.py).

Konfigurasi dikunci: EWT DW61, 900 kW, hub 69 m, permukaan vegtype_7.
  * Semua grafik per jam (turbin, daya, beban, SMR, surplus/defisit, ramp rate, energi) mengikuti SATU waktu simulasi
    yang diatur di tab 'Simulasi'.
  * Tab 'Frekuensi' bekerja per detik (SMR 200-300 kW = ASUMSI model akademik), dimulai dari kondisi pada jam simulasi.
Perhitungan memakai modul yang sama dengan main.py sehingga angkanya identik.
"""
from __future__ import annotations

import contextlib
import copy
import os
import queue
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tkinter as tk
from tkinter import messagebox, ttk

import numpy as np
import pandas as pd
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure

from modules import common as C
from modules import gui_anim as GA
from modules import gui_plots as GP
from modules import gui_theme as T
from modules import hybrid as HY
from modules import m1_wind_energy as M1
from modules import m2_load_operation as M2
from modules import m3_frequency as M3
from modules import reporting as R
from modules.gui_theme import fmt

APP_TITLE = "PLTB Pulau Semau  |  Simulasi Terintegrasi"
DEFAULT_ZOA = (8.368815, 0.435484, 4.584569)  # dipakai bila belum ada hasil optimasi tersimpan
SPEEDS = [("1 jam / detik", 1), ("3 jam / detik", 3), ("6 jam / detik", 6), ("12 jam / detik", 12), ("1 hari / detik", 24),
          ("3 hari / detik", 72), ("1 minggu / detik", 168), ("1 bulan / detik", 720)]
LIVE_SPEEDS = [("0,5x", 0.5), ("1x (waktu nyata)", 1.0), ("2x", 2.0), ("5x", 5.0), ("10x", 10.0), ("20x", 20.0)]
START_DEFAULT = "2024-07-01"
MAIN = "S2"

# (bagian, label, jalur config, satuan, tipe, (min, maks), kelompok perubahan)
PARAMS = [
    ("Turbin (EWT DW61)", "Daya nominal", "turbine.rated_kw", "kW", float, (50, 20000), "m12"),
    ("Turbin (EWT DW61)", "Cut-in", "turbine.cut_in_ms", "m/s", float, (0.5, 10), "m12"),
    ("Turbin (EWT DW61)", "Rated speed (asumsi)", "turbine.rated_speed_ms", "m/s", float, (5, 30), "m12"),
    ("Turbin (EWT DW61)", "Cut-out", "turbine.cut_out_ms", "m/s", float, (10, 50), "m12"),
    ("Turbin (EWT DW61)", "Diameter rotor", "turbine.rotor_diameter_m", "m", float, (5, 200), "m12"),
    ("Beban (nilai jurnal)", "Beban rata-rata", "load.mean_kw", "kW", float, (1, 1e5), "m12"),
    ("Beban (nilai jurnal)", "Beban puncak", "load.peak_kw", "kW", float, (1, 1e5), "m12"),
    ("Beban (nilai jurnal)", "Lantai profil (asumsi)", "load.profile.base_fraction", "x rata2", float, (0.0, 0.9), "m12"),
    ("Beban (nilai jurnal)", "Seed profil (asumsi)", "load.profile.seed", "", int, (0, 10 ** 9), "m12"),
    ("SMR (asumsi akademik)", "Daya minimum", "frequency.smr.min_kw", "kW", float, (0, 5000), "m3"),
    ("SMR (asumsi akademik)", "Daya maksimum", "frequency.smr.max_kw", "kW", float, (1, 5000), "m3"),
    ("SMR (asumsi akademik)", "Titik operasi standar", "frequency.smr.op_kw", "kW", float, (0, 5000), "m3"),
    ("SMR (asumsi akademik)", "Konstanta waktu T", "frequency.smr.T_s", "s", float, (0.5, 120), "m3"),
    ("SMR (asumsi akademik)", "Batas ramp", "frequency.smr.ramp_limit_pu_per_s", "pu/s", float, (0.001, 1), "m3"),
    ("Frekuensi (asumsi akademik)", "Inersia H", "frequency.H_s", "s", float, (0.5, 30), "m3"),
    ("Frekuensi (asumsi akademik)", "Redaman D", "frequency.D_pu", "pu", float, (0.0, 10), "m3"),
    ("Frekuensi (asumsi akademik)", "Droop R", "frequency.droop_R_pu", "pu", float, (0.005, 1), "m3"),
    ("Frekuensi (asumsi akademik)", "Skala gangguan", "frequency.disturbance_scale", "x", float, (0.01, 3), "m3"),
    ("Frekuensi (asumsi akademik)", "Pita settling", "frequency.settling_band_hz", "Hz", float, (0.001, 1), "m3"),
    ("PID konvensional (awal)", "Kp", "frequency.pid_conventional.Kp", "pu/Hz", float, (0, 50), "m3"),
    ("PID konvensional (awal)", "Ki", "frequency.pid_conventional.Ki", "", float, (0, 50), "m3"),
    ("PID konvensional (awal)", "Kd", "frequency.pid_conventional.Kd", "", float, (0, 50), "m3"),
    ("Optimasi ZOA", "Populasi", "zoa.population", "", int, (4, 200), "m3"),
    ("Optimasi ZOA", "Iterasi maksimum", "zoa.iterations", "", int, (2, 500), "m3"),
    ("Optimasi ZOA", "Jumlah run", "zoa.n_independent_runs", "", int, (1, 10), "m3"),
    ("Optimasi ZOA", "Seed", "zoa.seed", "", int, (0, 10 ** 9), "m3"),
]


def get_path(cfg, path):
    node = cfg
    for p in path.split("."):
        node = node[p]
    return node


def set_path(cfg, path, value):
    node = cfg
    parts = path.split(".")
    for p in parts[:-1]:
        node = node[p]
    node[parts[-1]] = value


def locked_config(base: dict) -> dict:
    """Konfigurasi dikunci: satu skenario utama (69 m, vegtype_7)."""
    cfg = copy.deepcopy(base)
    cfg["scenarios"] = {MAIN: {"hub_height_m": 69, "surface": "vegtype_7"}}
    cfg["main_scenario"] = MAIN
    smr = cfg["frequency"]["smr"]
    smr.setdefault("min_kw", 200.0)
    smr.setdefault("max_kw", 300.0)
    smr.setdefault("op_kw", 250.0)
    cfg["plots"]["zoom_start"] = START_DEFAULT
    return cfg


class QueueWriter:
    def __init__(self, q):
        self.q = q

    def write(self, s):
        if s:
            self.q.put(("log", s))
        return len(s)

    def flush(self):
        pass


# =========================================================================== halaman statis (matplotlib / tabel)
class ChartPage(tk.Frame):
    """Satu grafik matplotlib (tema gelap) dengan toolbar zoom/geser; digambar malas saat tab dibuka."""

    def __init__(self, parent, draw_fn, figsize=(10, 6)):
        super().__init__(parent, bg=T.BG)
        self.draw_fn = draw_fn
        self.fig = Figure(figsize=figsize, dpi=100, facecolor=T.BG, layout="constrained")
        self.canvas = FigureCanvasTkAgg(self.fig, master=self)
        bar = tk.Frame(self, bg=T.BG)
        bar.pack(side="bottom", fill="x")
        try:
            self.toolbar = NavigationToolbar2Tk(self.canvas, bar)
            self.toolbar.update()
            try:
                self.toolbar.configure(background=T.PANEL)
                for w in self.toolbar.winfo_children():
                    try:
                        w.configure(background=T.PANEL)
                    except Exception:
                        pass
            except Exception:
                pass
        except Exception:
            self.toolbar = None
        self.canvas.get_tk_widget().pack(side="top", fill="both", expand=True)
        self.dirty = True
        self.payload = None

    def set_payload(self, cfg, res):
        self.payload = (cfg, res)
        self.dirty = True

    def ensure(self):
        if self.dirty and self.payload is not None:
            try:
                self.draw_fn(self.fig, *self.payload)
                self.canvas.draw_idle()
            except Exception:
                traceback.print_exc()
            self.dirty = False


class TablePage(tk.Frame):
    def __init__(self, parent, note=""):
        super().__init__(parent, bg=T.BG)
        if note:
            tk.Label(self, text=note, bg=T.BG, fg=T.AMBER, font=T.F(9), anchor="w", justify="left").pack(fill="x", padx=10, pady=(8, 2))
        self.table = T.DataTable(self)
        self.table.pack(fill="both", expand=True, padx=10, pady=8)
        self.dirty = False
        self.df = None
        self.nd = 2

    def set_df(self, df, nd=2):
        self.df, self.nd, self.dirty = df, nd, True

    def ensure(self):
        if self.dirty and self.df is not None:
            self.table.show(self.df, self.nd)
            self.dirty = False


def stat_card(parent, title, color, init="-", size=16):
    c = tk.Frame(parent, bg=T.CARD, highlightbackground=T.BORDER, highlightthickness=1)
    tk.Label(c, text=title.upper(), bg=T.CARD, fg=T.MUTED, font=T.F(7, "bold")).pack(anchor="w", padx=8, pady=(5, 0))
    lab = tk.Label(c, text=init, bg=T.CARD, fg=color, font=T.F(size, "bold"))
    lab.pack(anchor="w", padx=8, pady=(0, 5))
    return c, lab


# =========================================================================== aplikasi
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        T.pick_fonts(self)
        self.title(APP_TITLE)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(1640, sw - 40)}x{min(960, sh - 60)}+20+10")
        # Beri ruang vertikal sedikit lebih baik untuk kanvas animasi pada layar laptop.
        self.minsize(1280, 680)
        self.configure(bg=T.BG)
        T.apply_styles(self)

        self.base_cfg = locked_config(C.load_config())
        self.cfg = copy.deepcopy(self.base_cfg)
        self.q: queue.Queue = queue.Queue()
        self.busy = False
        self.wind = None
        self.r1 = self.r2 = self.r3 = None
        self.r3_official = False
        self.hyb_summary = None
        self.month_vmax = 200.0
        self.pb: GA.Playback | None = None
        self.pages: list = []
        self.run_buttons: list[T.FlatButton] = []
        self.param_vars: dict[str, tk.StringVar] = {}
        self.zoa_gains = self._saved_zoa()
        self._last_t = time.perf_counter()
        self._frame = 0
        self._scale_guard = False
        self._clock_text = ""
        self._freq_entered = False
        # keadaan simulasi frekuensi
        self.live: M3.FreqLive | None = None
        self.live_sysp = None
        self.live_dists = None
        self.live_dPL = 0.0
        self.live_dPw = 0.0
        self.live_running = False
        self.live_speed = 2.0
        self.live_acc = 0.0
        self.sched = None
        self.freq_snapshot = None  # (p_kw, load_kw, label waktu) pada jam simulasi saat tab Frekuensi dibuka

        self._build_header()
        body = tk.Frame(self, bg=T.BG)
        body.pack(fill="both", expand=True)
        self._build_sidebar(body)
        self._build_main(body)
        self._build_statusbar()
        self.after(60, self._poll)
        self.after(33, self._tick)
        self.after(250, self.startup)

    # ------------------------------------------------------------------ kerangka
    def _build_header(self):
        bar = tk.Frame(self, bg=T.PANEL, height=58)
        bar.pack(fill="x")
        bar.pack_propagate(False)
        tk.Frame(bar, bg=T.TEAL, width=5).pack(side="left", fill="y")
        box = tk.Frame(bar, bg=T.PANEL)
        box.pack(side="left", padx=16)
        tk.Label(box, text="PLTB PULAU SEMAU", bg=T.PANEL, fg=T.TEXT, font=T.F(16, "bold")).pack(anchor="w", pady=(7, 0))
        tk.Label(box, text="Simulasi terintegrasi  |  PLTB EWT DW61 900 kW  |  hub 69 m  |  SMR pendukung  |  kestabilan frekuensi",
                 bg=T.PANEL, fg=T.MUTED, font=T.F(9)).pack(anchor="w")
        right = tk.Frame(bar, bg=T.PANEL)
        right.pack(side="right", padx=16)
        self.chip_state = T.Chip(right, "MEMUAT", T.AMBER)
        self.chip_state.pack(side="right", padx=4, pady=16)
        self.clock_lab = tk.Label(right, text="Waktu simulasi: -", bg=T.PANEL, fg=T.TEAL, font=T.F(12, "bold"))
        self.clock_lab.pack(side="right", padx=14)

    def _build_statusbar(self):
        bar = tk.Frame(self, bg=T.PANEL, height=30)
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)
        self.status_var = tk.StringVar(value="Siap.")
        tk.Label(bar, textvariable=self.status_var, bg=T.PANEL, fg=T.MUTED, font=T.F(9), anchor="w").pack(side="left", padx=14)
        self.progress = ttk.Progressbar(bar, mode="determinate", length=260, maximum=100)
        self.progress.pack(side="right", padx=14, pady=8)

    def _build_sidebar(self, parent):
        side = tk.Frame(parent, bg=T.PANEL, width=318)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Label(side, text="PARAMETER", bg=T.PANEL, fg=T.TEAL, font=T.F(10, "bold")).pack(anchor="w", padx=16, pady=(14, 0))
        fixed = tk.Frame(side, bg=T.CARD, highlightbackground=T.BORDER, highlightthickness=1)
        fixed.pack(fill="x", padx=14, pady=(6, 4))
        tk.Label(fixed, text="DIKUNCI", bg=T.CARD, fg=T.MUTED, font=T.F(7, "bold")).pack(anchor="w", padx=8, pady=(5, 0))
        tk.Label(fixed, text="EWT DW61  |  hub 69 m  |  vegtype_7\nData angin NASA POWER (WSC) 2001-2025", bg=T.CARD, fg=T.TEXT, font=T.F(9), justify="left").pack(anchor="w", padx=8, pady=(0, 6))
        tk.Label(side, text="Nilai bertanda (asumsi) bukan data aktual.", bg=T.PANEL, fg=T.SUBTLE, font=T.F(8)).pack(anchor="w", padx=16, pady=(0, 4))
        btns = tk.Frame(side, bg=T.PANEL)
        btns.pack(fill="x", side="bottom", padx=14, pady=12)
        self.btn_apply = T.FlatButton(btns, "Terapkan & hitung", self.apply_and_run, accent=True)
        self.btn_apply.pack(fill="x", pady=(0, 6))
        self.run_buttons.append(self.btn_apply)
        b2 = T.FlatButton(btns, "Optimasi ulang ZOA saja", self.run_zoa, bg=T.CARD2)
        b2.pack(fill="x", pady=(0, 6))
        self.run_buttons.append(b2)
        T.FlatButton(btns, "Kembalikan ke bawaan", self.reset_params, bg=T.CARD2).pack(fill="x")
        sf = T.ScrollFrame(side, bg=T.PANEL, width=290)
        sf.pack(fill="both", expand=True, padx=(8, 0))
        last = None
        for sec, label, path, unit, typ, rng, grp in PARAMS:
            if sec != last:
                self._section(sf.inner, sec)
                last = sec
            self._entry_row(sf.inner, label, path, unit, get_path(self.cfg, path))

    def _section(self, parent, title):
        f = tk.Frame(parent, bg=T.PANEL)
        f.pack(fill="x", padx=10, pady=(14, 3))
        tk.Label(f, text=title.upper(), bg=T.PANEL, fg=T.TEAL, font=T.F(8, "bold")).pack(anchor="w")
        tk.Frame(f, bg=T.BORDER, height=1).pack(fill="x", pady=(2, 0))

    def _entry_row(self, parent, label, path, unit, value):
        f = tk.Frame(parent, bg=T.PANEL)
        f.pack(fill="x", padx=10, pady=2)
        tk.Label(f, text=label, bg=T.PANEL, fg=T.TEXT, font=T.F(9), width=19, anchor="w").pack(side="left")
        tk.Label(f, text=unit, bg=T.PANEL, fg=T.SUBTLE, font=T.F(8), width=6, anchor="w").pack(side="right")
        var = tk.StringVar(value=self._fmt_param(value))
        e = tk.Entry(f, textvariable=var, width=8, bg=T.CARD2, fg=T.TEXT, insertbackground=T.TEAL, relief="flat", justify="right",
                     highlightthickness=1, highlightbackground=T.BORDER, highlightcolor=T.TEAL, font=T.F(9))
        e.pack(side="right", padx=4, ipady=2)
        e.bind("<Return>", lambda ev: self.apply_and_run())
        self.param_vars[path] = var

    @staticmethod
    def _fmt_param(v):
        return f"{v:.10g}" if isinstance(v, float) else str(v)

    def _build_main(self, parent):
        main = tk.Frame(parent, bg=T.BG)
        main.pack(side="left", fill="both", expand=True)
        self.nb = ttk.Notebook(main)
        self.nb.pack(fill="both", expand=True, padx=10, pady=(10, 0))
        self.tab_home, self.tab_sim, self.tab_energy, self.tab_load, self.tab_freq, self.tab_out = [tk.Frame(self.nb, bg=T.BG) for _ in range(6)]
        for tab, name in ((self.tab_home, "  Beranda  "), (self.tab_sim, "  Simulasi  "), (self.tab_energy, "  Energi  "),
                          (self.tab_load, "  Beban  "), (self.tab_freq, "  Frekuensi  "), (self.tab_out, "  Hasil (opsional)  ")):
            self.nb.add(tab, text=name)
        self._build_home()
        self._build_sim()
        self._build_energy()
        self._build_load()
        self._build_freq()
        self._build_out()
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self._on_tab_changed())

    # ------------------------------------------------------------------ Beranda
    def _build_home(self):
        t = self.tab_home
        hero = tk.Frame(t, bg=T.CARD, highlightbackground=T.BORDER, highlightthickness=1)
        hero.pack(fill="x", padx=6, pady=(12, 10))
        tk.Frame(hero, bg=T.TEAL, height=3).pack(fill="x")
        tk.Label(hero, text="Dari data angin per jam sampai kestabilan frekuensi", bg=T.CARD, fg=T.TEXT, font=T.F(18, "bold")).pack(anchor="w", padx=18, pady=(14, 2))
        tk.Label(hero, text="PLTB EWT DW61 (900 kW) bersama SMR pendukung melayani beban Pulau Semau. Semua grafik per jam bergerak pada satu waktu simulasi; "
                 "kestabilan frekuensi diuji per detik dengan PID konvensional dan ZOA-PID.", bg=T.CARD, fg=T.MUTED, font=T.F(10), wraplength=1000, justify="left").pack(anchor="w", padx=18, pady=(0, 14))
        row = tk.Frame(t, bg=T.BG)
        row.pack(fill="x", padx=6)
        self.kpis = {}
        specs = [("cf", "Capacity factor PLTB", "%", T.GREEN, "energi bruto / (nominal x jam)"), ("energy", "Energi PLTB per tahun", "MWh", T.TEAL, "BRUTO, tanpa rugi-rugi"),
                 ("served", "Energi beban terlayani", "%", T.BLUE, "PLTB + SMR, tanpa BESS"), ("surplus", "Jam surplus", "%", T.AMBER, "pasokan > beban (SMR di batas bawah)"),
                 ("peakserved", "Beban tinggi terlayani", "%", T.ORANGE, "jam beban persentil-95 tanpa defisit"), ("itae", "ITAE ZOA vs PID", "", T.PURPLE, "jumlah 4 gangguan")]
        for i, (k, ttl, unit, col, note) in enumerate(specs):
            kp = T.KPI(row, ttl, unit, col, note)
            kp.grid(row=0, column=i, sticky="nsew", padx=4, pady=4)
            row.grid_columnconfigure(i, weight=1, uniform="k")
            self.kpis[k] = kp
        lower = tk.Frame(t, bg=T.BG)
        lower.pack(fill="both", expand=True, padx=6, pady=8)
        lower.grid_columnconfigure(0, weight=1, uniform="c")
        lower.grid_columnconfigure(1, weight=1, uniform="c")
        c1 = T.Card(lower, "Cara memakai", T.TEAL)
        c1.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)
        for s in ["1. Tunggu data selesai dimuat (sekitar 20 detik).",
                  "2. Tab 'Simulasi': tekan Putar. Satu waktu ini mengatur turbin, alur daya, dan semua grafik di tab Energi dan Beban.",
                  "3. Tab 'Energi' dan 'Beban' bergerak mengikuti waktu yang sama; sub-tab 'Ringkasan' berisi grafik dan tabel diam.",
                  "4. Tab 'Frekuensi': waktu berhenti di jam terakhir, lalu pilih gangguan G1-G4 dan lihat PID vs ZOA-PID memulihkan 50 Hz per detik.",
                  "5. Ubah parameter di panel kiri, lalu 'Terapkan & hitung'."]:
            tk.Label(c1.body, text=s, bg=T.CARD, fg=T.TEXT, font=T.F(10), anchor="w", justify="left", wraplength=480).pack(fill="x", pady=2)
        c2 = T.Card(lower, "Asumsi yang perlu diingat", T.AMBER)
        c2.grid(row=0, column=1, sticky="nsew", padx=4, pady=4)
        for s in ["Kurva daya = pendekatan akademik (kubik), BUKAN kurva resmi EWT; rated speed 11,5 m/s adalah asumsi.",
                  "Energi PLTB = BRUTO (rugi-rugi blok belum dimodelkan). BESS tidak dihitung.",
                  "Beban per jam = profil SINTETIS; rata-rata dan puncak sama dengan nilai jurnal.",
                  "SMR 200-300 kW (titik standar 250 kW) = ASUMSI model akademik, bukan karakteristik SMR nyata.",
                  "H, D, T, droop, dan skala gangguan = asumsi akademik. RPM rotor = perkiraan ilustrasi.",
                  "Antar jam dihaluskan linear hanya untuk tampilan; energi dihitung dari nilai per jam."]:
            tk.Label(c2.body, text="\u2022  " + s, bg=T.CARD, fg=T.TEXT, font=T.F(10), anchor="w", justify="left", wraplength=480).pack(fill="x", pady=2)
        self.home_info = tk.Label(t, text="", bg=T.BG, fg=T.MUTED, font=T.F(9), anchor="w")
        self.home_info.pack(fill="x", padx=10, pady=(0, 6))

    # ------------------------------------------------------------------ Simulasi (pengatur waktu bersama)
    def _build_sim(self):
        t = self.tab_sim
        top = tk.Frame(t, bg=T.BG)
        top.pack(fill="both", expand=True, padx=6, pady=(8, 0))
        right = tk.Frame(top, bg=T.BG, width=340)
        right.pack(side="right", fill="y", padx=(8, 0))
        right.pack_propagate(False)
        left = tk.Frame(top, bg=T.BG)
        left.pack(side="left", fill="both", expand=True)
        self.graph_pow = T.LineGraph(left, "Daya (kW)", "kW", [("PLTB", T.GREEN, "area"), ("SMR", T.BLUE), ("Beban sintetis", T.ORANGE)], height=92, decimals=0)
        self.graph_pow.pack(side="bottom", fill="x", pady=(6, 0))
        self.graph_wind = T.LineGraph(left, "Angin", "m/s", [("Kecepatan angin", T.TEAL)], height=70, decimals=1)
        self.graph_wind.pack(side="bottom", fill="x", pady=(6, 0))
        self.plant = GA.PlantDiagram(left, self.cfg["frequency"]["smr"]["min_kw"], self.cfg["frequency"]["smr"]["max_kw"])
        self.plant.pack(side="bottom", fill="x", pady=(6, 0))
        self.scene = GA.TurbineScene(left)
        self.scene.pack(side="top", fill="both", expand=True)
        tb = self.cfg["turbine"]
        g = tk.Frame(right, bg=T.CARD, highlightbackground=T.BORDER, highlightthickness=1)
        g.pack(fill="x")
        self.gauge_v = T.ArcGauge(g, "Kecepatan angin", "m/s", 30.0, T.BLUE, size=(165, 120),
                                  marks=[(tb["cut_in_ms"], fmt(tb["cut_in_ms"], 0)), (tb["rated_speed_ms"], fmt(tb["rated_speed_ms"], 1)), (tb["cut_out_ms"], fmt(tb["cut_out_ms"], 0))])
        self.gauge_v.pack(side="left", padx=2, pady=4)
        self.gauge_p = T.ArcGauge(g, "Daya PLTB", "kW", tb["rated_kw"], T.GREEN, marks=[(tb["rated_kw"], "nom.")], size=(165, 120), decimals=0)
        self.gauge_p.pack(side="left", padx=2, pady=4)
        stats = tk.Frame(right, bg=T.BG)
        stats.pack(fill="x", pady=(6, 0))
        self.stat = {}
        for i, (k, ttl, col) in enumerate([("load", "Beban (kW)", T.ORANGE), ("smr", "SMR (kW)", T.BLUE), ("dP", "Neraca dP (kW)", T.AMBER), ("ramp", "Ramp PLTB (kW/jam)", T.PURPLE)]):
            c, lab = stat_card(stats, ttl, col)
            c.grid(row=i // 2, column=i % 2, sticky="nsew", padx=2, pady=2)
            stats.grid_columnconfigure(i % 2, weight=1, uniform="s")
            self.stat[k] = lab
        en = tk.Frame(right, bg=T.CARD, highlightbackground=T.BORDER, highlightthickness=1)
        en.pack(fill="x", pady=(6, 0))
        tk.Label(en, text="ENERGI SEJAK PEMUTARAN DIMULAI", bg=T.CARD, fg=T.MUTED, font=T.F(7, "bold")).pack(anchor="w", padx=8, pady=(5, 2))
        self.energy_lab = {}
        for k, ttl, col in [("e_pltb", "PLTB (bruto)", T.GREEN), ("e_smr", "SMR", T.BLUE), ("e_load", "Beban", T.ORANGE), ("e_used", "PLTB langsung terpakai", T.TEAL),
                            ("e_sur", "Surplus", T.AMBER), ("e_def", "Defisit", T.RED)]:
            r = tk.Frame(en, bg=T.CARD)
            r.pack(fill="x", padx=8)
            tk.Label(r, text=ttl, bg=T.CARD, fg=T.TEXT, font=T.F(9)).pack(side="left")
            lab = tk.Label(r, text="0 kWh", bg=T.CARD, fg=col, font=T.F(10, "bold"))
            lab.pack(side="right")
            self.energy_lab[k] = lab
        tk.Frame(en, height=5, bg=T.CARD).pack()
        tk.Label(right, text="RPM = perkiraan ilustrasi (rentang 12-24 rpm); putaran layar diperlambat. Daya = kurva akademik; rugi-rugi blok belum dimodelkan.",
                 bg=T.BG, fg=T.SUBTLE, font=T.F(8), wraplength=330, justify="left").pack(fill="x", pady=(6, 0))
        bar = tk.Frame(t, bg=T.PANEL, highlightbackground=T.BORDER, highlightthickness=1)
        bar.pack(fill="x", padx=6, pady=8)
        self.btn_play = T.FlatButton(bar, "\u25B6  Putar", self.anim_toggle, accent=True, padx=16)
        self.btn_play.pack(side="left", padx=(10, 6), pady=8)
        T.FlatButton(bar, "\u23EE  Ulang", self.anim_restart).pack(side="left", padx=4)
        tk.Label(bar, text="Kecepatan", bg=T.PANEL, fg=T.MUTED, font=T.F(9)).pack(side="left", padx=(14, 4))
        self.var_speed = tk.StringVar(value=SPEEDS[4][0])
        sp = ttk.Combobox(bar, textvariable=self.var_speed, values=[s[0] for s in SPEEDS], state="readonly", width=16)
        sp.pack(side="left")
        sp.bind("<<ComboboxSelected>>", lambda e: self._on_speed())
        tk.Label(bar, text="Tanggal (YYYY-MM-DD)", bg=T.PANEL, fg=T.MUTED, font=T.F(9)).pack(side="left", padx=(14, 4))
        self.var_jump = tk.StringVar(value=START_DEFAULT)
        je = tk.Entry(bar, textvariable=self.var_jump, width=11, bg=T.CARD2, fg=T.TEXT, insertbackground=T.TEAL, relief="flat", font=T.F(9))
        je.pack(side="left", ipady=3)
        je.bind("<Return>", lambda e: self.anim_jump())
        T.FlatButton(bar, "Lompat", self.anim_jump, padx=10, pady=4).pack(side="left", padx=6)
        self.slider = tk.Scale(bar, from_=0, to=1000, orient="horizontal", showvalue=False, bg=T.PANEL, troughcolor=T.BORDER, highlightthickness=0,
                               activebackground=T.TEAL, sliderrelief="flat", command=self._on_slider, length=280)
        self.slider.pack(side="right", padx=14)
        tk.Label(bar, text="Posisi 2001-2025", bg=T.PANEL, fg=T.MUTED, font=T.F(9)).pack(side="right")

    # ------------------------------------------------------------------ Energi
    def _build_energy(self):
        t = self.tab_energy
        self.nbE = ttk.Notebook(t, style="Sub.TNotebook")
        self.nbE.pack(fill="both", expand=True, padx=6, pady=6)
        self.nbE.bind("<<NotebookTabChanged>>", lambda e: self._on_tab_changed())
        live = tk.Frame(self.nbE, bg=T.BG)
        self.nbE.add(live, text="Langsung (mengikuti waktu simulasi)")
        row = tk.Frame(live, bg=T.BG)
        row.pack(fill="x", pady=(8, 4))
        self.e_stat = {}
        for i, (k, ttl, col) in enumerate([("v", "Angin (m/s)", T.TEAL), ("p", "Daya PLTB (kW)", T.GREEN), ("cf", "CF sejak mulai (%)", T.AMBER), ("e", "Energi sejak mulai", T.BLUE), ("mode", "Status turbin", T.PURPLE)]):
            c, lab = stat_card(row, ttl, col, size=15)
            c.grid(row=0, column=i, sticky="nsew", padx=3)
            row.grid_columnconfigure(i, weight=1, uniform="es")
            self.e_stat[k] = lab
        tb = self.cfg["turbine"]
        self.ge_wind = T.LineGraph(live, "Kecepatan angin WSC 69 m (vegtype_7)", "m/s", [("Kecepatan angin", T.TEAL)], height=170, decimals=1,
                                   hlines=[(tb["cut_in_ms"], T.MUTED, "cut-in"), (tb["rated_speed_ms"], T.AMBER, "rated")])
        self.ge_wind.pack(fill="both", expand=True, pady=(4, 0))
        self.ge_pow = T.LineGraph(live, "Daya keluaran PLTB (kurva daya pendekatan akademik, BRUTO)", "kW", [("PLTB", T.GREEN, "area")], height=170, decimals=0,
                                  hlines=[(tb["rated_kw"], T.AMBER, "nominal")])
        self.ge_pow.pack(fill="both", expand=True, pady=(6, 0))
        self.ge_bar = T.BarGraph(live, "Energi PLTB per bulan pada tahun berjalan (terisi seiring waktu)", "MWh", C.MONTH_NAMES, color=T.GREEN, height=170)
        self.ge_bar.pack(fill="both", expand=True, pady=(6, 6))
        self.e_charts = []
        for name, fn in (("Kurva durasi & distribusi", GP.m1_dist), ("Rata-rata bulanan", GP.m1_monthly), ("28 kombinasi (opsional)", GP.m1_heat)):
            pg = ChartPage(self.nbE, fn)
            self.nbE.add(pg, text="Ringkasan: " + name)
            self.e_charts.append(pg)
        self.e_tables = {}
        for key, name, note in (("scen", "Ringkasan skenario", "Energi BRUTO; kurva daya pendekatan akademik (bukan kurva resmi EWT)."), ("d28", "28 kombinasi (opsional)", "vegtype_8 identik dengan vegtype_7 pada dataset."),
                                ("year", "Energi tahunan", ""), ("check", "Validasi data", "Pemeriksaan teknis saat data dibaca.")):
            tp = TablePage(self.nbE, note)
            self.nbE.add(tp, text="Tabel: " + name)
            self.e_tables[key] = tp
        self.pages += self.e_charts + list(self.e_tables.values())

    # ------------------------------------------------------------------ Beban
    def _build_load(self):
        t = self.tab_load
        self.nbL = ttk.Notebook(t, style="Sub.TNotebook")
        self.nbL.pack(fill="both", expand=True, padx=6, pady=6)
        self.nbL.bind("<<NotebookTabChanged>>", lambda e: self._on_tab_changed())
        live = tk.Frame(self.nbL, bg=T.BG)
        self.nbL.add(live, text="Langsung (mengikuti waktu simulasi)")
        row = tk.Frame(live, bg=T.BG)
        row.pack(fill="x", pady=(8, 4))
        self.l_stat = {}
        for i, (k, ttl, col) in enumerate([("load", "Beban (kW)", T.ORANGE), ("p", "PLTB (kW)", T.GREEN), ("smr", "SMR (kW)", T.BLUE), ("neraca", "Neraca", T.AMBER),
                                           ("direct", "PLTB langsung (% beban)", T.TEAL), ("served", "Beban terlayani (%)", T.PURPLE)]):
            c, lab = stat_card(row, ttl, col, size=15)
            c.grid(row=0, column=i, sticky="nsew", padx=3)
            row.grid_columnconfigure(i, weight=1, uniform="ls")
            self.l_stat[k] = lab
        self.gl_pow = T.LineGraph(live, "Daya: PLTB, SMR dan beban sintetis (ASUMSI)", "kW", [("PLTB", T.GREEN), ("SMR", T.BLUE), ("Pasokan total", T.TEXT), ("Beban sintetis", T.ORANGE)], height=190, decimals=0,
                                  hlines=[(self.cfg["load"]["peak_kw"], T.RED, "puncak jurnal")])
        self.gl_pow.pack(fill="both", expand=True, pady=(4, 0))
        self.gl_sd = T.LineGraph(live, "Surplus (+) dan defisit (-) terhadap pasokan PLTB + SMR (tanpa BESS)", "kW", [("Surplus", T.GREEN, "area"), ("Defisit", T.RED, "area")], height=150, decimals=0, hline=0.0)
        self.gl_sd.pack(fill="both", expand=True, pady=(6, 0))
        self.gl_ramp = T.LineGraph(live, "Ramp rate = [P(t) - P(t-1)] / 1 jam", "kW/jam", [("PLTB", T.GREEN), ("Beban", T.ORANGE)], height=150, decimals=0, hline=0.0)
        self.gl_ramp.pack(fill="both", expand=True, pady=(6, 6))
        sumpage = tk.Frame(self.nbL, bg=T.BG)
        self.nbL.add(sumpage, text="Ringkasan sistem PLTB + SMR")
        tk.Label(sumpage, text="Neraca per jam 2001-2025: SMR mengikuti kebutuhan di dalam rentang (ASUMSI); BESS tidak dihitung; beban per jam SINTETIS.",
                 bg=T.BG, fg=T.AMBER, font=T.F(9), anchor="w").pack(fill="x", padx=10, pady=(8, 2))
        self.sum_table = T.DataTable(sumpage)
        self.sum_table.pack(fill="both", expand=True, padx=10, pady=8)
        self.l_charts = []
        for name, fn in (("PLTB vs beban & profil harian", GP.m2_power_load), ("Ramp rate (distribusi)", GP.m2_ramp), ("Turbin vs beban rata-rata/puncak", GP.m2_eval)):
            pg = ChartPage(self.nbL, fn)
            self.nbL.add(pg, text="Ringkasan: " + name)
            self.l_charts.append(pg)
        self.l_tables = {}
        for key, name in (("eval", "Evaluasi 1 turbin"), ("ramp", "Ramp rate"), ("notes", "Catatan konsistensi jurnal")):
            tp = TablePage(self.nbL, "PLTB saja terhadap beban sintetis (tanpa SMR). Beban per jam = PROFIL SINTETIS; nilai jurnal tidak diubah.")
            self.nbL.add(tp, text="Tabel: " + name)
            self.l_tables[key] = tp
        self.pages += self.l_charts + list(self.l_tables.values())

    # ------------------------------------------------------------------ Frekuensi (per detik)
    def _build_freq(self):
        t = self.tab_freq
        self.nbF = ttk.Notebook(t, style="Sub.TNotebook")
        self.nbF.pack(fill="both", expand=True, padx=6, pady=6)
        self.nbF.bind("<<NotebookTabChanged>>", lambda e: self._on_tab_changed())
        self.live_page = tk.Frame(self.nbF, bg=T.BG)
        self.nbF.add(self.live_page, text="Simulasi per detik")
        self._build_live(self.live_page)
        self.f_charts = []
        for name, fn in (("Respons 4 gangguan", GP.m3_eight), ("Daya SMR", GP.m3_smr), ("Konvergensi ZOA", GP.m3_conv), ("Indikator", GP.m3_bars)):
            pg = ChartPage(self.nbF, fn)
            self.nbF.add(pg, text="Ringkasan 8 pengujian: " + name)
            self.f_charts.append(pg)
        self.f_tables = {}
        for key, name, note in (("comp", "Tabel indikator", "Indikator kinerja delapan pengujian (4 gangguan x 2 pengendali) dari titik operasi standar."), ("par", "Parameter PID & ZOA", "Gain PID awal = nilai manual (asumsi).")):
            tp = TablePage(self.nbF, note)
            self.nbF.add(tp, text=name)
            self.f_tables[key] = tp
        self.pages += self.f_charts + list(self.f_tables.values())

    def _build_live(self, page):
        top = tk.Frame(page, bg=T.BG)
        top.pack(fill="both", expand=True, pady=(6, 0))
        right = tk.Frame(top, bg=T.BG, width=350)
        right.pack(side="right", fill="y", padx=(8, 0))
        right.pack_propagate(False)
        left = tk.Frame(top, bg=T.BG)
        left.pack(side="left", fill="both", expand=True)
        names = [("Hanya droop", T.SUBTLE), ("PID konvensional", T.ORANGE), ("ZOA-PID", T.BLUE)]
        self.meter = T.FreqMeter(left, names, band=self.cfg["frequency"]["settling_band_hz"])
        self.meter.pack(fill="x")
        self.g_dist = T.LineGraph(left, "Gangguan neto (beban - angin)", "kW", [("Gangguan neto", T.AMBER, "area")], height=90, decimals=0, hline=0.0)
        self.g_dist.pack(side="bottom", fill="x", pady=(6, 0))
        self.g_smr = T.LineGraph(left, "Daya SMR (absolut)  -  batas min/maks = asumsi", "kW", [("PID konvensional", T.ORANGE), ("ZOA-PID", T.BLUE)], height=150, decimals=0)
        self.g_smr.pack(side="bottom", fill="x", pady=(6, 0))
        self.g_freq = T.LineGraph(left, "Frekuensi sistem", "Hz", names, height=250, decimals=2, hline=50.0, band=(49.95, 50.05))
        self.g_freq.pack(side="top", fill="both", expand=True, pady=(6, 0))
        c0 = T.Card(right, "Kondisi awal (sebelum gangguan)", T.TEAL, pad=8)
        c0.pack(fill="x", pady=(0, 6))
        self.var_start = tk.StringVar(value="jam")
        for txt, val in (("Ikuti jam simulasi", "jam"), ("Titik standar (SMR di tengah rentang)", "standar")):
            rb = tk.Radiobutton(c0.body, text=txt, variable=self.var_start, value=val, command=self._rebuild_live, bg=T.CARD, fg=T.TEXT, selectcolor=T.CARD2,
                                activebackground=T.CARD, activeforeground=T.TEXT, font=T.F(9), anchor="w", highlightthickness=0)
            rb.pack(fill="x")
        self.start_info = tk.Label(c0.body, text="", bg=T.CARD, fg=T.MUTED, font=T.F(8), anchor="w", justify="left", wraplength=320)
        self.start_info.pack(fill="x", pady=(3, 0))
        c1 = T.Card(right, "Pilih gangguan (terjadi pada detik ke-5)", T.AMBER, pad=8)
        c1.pack(fill="x", pady=(0, 6))
        grid = tk.Frame(c1.body, bg=T.CARD)
        grid.pack(fill="x")
        self.scen_btns = []
        for i, lab in enumerate(("G1  Beban naik", "G2  Beban turun", "G3  Angin turun", "G4  Angin naik")):
            b = T.FlatButton(grid, lab, lambda k=i: self.run_scenario(k), bg=T.CARD2, padx=6, pady=8, font=T.F(9, "bold"))
            b.grid(row=i // 2, column=i % 2, sticky="nsew", padx=2, pady=2)
            grid.grid_columnconfigure(i % 2, weight=1, uniform="g")
            self.scen_btns.append(b)
        self.scen_info = tk.Label(c1.body, text="", bg=T.CARD, fg=T.AMBER, font=T.F(8), anchor="w", justify="left", wraplength=320)
        self.scen_info.pack(fill="x", pady=(4, 0))
        row = tk.Frame(c1.body, bg=T.CARD)
        row.pack(fill="x", pady=(6, 0))
        tk.Label(row, text="Tambah gangguan manual (kW):", bg=T.CARD, fg=T.MUTED, font=T.F(8)).pack(side="left")
        self.var_manual = tk.StringVar(value="20")
        tk.Entry(row, textvariable=self.var_manual, width=6, bg=T.CARD2, fg=T.TEXT, insertbackground=T.TEAL, relief="flat", justify="right", font=T.F(9)).pack(side="right", ipady=2)
        mg = tk.Frame(c1.body, bg=T.CARD)
        mg.pack(fill="x", pady=(3, 0))
        for i, (lab, key) in enumerate((("Beban +", "load_up"), ("Beban -", "load_dn"), ("Angin -", "wind_dn"), ("Angin +", "wind_up"))):
            T.FlatButton(mg, lab, lambda k=key: self.live_disturb(k), bg=T.CARD2, padx=4, pady=4, font=T.F(8, "bold")).grid(row=0, column=i, sticky="nsew", padx=1)
            mg.grid_columnconfigure(i, weight=1, uniform="m")
        self.live_cards = {}
        for nm, col in (("PID konvensional", T.ORANGE), ("ZOA-PID", T.BLUE), ("Hanya droop", T.SUBTLE)):
            c = T.Card(right, nm, col if col != T.SUBTLE else T.MUTED, pad=6)
            c.pack(fill="x", pady=(0, 4))
            rw = tk.Frame(c.body, bg=T.CARD)
            rw.pack(fill="x")
            lab = tk.Label(rw, text="50,000", bg=T.CARD, fg=T.TEXT, font=T.F(18, "bold"))
            lab.pack(side="left")
            tk.Label(rw, text="Hz", bg=T.CARD, fg=col, font=T.F(10, "bold")).pack(side="left", padx=(4, 0), pady=(8, 0))
            chip = T.Chip(rw, "NORMAL", T.GREEN)
            chip.pack(side="right")
            info = tk.Label(c.body, text="-", bg=T.CARD, fg=T.MUTED, font=T.F(8), anchor="w", justify="left")
            info.pack(fill="x")
            self.live_cards[nm] = (lab, chip, info)
        bar = tk.Frame(page, bg=T.PANEL, highlightbackground=T.BORDER, highlightthickness=1)
        bar.pack(fill="x", pady=6)
        self.btn_live = T.FlatButton(bar, "\u25B6  Mulai", self.live_toggle, accent=True, padx=16)
        self.btn_live.pack(side="left", padx=(10, 6), pady=8)
        T.FlatButton(bar, "\u23EE  Reset", self.live_reset).pack(side="left", padx=4)
        tk.Label(bar, text="Kecepatan", bg=T.PANEL, fg=T.MUTED, font=T.F(9)).pack(side="left", padx=(14, 4))
        self.var_live_speed = tk.StringVar(value=LIVE_SPEEDS[2][0])
        cb = ttk.Combobox(bar, textvariable=self.var_live_speed, values=[s[0] for s in LIVE_SPEEDS], state="readonly", width=16)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self._on_live_speed())
        self.var_show_droop = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="tampilkan 'hanya droop'", variable=self.var_show_droop, command=self._on_show_droop).pack(side="left", padx=14)
        self.live_clock = tk.Label(bar, text="t = 0,0 s", bg=T.PANEL, fg=T.TEAL, font=T.F(11, "bold"))
        self.live_clock.pack(side="right", padx=14)
        tk.Label(bar, text="Model akademik; H, D, T, droop, rentang SMR = asumsi. Ringkasan 8 pengujian dari titik standar.", bg=T.PANEL, fg=T.SUBTLE, font=T.F(8)).pack(side="right", padx=8)

    # ------------------------------------------------------------------ Hasil (opsional)
    def _build_out(self):
        t = self.tab_out
        tk.Label(t, text="Hasil (opsional)", bg=T.BG, fg=T.TEXT, font=T.F(14, "bold")).pack(anchor="w", padx=8, pady=(10, 4))
        tk.Label(t, text="Simulasi tidak memerlukan berkas apa pun. Tombol di bawah hanya jika kamu ingin menyimpan hasilnya.", bg=T.BG, fg=T.MUTED, font=T.F(9)).pack(anchor="w", padx=8)
        row = tk.Frame(t, bg=T.BG)
        row.pack(fill="x", padx=8, pady=10)
        b = T.FlatButton(row, "Buat Excel (opsional)", self.make_excel)
        b.pack(side="left", padx=(0, 8))
        self.run_buttons.append(b)
        b = T.FlatButton(row, "Ekspor neraca per jam PLTB + SMR (CSV)", self.export_hybrid_csv)
        b.pack(side="left", padx=(0, 8))
        self.run_buttons.append(b)
        T.FlatButton(row, "Buka folder CSV", lambda: self.open_path(C.output_dirs(self.cfg)["csv"]), bg=T.CARD2).pack(side="left", padx=(8, 8))
        T.FlatButton(row, "Buka folder hasil", lambda: self.open_path(C.output_dirs(self.cfg)["base"]), bg=T.CARD2).pack(side="left")
        self.out_files = tk.Label(t, text="", bg=T.BG, fg=T.MUTED, font=T.F(9), anchor="w", justify="left")
        self.out_files.pack(fill="x", padx=10)
        logc = T.Card(t, "Log proses", T.BLUE, pad=6)
        logc.pack(fill="both", expand=True, padx=8, pady=8)
        self.log_text = tk.Text(logc.body, bg=T.PANEL, fg=T.TEXT, insertbackground=T.TEAL, relief="flat", font=T.M(9), wrap="word", height=10)
        sb = ttk.Scrollbar(logc.body, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=sb.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

    # ------------------------------------------------------------------ pekerja latar belakang
    def log(self, msg):
        self.log_text.insert("end", msg if msg.endswith("\n") else msg + "\n")
        try:
            if int(self.log_text.index("end-1c").split(".")[0]) > 4000:
                self.log_text.delete("1.0", "1000.0")
        except Exception:
            pass
        self.log_text.see("end")

    def set_busy(self, flag, text=None):
        self.busy = flag
        for b in self.run_buttons:
            b.set_enabled(not flag)
        self.chip_state.set("BEKERJA" if flag else "SIAP", T.AMBER if flag else T.GREEN)
        if flag:
            self.progress.configure(mode="indeterminate")
            self.progress.start(12)
        else:
            self.progress.stop()
            self.progress.configure(mode="determinate")
            self.progress["value"] = 0
        if text:
            self.status_var.set(text)

    def run_job(self, name, fn, on_done):
        if self.busy:
            messagebox.showinfo(APP_TITLE, "Masih ada proses yang berjalan. Tunggu sampai selesai.")
            return
        self.set_busy(True, name + " ...")
        self.log(f"\n>>> {name}")

        def target():
            try:
                with contextlib.redirect_stdout(QueueWriter(self.q)):
                    res = fn()
                self.q.put(("done", on_done, res, None))
            except Exception as exc:
                self.q.put(("done", on_done, None, traceback.format_exc() + "\n" + str(exc)))

        threading.Thread(target=target, daemon=True).start()

    def progress_cb(self, *a):
        self.q.put(("progress", a))

    def _poll(self):
        try:
            while True:
                item = self.q.get_nowait()
                kind = item[0]
                if kind == "log":
                    self.log(item[1].rstrip("\n"))
                    last = item[1].strip().splitlines()[-1] if item[1].strip() else ""
                    if last:
                        self.status_var.set(last[:140])
                elif kind == "progress":
                    stage, k, n, it, tt, bf, bx = item[1]
                    if stage == "zoa":
                        self.progress.stop()
                        self.progress.configure(mode="determinate")
                        self.progress["value"] = 100.0 * ((k - 1) + it / max(tt, 1)) / max(n, 1)
                        self.status_var.set(f"Optimasi ZOA: run {k}/{n}, iterasi {it}/{tt}, ITAE terbaik = {bf:.4f}")
                    else:
                        self.status_var.set("Validasi ZOA terhadap pencarian acak ...")
                elif kind == "done":
                    _, cb, res, err = item
                    self.set_busy(False)
                    if err:
                        self.log("GALAT:\n" + err)
                        self.status_var.set("Terjadi galat. Rincian ada di log (tab Hasil).")
                        messagebox.showerror(APP_TITLE, "Terjadi galat:\n\n" + err.strip().splitlines()[-1] + "\n\n(Rincian lengkap ada di log pada tab Hasil.)")
                    else:
                        try:
                            cb(res)
                        except Exception:
                            self.log("GALAT saat menampilkan hasil:\n" + traceback.format_exc())
                            messagebox.showerror(APP_TITLE, "Galat saat menampilkan hasil. Lihat log di tab Hasil.")
        except queue.Empty:
            pass
        self.after(60, self._poll)

    # ------------------------------------------------------------------ alur perhitungan
    def startup(self):
        cfg = copy.deepcopy(self.cfg)

        def job():
            self.wind = C.load_wind_data(cfg)
            r1 = M1.run(cfg, self.wind)
            r2 = M2.run(cfg)
            return r1, r2

        self.run_job("Memuat data NASA POWER dan menghitung energi dan beban", job, self._done_m12)

    def _done_m12(self, res):
        self._apply_m1(res[0])
        self._apply_m2(res[1])
        self._apply_m3(self._quick(), official=False)
        self.chip_state.set("SIAP", T.GREEN)
        self.status_var.set("Siap. Tekan 'Putar' di tab Simulasi, atau buka tab Frekuensi untuk menguji gangguan.")

    def _quick(self):
        return M3.quick_eval(self.cfg, self.r2["op"], self.zoa_gains)

    def _changed_groups(self, new_cfg):
        g = set()
        for sec, label, path, unit, typ, rng, grp in PARAMS:
            if get_path(self.cfg, path) != get_path(new_cfg, path):
                g.add(grp)
        return g

    def apply_and_run(self):
        try:
            new_cfg = self.read_params()
        except ValueError as exc:
            messagebox.showerror(APP_TITLE, str(exc))
            return
        groups = self._changed_groups(new_cfg)
        if not groups:
            self.status_var.set("Tidak ada parameter yang berubah.")
            return
        self.cfg = new_cfg
        cfg = copy.deepcopy(self.cfg)
        do_m12 = "m12" in groups

        def job():
            r1 = r2 = None
            if do_m12:
                if self.wind is None:
                    self.wind = C.load_wind_data(cfg)
                r1 = M1.run(cfg, self.wind)
                r2 = M2.run(cfg)
            # perubahan parameter model memengaruhi titik operasi/besar gangguan -> gain ZOA dioptimasi ulang
            r3 = M3.run(cfg, self.progress_cb)
            return r1, r2, r3

        def done(res):
            if res[0] is not None:
                self._apply_m1(res[0])
                self._apply_m2(res[1])
            self._apply_m3(res[2], official=True)
            self.chip_state.set("SIAP", T.GREEN)

        self.run_job("Menghitung ulang (" + ("energi, beban, " if do_m12 else "") + "optimasi ZOA)", job, done)

    def run_zoa(self):
        if self.r2 is None:
            return
        try:
            self.cfg = self.read_params()
        except ValueError as exc:
            messagebox.showerror(APP_TITLE, str(exc))
            return
        cfg = copy.deepcopy(self.cfg)
        self.run_job("Optimasi ZOA (3 run, sekitar 1 menit)", lambda: M3.run(cfg, self.progress_cb), lambda r: self._apply_m3(r, official=True))

    def reset_params(self):
        self.cfg = copy.deepcopy(self.base_cfg)
        for path, var in self.param_vars.items():
            var.set(self._fmt_param(get_path(self.cfg, path)))
        self.status_var.set("Parameter dikembalikan ke nilai bawaan. Klik 'Terapkan & hitung' untuk menghitung ulang.")

    def read_params(self):
        cfg = copy.deepcopy(self.cfg)
        for sec, label, path, unit, typ, (lo, hi), grp in PARAMS:
            raw = self.param_vars[path].get().strip().replace(",", ".")
            try:
                val = typ(float(raw)) if typ is int else float(raw)
            except ValueError:
                raise ValueError(f"Nilai '{label}' tidak valid: '{raw}'.")
            if not (lo <= val <= hi):
                raise ValueError(f"'{label}' harus di antara {lo} dan {hi} (nilai: {val}).")
            set_path(cfg, path, val)
        t = cfg["turbine"]
        if not (0 < t["cut_in_ms"] < t["rated_speed_ms"] < t["cut_out_ms"]):
            raise ValueError("Harus berlaku: cut-in < rated speed < cut-out.")
        if cfg["load"]["peak_kw"] <= cfg["load"]["mean_kw"]:
            raise ValueError("Beban puncak harus lebih besar daripada beban rata-rata.")
        s = cfg["frequency"]["smr"]
        if not (s["min_kw"] < s["op_kw"] < s["max_kw"]):
            raise ValueError("Harus berlaku: SMR minimum < titik operasi standar < SMR maksimum.")
        cfg["frequency"]["s_base_kw"] = cfg["load"]["peak_kw"]  # basis daya per-unit = beban puncak jurnal
        s["rated_kw"] = s["max_kw"]
        return cfg

    # ------------------------------------------------------------------ penerapan hasil ke tampilan
    def _apply_m1(self, r1):
        self.r1 = r1
        for pg in self.e_charts:
            pg.set_payload(self.cfg, r1)
        tb = self.e_tables
        keep = ["Skenario", "Tinggi_hub_m", "Permukaan", "Kecepatan_angin_rata2_m_s", "Daya_rata2_kW", "Daya_maks_kW", "Energi_tahunan_rata2_MWh", "Capacity_factor_persen",
                "Jam_di_bawah_cut_in_persen", "Jam_daya_nominal_persen", "Jam_cut_out_persen"]
        tb["scen"].set_df(r1["df_scen"][keep], 3)
        if r1["df_28"] is not None and not r1["df_28"].empty:
            tb["d28"].set_df(r1["df_28"], 3)
        tb["year"].set_df(r1["df_yearly"].reset_index(), 2)
        tb["check"].set_df(pd.DataFrame(r1["checks"]), 2)
        row = r1["df_scen"].set_index("Skenario").loc[MAIN]
        self.kpis["cf"].set(fmt(row["Capacity_factor_persen"], 2), "69 m, vegtype_7, EWT DW61")
        self.kpis["energy"].set(fmt(row["Energi_tahunan_rata2_MWh"], 0))
        self.month_vmax = max(float(r1["monthly"][MAIN].max()) / 1e3 * 1.1, 10.0)
        self.home_info.configure(text=f"Dataset: {len(r1['index']):,} jam per kombinasi, {r1['index'][0]:%Y-%m-%d} s.d. {r1['index'][-1]:%Y-%m-%d} (UTC). Seluruh pemeriksaan data lolos.".replace(",", "."))
        self._refresh_visible()

    def _apply_m2(self, r2):
        self.r2 = r2
        for pg in self.l_charts:
            pg.set_payload(self.cfg, r2)
        tb = self.l_tables
        tb["eval"].set_df(r2["df_eval"], 2)
        tb["ramp"].set_df(r2["df_ramp"], 1)
        tb["notes"].set_df(pd.DataFrame(r2["notes"]), 2)
        smr = self.cfg["frequency"]["smr"]
        self.hyb_summary = HY.summary(r2["P"][MAIN], r2["profile"], smr["min_kw"], smr["max_kw"])
        s = self.hyb_summary
        rows = [("Jam terlayani penuh (tanpa defisit)", s["jam_terlayani_penuh_persen"], "%"), ("Jam defisit", s["jam_defisit_persen"], "%"), ("Jam surplus", s["jam_surplus_persen"], "%"),
                ("Energi beban terlayani", s["beban_terlayani_persen"], "%"), ("Jam beban tinggi (persentil-95) terlayani penuh", s["jam_beban_tinggi_terlayani_persen"], "%"),
                ("Energi beban", s["energi_beban_MWh_per_tahun"], "MWh/tahun"), ("Energi PLTB (bruto)", s["energi_PLTB_MWh_per_tahun"], "MWh/tahun"),
                ("Energi SMR", s["energi_SMR_MWh_per_tahun"], "MWh/tahun"), ("Energi surplus", s["energi_surplus_MWh_per_tahun"], "MWh/tahun"),
                ("Energi defisit", s["energi_defisit_MWh_per_tahun"], "MWh/tahun"), ("SMR di batas bawah", s["smr_di_batas_bawah_persen"], "% jam"),
                ("SMR di batas atas", s["smr_di_batas_atas_persen"], "% jam"), ("Defisit maksimum", s["defisit_maks_kW"], "kW"), ("Surplus maksimum", s["surplus_maks_kW"], "kW")]
        self.sum_table.show(pd.DataFrame(rows, columns=["Indikator", "Nilai", "Satuan"]), 2)
        self.kpis["served"].set(fmt(s["beban_terlayani_persen"], 1))
        self.kpis["surplus"].set(fmt(s["jam_surplus_persen"], 1))
        self.kpis["peakserved"].set(fmt(s["jam_beban_tinggi_terlayani_persen"], 1))
        self.plant.smr_min, self.plant.smr_max = smr["min_kw"], smr["max_kw"]
        self._build_playback()
        self._take_snapshot()
        self._rebuild_live()
        self._refresh_visible()

    def _apply_m3(self, r3, official=False):
        self.r3 = r3
        self.r3_official = official
        if r3.get("zoa") is not None:
            self.zoa_gains = tuple(float(x) for x in r3["zoa"]["best"])
        for pg in self.f_charts:
            pg.set_payload(self.cfg, r3)
        cols = ["Pengendali", "Gangguan", "Besar_gangguan_kW", "Deviasi_maks_Hz", "Overshoot_Hz", "Undershoot_Hz", "Settling_time_s", "ITAE", "IAE", "ISE", "Dalam_batas_output_SMR"]
        self.f_tables["comp"].set_df(r3["comp"][cols], 4)
        self.f_tables["par"].set_df(r3["params"], 4)
        c = r3["comp"]
        a = c[c.Pengendali == "PID konvensional"]["ITAE"].sum()
        b = c[c.Pengendali == "ZOA-PID"]["ITAE"].sum()
        self.kpis["itae"].set(f"{fmt(b, 2)} vs {fmt(a, 2)}", "ZOA-PID vs PID konvensional" + ("" if official else " (gain ZOA tersimpan)"))
        self._rebuild_live()
        self._refresh_visible()

    def _show_outputs(self, msg=""):
        d = C.output_dirs(self.cfg)
        lines = []
        for p in [d["excel"] / R.EXCEL_NAME, d["csv"] / "neraca_pltb_smr_per_jam.csv"]:
            if p.exists():
                lines.append(f"{p.name}   ({p.stat().st_size / 1e6:.1f} MB)   {p}")
        self.out_files.configure(text="\n".join(lines))
        self.status_var.set(msg or "Selesai.")

    def make_excel(self):
        cfg = copy.deepcopy(self.cfg)
        self.run_job("Membuat file Excel (opsional)", lambda: R.build_excel(cfg), lambda r: self._show_outputs("Excel selesai."))

    def export_hybrid_csv(self):
        if self.r2 is None:
            return
        cfg = copy.deepcopy(self.cfg)
        idx, P, L = self.r2["idx"], self.r2["P"][MAIN], self.r2["profile"]
        smr = cfg["frequency"]["smr"]

        def job():
            df = HY.hourly_frame(idx, P, L, smr["min_kw"], smr["max_kw"])
            path = C.output_dirs(cfg)["csv"] / "neraca_pltb_smr_per_jam.csv"
            df.to_csv(path, index=False, float_format="%.4f")
            print(f"Tersimpan: {path}")
            return path

        self.run_job("Mengekspor neraca per jam (CSV)", job, lambda r: self._show_outputs("CSV neraca per jam tersimpan."))

    def open_path(self, path):
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(path))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except Exception as exc:
            messagebox.showerror(APP_TITLE, f"Tidak dapat membuka folder: {exc}")

    # ------------------------------------------------------------------ pergantian tab
    def _current_tabs(self):
        try:
            outer = self.nb.nametowidget(self.nb.select())
        except Exception:
            return None, None
        inner = {self.tab_energy: self.nbE, self.tab_load: self.nbL, self.tab_freq: self.nbF}.get(outer)
        sub = None
        if inner is not None:
            try:
                sub = inner.nametowidget(inner.select())
            except Exception:
                sub = None
        return outer, sub

    def _refresh_visible(self):
        outer, sub = self._current_tabs()
        if sub is not None and hasattr(sub, "ensure"):
            sub.ensure()

    def _on_tab_changed(self):
        outer, sub = self._current_tabs()
        if outer is self.tab_freq:
            if not self._freq_entered and self.pb is not None:
                self._freq_entered = True
                if self.pb.playing:
                    self.pb.playing = False
                    self.btn_play.set_text("\u25B6  Putar")
                self._take_snapshot()
                self._rebuild_live()
        else:
            self._freq_entered = False
            if self.live_running:
                self.live_running = False
                self.btn_live.set_text("\u25B6  Mulai")
        self._refresh_visible()
        if self.pb is not None and outer is not self.tab_freq:
            self._sync_all(0.0)

    # ------------------------------------------------------------------ waktu simulasi (Simulasi)
    def _build_playback(self):
        if self.r1 is None or self.r2 is None:
            return
        smr = self.cfg["frequency"]["smr"]
        old_pos = self.pb.pos if self.pb else None
        playing = self.pb.playing if self.pb else False
        pb = GA.Playback(self.r1["index"], self.r1["scen"][MAIN]["v"], self.r2["profile"], self.cfg["turbine"], self.cfg["data"]["utc_offset_hours"],
                         smr_min=smr["min_kw"], smr_max=smr["max_kw"])
        pb.speed = float(self._speed_value())
        if old_pos is not None:
            pb.pos = old_pos
            pb.start_pos = old_pos
        elif self._valid_date(self.var_jump.get()):
            pb.seek_date(pd.Timestamp(self.var_jump.get().strip()))
        pb.playing = playing
        self.pb = pb
        self.scene.set_geometry(69, self.cfg["turbine"]["rotor_diameter_m"])
        tb = self.cfg["turbine"]
        self.gauge_p.vmax = tb["rated_kw"] * tb.get("units", 1)
        self._sync_all(0.0)

    @staticmethod
    def _valid_date(s):
        try:
            pd.Timestamp(s.strip())
            return True
        except Exception:
            return False

    def _speed_value(self):
        for label, v in SPEEDS:
            if label == self.var_speed.get():
                return v
        return 24

    def _on_speed(self):
        if self.pb:
            self.pb.speed = float(self._speed_value())

    def anim_toggle(self):
        if not self.pb:
            messagebox.showinfo(APP_TITLE, "Data belum siap. Tunggu perhitungan selesai.")
            return
        self.pb.playing = not self.pb.playing
        self.btn_play.set_text("\u23F8  Jeda" if self.pb.playing else "\u25B6  Putar")

    def anim_restart(self):
        if self.pb:
            self.pb.seek_fraction(0.0)
            self._sync_all(0.0)

    def anim_jump(self):
        if not self.pb:
            return
        if not self._valid_date(self.var_jump.get()):
            messagebox.showerror(APP_TITLE, "Format tanggal harus YYYY-MM-DD, mis. 2024-07-01.")
            return
        self.pb.seek_date(pd.Timestamp(self.var_jump.get().strip()))
        self._sync_all(0.0)

    def _on_slider(self, val):
        if self._scale_guard or not self.pb:
            return
        self.pb.seek_fraction(float(val) / 1000.0)
        self._sync_all(0.0)

    def _sync_all(self, dt):
        """Perbarui tampilan tab yang sedang terlihat dari keadaan waktu simulasi."""
        if self.pb is None:
            return
        st = self.pb.state()
        self._update_clock(st)
        outer, sub = self._current_tabs()
        if outer is self.tab_sim:
            self._frame_sim(st, dt)
        elif outer is self.tab_energy and sub is self.nbE.nametowidget(self.nbE.tabs()[0]):
            self._frame_energy(st)
        elif outer is self.tab_load and sub is self.nbL.nametowidget(self.nbL.tabs()[0]):
            self._frame_load(st)

    def _update_clock(self, st):
        txt = f"{st['ts_local']:%d %b %Y  %H:%M} WITA" + ("   \u25B6" if self.pb and self.pb.playing else "   \u23F8")
        if txt != self._clock_text:
            self._clock_text = txt
            self.clock_lab.configure(text="Waktu simulasi: " + txt)

    def _win_hours(self):
        return min(max(self.pb.speed * 12.0, 36.0), 24.0 * 120)

    @staticmethod
    def _xscale(hours):
        return ("jam", 1.0) if hours <= 72 else ("hari", 24.0)

    def _frame_sim(self, st, dt):
        pb = self.pb
        self.scene.render(st, pb.angle, dt)
        mode_col = {"stop": T.MUTED, "run": T.GREEN, "rated": T.AMBER, "cutout": T.RED}[st["mode"]]
        self.gauge_v.set(st["v"], T.BLUE)
        self.gauge_p.set(st["p"], mode_col)
        self.stat["load"].configure(text=fmt(st["load"], 0))
        self.stat["smr"].configure(text=fmt(st["smr"], 0))
        self.stat["dP"].configure(text=("+" if st["dP"] >= 0.5 else "") + fmt(st["dP"], 0), fg=T.AMBER if st["dP"] > 0.5 else (T.RED if st["dP"] < -0.5 else T.GREEN))
        self.stat["ramp"].configure(text=("+" if st["ramp"] >= 0 else "") + fmt(st["ramp"], 0))
        self.plant.render(st, dt)
        if self._frame % 3 == 0:
            for k, lab in self.energy_lab.items():
                val = st[k]
                lab.configure(text=(fmt(val / 1000.0, 2) + " MWh") if val >= 10000 else (fmt(val, 0) + " kWh"))
            hours = self._win_hours()
            unit, div = self._xscale(hours)
            w = pb.window(hours)
            xs = [x / div for x in w["x"]]
            self.graph_wind.set_data("Kecepatan angin", xs, w["v"])
            self.graph_wind.vlines = [(0.0, T.AMBER, "sekarang")]
            self.graph_wind.unit = f"m/s   |   x: {unit} terhadap sekarang"
            self.graph_wind.redraw()
            self.graph_pow.set_data("PLTB", xs, w["p"])
            self.graph_pow.set_data("SMR", xs, w["smr"])
            self.graph_pow.set_data("Beban sintetis", xs, w["load"])
            self.graph_pow.vlines = [(0.0, T.AMBER, "")]
            self.graph_pow.unit = f"kW   |   x: {unit}"
            self.graph_pow.redraw()
        self._scale_guard = True
        self.slider.set(int(st["frac_pos"] * 1000))
        self._scale_guard = False

    def _frame_energy(self, st):
        if self._frame % 3 != 0 and self.pb.playing:
            return
        pb = self.pb
        hours_elapsed = max(pb.pos - pb.start_pos, 1e-6)
        self.e_stat["v"].configure(text=fmt(st["v"], 1))
        self.e_stat["p"].configure(text=fmt(st["p"], 0))
        self.e_stat["cf"].configure(text=fmt(100.0 * st["e_pltb"] / (pb.rated * hours_elapsed), 1) if hours_elapsed > 1 else "-")
        e = st["e_pltb"]
        self.e_stat["e"].configure(text=(fmt(e / 1000.0, 2) + " MWh") if e >= 10000 else (fmt(e, 0) + " kWh"))
        self.e_stat["mode"].configure(text={"stop": "Berhenti", "run": "Beroperasi", "rated": "Daya nominal", "cutout": "Cut-out"}[st["mode"]])
        hours = self._win_hours()
        unit, div = self._xscale(hours)
        w = pb.window(hours)
        xs = [x / div for x in w["x"]]
        self.ge_wind.set_data("Kecepatan angin", xs, w["v"])
        self.ge_wind.vlines = [(0.0, T.AMBER, "sekarang")]
        self.ge_wind.redraw()
        self.ge_pow.set_data("PLTB", xs, w["p"])
        self.ge_pow.vlines = [(0.0, T.AMBER, "")]
        self.ge_pow.unit = f"kW   |   x: {unit} terhadap sekarang"
        self.ge_pow.redraw()
        vals, cur = pb.monthly_energy(st["ts_utc"].year)
        self.ge_bar.set_values(vals, cur, vmax=self.month_vmax, note=f"tahun {st['ts_utc'].year}  |  total sejauh ini {fmt(sum(vals), 1)} MWh")
        self.ge_bar.redraw()

    def _frame_load(self, st):
        if self._frame % 3 != 0 and self.pb.playing:
            return
        pb = self.pb
        self.l_stat["load"].configure(text=fmt(st["load"], 0))
        self.l_stat["p"].configure(text=fmt(st["p"], 0))
        self.l_stat["smr"].configure(text=fmt(st["smr"], 0))
        if st["surplus"] > 0.5:
            self.l_stat["neraca"].configure(text="Surplus " + fmt(st["surplus"], 0), fg=T.AMBER)
        elif st["deficit"] > 0.5:
            self.l_stat["neraca"].configure(text="Defisit " + fmt(st["deficit"], 0), fg=T.RED)
        else:
            self.l_stat["neraca"].configure(text="Seimbang", fg=T.GREEN)
        self.l_stat["direct"].configure(text=fmt(100.0 * st["direct"] / st["load"], 0) if st["load"] > 0 else "-")
        el = st["e_load"]
        self.l_stat["served"].configure(text=fmt(100.0 * (1.0 - st["e_def"] / el), 1) if el > 1 else "-")
        hours = self._win_hours()
        unit, div = self._xscale(hours)
        w = pb.window(hours)
        xs = [x / div for x in w["x"]]
        for name, key in (("PLTB", "p"), ("SMR", "smr"), ("Pasokan total", "supply"), ("Beban sintetis", "load")):
            self.gl_pow.set_data(name, xs, w[key])
        self.gl_pow.vlines = [(0.0, T.AMBER, "sekarang")]
        self.gl_pow.unit = f"kW   |   x: {unit} terhadap sekarang"
        self.gl_pow.redraw()
        self.gl_sd.set_data("Surplus", xs, w["surplus"])
        self.gl_sd.set_data("Defisit", xs, w["deficit"])
        self.gl_sd.vlines = [(0.0, T.AMBER, "")]
        self.gl_sd.redraw()
        self.gl_ramp.set_data("PLTB", xs, w["ramp_p"])
        self.gl_ramp.set_data("Beban", xs, w["ramp_l"])
        self.gl_ramp.vlines = [(0.0, T.AMBER, "")]
        self.gl_ramp.redraw()

    # ------------------------------------------------------------------ simulasi frekuensi per detik
    def _take_snapshot(self):
        """Simpan kondisi (PLTB, beban) pada jam simulasi sekarang sebagai kandidat titik awal simulasi frekuensi."""
        if self.pb is None:
            return
        st = self.pb.state()
        self.freq_snapshot = (st["p"], st["load"], f"{st['ts_local']:%d %b %Y %H:%M} WITA")

    def _current_point(self):
        """Titik operasi awal: dari jam simulasi bila SMR dapat menutup selisihnya, bila tidak titik standar."""
        std = M3.standard_operating_point(self.cfg, self.r2["op"])
        smr = self.cfg["frequency"]["smr"]
        if self.var_start.get() == "jam" and self.freq_snapshot is not None:
            p, load, lbl = self.freq_snapshot
            pt, ok = M3.hour_operating_point(self.cfg, p, load)
            if ok:
                return pt, (f"Jam simulasi {lbl}: beban {fmt(load, 0)} kW, PLTB {fmt(p, 0)} kW, SMR {fmt(pt['smr0_kw'], 0)} kW "
                            f"(di dalam rentang {fmt(smr['min_kw'], 0)}-{fmt(smr['max_kw'], 0)} kW).")
            return std, (f"Jam simulasi {lbl}: beban {fmt(load, 0)} kW - PLTB {fmt(p, 0)} kW = {fmt(load - p, 0)} kW berada di luar rentang SMR "
                         f"{fmt(smr['min_kw'], 0)}-{fmt(smr['max_kw'], 0)} kW, jadi SMR tidak punya ruang mengatur. Dipakai titik standar: beban {fmt(std['L0_kw'], 0)} kW, "
                         f"PLTB {fmt(std['Pw0_kw'], 0)} kW, SMR {fmt(std['smr0_kw'], 0)} kW.")
        return std, f"Titik standar: beban {fmt(std['L0_kw'], 0)} kW, PLTB {fmt(std['Pw0_kw'], 0)} kW, SMR {fmt(std['smr0_kw'], 0)} kW."

    def _rebuild_live(self):
        if self.r2 is None:
            return
        try:
            point, text = self._current_point()
            sysp = M3.system_params(self.cfg, self.r2["op"], point)
            dists = M3.disturbances(self.cfg, self.r2["op"], sysp["base_kw"], sysp["Pw0_pu"] * sysp["base_kw"])
        except Exception as exc:
            self.log(f"Simulasi frekuensi belum dapat disiapkan: {exc}")
            self.live = None
            return
        F = self.cfg["frequency"]
        pid = (F["pid_conventional"]["Kp"], F["pid_conventional"]["Ki"], F["pid_conventional"]["Kd"])
        self.live_sysp, self.live_dists = sysp, dists
        self.live = M3.FreqLive(sysp, {"Hanya droop": (0.0, 0.0, 0.0), "PID konvensional": pid, "ZOA-PID": tuple(self.zoa_gains)})
        self.live_dPL = self.live_dPw = 0.0
        self.live_acc = 0.0
        self.sched = None
        self.live_running = False
        self.btn_live.set_text("\u25B6  Mulai")
        self.start_info.configure(text=text)
        self.scen_info.configure(text=f"Gain ZOA: Kp={self.zoa_gains[0]:.2f}, Ki={self.zoa_gains[1]:.2f}, Kd={self.zoa_gains[2]:.2f}. Pilih G1-G4 untuk memulai.")
        self._live_redraw()

    def _feasibility_text(self, dPL, dPw):
        sp = self.live_sysp
        need = (dPL - dPw) * sp["base_kw"]
        lo, hi = sp["dpm_lo"] * sp["base_kw"], sp["dpm_hi"] * sp["base_kw"]
        if lo - 1e-9 <= need <= hi + 1e-9:
            return f"Kebutuhan perubahan daya SMR {need:+.1f} kW (batas {lo:+.0f} s.d. {hi:+.0f} kW): masih dalam kapasitas SMR."
        return (f"PERINGATAN: kebutuhan perubahan daya SMR {need:+.1f} kW melebihi batas ({lo:+.0f} s.d. {hi:+.0f} kW). "
                "Frekuensi tidak dapat kembali ke 50 Hz karena SMR sudah mentok.")

    def run_scenario(self, k):
        if self.r2 is None:
            messagebox.showinfo(APP_TITLE, "Tunggu perhitungan selesai.")
            return
        self._rebuild_live()
        if self.live is None:
            return
        d = self.live_dists[k]
        self.sched = {"t": self.live_sysp["t_d"], "dPL": d["dPL"], "dPw": d["dPw"], "label": d["nama"].split()[0], "applied": False, "t_end": self.live_sysp["t_end"]}
        self.scen_info.configure(text=f"{d['nama']}: {d['kW']:+.1f} kW pada t = {fmt(self.sched['t'], 0)} s.  " + self._feasibility_text(d["dPL"], d["dPw"]))
        self.live_running = True
        self.btn_live.set_text("\u23F8  Jeda")

    def live_toggle(self):
        if not self.live:
            messagebox.showinfo(APP_TITLE, "Tunggu perhitungan selesai agar titik operasi tersedia.")
            return
        self.live_running = not self.live_running
        self.btn_live.set_text("\u23F8  Jeda" if self.live_running else "\u25B6  Mulai")

    def live_reset(self):
        self._rebuild_live()
        self.scen_info.configure(text="Direset ke kondisi tunak 50 Hz. Pilih G1-G4.")

    def live_disturb(self, key):
        if not self.live:
            return
        try:
            mag = abs(float(self.var_manual.get().replace(",", "."))) / self.live_sysp["base_kw"]
        except ValueError:
            messagebox.showerror(APP_TITLE, "Besar gangguan harus berupa angka (kW).")
            return
        sp = self.live_sysp
        rated_pu = self.cfg["turbine"]["rated_kw"] * self.cfg["turbine"].get("units", 1) / sp["base_kw"]
        dPL, dPw, note = self.live_dPL, self.live_dPw, ""
        if key == "load_up":
            dPL += mag
        elif key == "load_dn":
            dPL -= mag
        elif key == "wind_dn":
            dPw -= mag
        elif key == "wind_up":
            dPw += mag
        if sp["L0_pu"] + dPL < 0:
            dPL, note = -sp["L0_pu"], "Batas fisik: beban tidak bisa negatif. "
        if sp["Pw0_pu"] + dPw < 0:
            dPw, note = -sp["Pw0_pu"], "Batas fisik: daya PLTB tidak bisa di bawah nol. "
        if sp["Pw0_pu"] + dPw > rated_pu:
            dPw, note = rated_pu - sp["Pw0_pu"], "Batas fisik: daya PLTB tidak bisa melebihi daya nominal. "
        self.sched = None  # gangguan manual menggantikan gangguan terjadwal yang belum berlaku
        self.live_dPL, self.live_dPw = dPL, dPw
        self.live.mark_event({"load_up": "Beban+", "load_dn": "Beban-", "wind_dn": "Angin-", "wind_up": "Angin+"}[key])
        self.scen_info.configure(text=note + f"Gangguan neto {(dPL - dPw) * sp['base_kw']:+.1f} kW. " + self._feasibility_text(dPL, dPw))
        if not self.live_running:
            self.live_toggle()

    def _on_live_speed(self):
        for label, v in LIVE_SPEEDS:
            if label == self.var_live_speed.get():
                self.live_speed = v

    def _on_show_droop(self):
        self.g_freq.set_visible("Hanya droop", self.var_show_droop.get())
        self._live_redraw()

    def _live_frame(self, dt_real):
        lv, sp = self.live, self.live_sysp
        if self.live_running:
            self.live_acc += dt_real * self.live_speed / sp["dt"]
            n = int(self.live_acc)
            self.live_acc -= n
            for _ in range(min(n, 4000)):
                sc = self.sched
                if sc is not None and not sc["applied"] and lv.t >= sc["t"] - 1e-12:
                    self.live_dPL, self.live_dPw = sc["dPL"], sc["dPw"]
                    lv.mark_event(sc["label"])
                    sc["applied"] = True
                lv.step(self.live_dPL, self.live_dPw)
                if sc is not None and lv.t >= sc["t_end"] + 0.5 * sp["dt"]:  # satu langkah tambahan agar sampel t = t_end ikut terhitung (sama dengan simulasi resmi)
                    self.live_running = False
                    self.btn_live.set_text("\u25B6  Mulai")
                    self.scen_info.configure(text=self.scen_info.cget("text") + "   Selesai (" + fmt(sc["t_end"], 0) + " s).")
                    self.sched = None
                    break
        if self._frame % 2 == 0:
            self._live_redraw()

    def _live_redraw(self):
        lv, sp = self.live, self.live_sysp
        if lv is None:
            return
        win = float(sp["t_end"])
        x0 = max(0.0, lv.t - win)
        n_pts = int(win / sp["dt"]) + 2
        ts = np.array(lv.hist_t[-n_pts:])
        df = np.array(lv.hist_df[-n_pts:])
        dpm = np.array(lv.hist_dpm[-n_pts:]) * sp["base_kw"]
        xs = ts.tolist()
        for i, nm in enumerate(lv.names):
            self.g_freq.set_data(nm, xs, (sp["f0"] + df[:, i]).tolist())
            if nm != "Hanya droop":
                self.g_smr.set_data(nm, xs, (sp["smr0_kw"] + dpm[:, i]).tolist())
        net_kw = (self.live_dPL - self.live_dPw) * sp["base_kw"]
        t_first = lv.events[0][0] if lv.events else None
        self.g_dist.set_data("Gangguan neto", xs, [0.0 if (t_first is None or t < t_first) else net_kw for t in xs])
        for g in (self.g_freq, self.g_smr, self.g_dist):
            g.x_range = (x0, x0 + win)
            g.vlines = [(t, T.AMBER, lbl) for t, lbl in lv.events]
        self.g_smr.hlines = [(sp["smr_min_kw"], T.RED, "min"), (sp["smr_max_kw"], T.RED, "maks")]
        self.g_smr.fixed_range = (sp["smr_min_kw"] - 15, sp["smr_max_kw"] + 15)
        pts = []
        for i, (nm, col) in enumerate((("Hanya droop", T.SUBTLE), ("PID konvensional", T.ORANGE), ("ZOA-PID", T.BLUE))):
            if nm == "Hanya droop" and not self.var_show_droop.get():
                continue
            if not np.isnan(lv.peak_t[i]) and lv.maxdev[i] > 1e-4:
                pts.append((float(lv.peak_t[i]), sp["f0"] + float(lv.peak_df[i]), col, "turun maks" if lv.peak_df[i] < 0 else "naik maks"))
            if nm != "Hanya droop":
                stt = lv.settling_estimate(i)
                if stt is not None and lv.event_t0 is not None and lv.maxdev[i] > 1e-4:
                    pts.append((lv.event_t0 + stt, sp["f0"], T.GREEN, f"tenang {fmt(stt, 1)} s"))
        self.g_freq.points = pts
        for g in (self.g_freq, self.g_smr, self.g_dist):
            g.redraw()
        self.meter.set({nm: sp["f0"] + float(lv.df[i]) for i, nm in enumerate(lv.names)})
        self.meter.redraw()
        self.live_clock.configure(text=f"t = {fmt(lv.t, 1)} s   |   gangguan neto {net_kw:+.1f} kW")
        for i, nm in enumerate(lv.names):
            lab, chip, info = self.live_cards[nm]
            dev = abs(float(lv.df[i]))
            lab.configure(text=fmt(sp["f0"] + float(lv.df[i]), 3))
            chip.set("NORMAL" if dev <= sp["band"] else ("MENYIMPANG" if dev <= 0.5 else "KRITIS"), T.GREEN if dev <= sp["band"] else (T.AMBER if dev <= 0.5 else T.RED))
            stt = lv.settling_estimate(i)
            info.configure(text=f"dev. maks {fmt(float(lv.maxdev[i]), 3)} Hz | naik {fmt(float(lv.maxpos[i]), 3)} / turun {fmt(float(lv.maxneg[i]), 3)} Hz\n"
                                f"ITAE {fmt(float(lv.itae[i]), 2)} | IAE {fmt(float(lv.iae[i]), 2)} | tenang {'-' if stt is None else fmt(stt, 1) + ' s'}")

    # ------------------------------------------------------------------ pewaktu utama
    def _tick(self):
        now = time.perf_counter()
        dt = min(now - self._last_t, 0.1)
        self._last_t = now
        self._frame += 1
        try:
            outer, _ = self._current_tabs()
            if self.pb is not None and outer is not self.tab_freq:
                if self.pb.playing:
                    self.pb.advance(dt)
                    self._sync_all(dt)
                elif self._frame % 6 == 0 and outer is self.tab_sim:
                    self._sync_all(dt)  # animasi tetap bergerak halus (awan, garis angin) saat jeda
            if self.live is not None and outer is self.tab_freq:
                self._live_frame(dt)
        except Exception:
            traceback.print_exc()
        self.after(33, self._tick)

    def _saved_zoa(self):
        p = C.output_dirs(self.base_cfg)["csv"] / "m3_parameter_pid.csv"
        try:
            if p.exists():
                df = pd.read_csv(p, encoding="utf-8-sig")
                row = df[df.Pengendali == "ZOA-PID"].iloc[0]
                return (float(row.Kp), float(row.Ki), float(row.Kd))
        except Exception:
            pass
        return DEFAULT_ZOA


def main():
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
