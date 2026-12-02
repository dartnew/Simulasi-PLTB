"""Antarmuka GUI Simulasi PLTB Semau: M1, M2, M3 (PID, FOPID, ZOA-PID) & Ekspor Laporan PDF/DOCX."""

from __future__ import annotations

import copy
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from modules import common as C
from modules import gui_anim as GA
from modules import gui_plots as GP
from modules import m1_wind_energy as M1
from modules import m2_load_operation as M2
from modules import m3_frequency as M3
from modules import report_exporter as RE
from modules.gui_theme import T, style_ttk

PARAMS: list[tuple[str, str, str, str, str, tuple[float, float], str]] = [
    ("Turbin (EWT DW61)", "Daya nominal", "turbine.rated_kw", "kW", "float", (50, 20000), "m12"),
    ("Turbin (EWT DW61)", "Cut-in", "turbine.cut_in_ms", "m/s", "float", (0.5, 10), "m12"),
    ("Turbin (EWT DW61)", "Rated speed", "turbine.rated_speed_ms", "m/s", "float", (5, 30), "m12"),
    ("Turbin (EWT DW61)", "Cut-out", "turbine.cut_out_ms", "m/s", "float", (10, 50), "m12"),
    ("Turbin (EWT DW61)", "Diameter rotor", "turbine.rotor_diameter_m", "m", "float", (5, 200), "m12"),
    ("Beban (jurnal)", "Beban rata-rata", "load.mean_kw", "kW", "float", (1, 1e5), "m12"),
    ("Beban (jurnal)", "Beban puncak", "load.peak_kw", "kW", "float", (1, 1e5), "m12"),
    ("Beban (jurnal)", "Lantai profil", "load.profile.base_fraction", "x rata2", "float", (0.0, 0.9), "m12"),
    ("Beban (jurnal)", "Seed profil", "load.profile.seed", "", "int", (0, 1e9), "m12"),
    ("SMR (akademik)", "Daya minimum", "frequency.smr.min_kw", "kW", "float", (0, 5000), "m3"),
    ("SMR (akademik)", "Daya maksimum", "frequency.smr.max_kw", "kW", "float", (1, 5000), "m3"),
    ("SMR (akademik)", "Titik operasi", "frequency.smr.op_kw", "kW", "float", (0, 5000), "m3"),
    ("SMR (akademik)", "Konstanta waktu T", "frequency.smr.T_s", "s", "float", (0.5, 120), "m3"),
    ("SMR (akademik)", "Batas ramp", "frequency.smr.ramp_limit_pu_per_s", "pu/s", "float", (0.001, 1), "m3"),
    ("Frekuensi", "Inersia H", "frequency.H_s", "s", "float", (0.5, 30), "m3"),
    ("Frekuensi", "Redaman D", "frequency.D_pu", "pu", "float", (0.0, 10), "m3"),
    ("Frekuensi", "Droop R", "frequency.droop_R_pu", "pu", "float", (0.005, 1), "m3"),
    ("Frekuensi", "Skala gangguan", "frequency.disturbance_scale", "x", "float", (0.01, 3), "m3"),
    ("Frekuensi", "Pita settling", "frequency.settling_band_hz", "Hz", "float", (0.001, 1), "m3"),
    ("PID Konvensional", "Kp", "frequency.pid_conventional.Kp", "pu/Hz", "float", (0, 50), "m3"),
    ("PID Konvensional", "Ki", "frequency.pid_conventional.Ki", "", "float", (0, 50), "m3"),
    ("PID Konvensional", "Kd", "frequency.pid_conventional.Kd", "", "float", (0, 50), "m3"),
    ("Kontroler FOPID", "Kp (FOPID)", "frequency.fopid.Kp", "pu/Hz", "float", (0, 50), "m3"),
    ("Kontroler FOPID", "Ki (FOPID)", "frequency.fopid.Ki", "", "float", (0, 50), "m3"),
    ("Kontroler FOPID", "Kd (FOPID)", "frequency.fopid.Kd", "", "float", (0, 50), "m3"),
    ("Kontroler FOPID", "Orde Integral (lambda)", "frequency.fopid.lambda", "", "float", (0.05, 1.95), "m3"),
    ("Kontroler FOPID", "Orde Derivatif (mu)", "frequency.fopid.mu", "", "float", (0.05, 1.95), "m3"),
    ("Optimasi ZOA", "Populasi", "zoa.population", "", "int", (4, 200), "m3"),
    ("Optimasi ZOA", "Iterasi maks", "zoa.iterations", "", "int", (2, 500), "m3"),
    ("Optimasi ZOA", "Jumlah run", "zoa.n_independent_runs", "", "int", (1, 10), "m3"),
    ("Optimasi ZOA", "Seed", "zoa.seed", "", "int", (0, 1e9), "m3"),
]


def _get_path(cfg: dict[str, Any], path: str) -> Any:
    node: Any = cfg
    for k in path.split("."):
        node = node[k]
    return node


def _set_path(cfg: dict[str, Any], path: str, val: Any) -> None:
    node: Any = cfg
    parts = path.split(".")
    for k in parts[:-1]:
        node = node[k]
    node[parts[-1]] = val


class SimulasiPLTBApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Simulasi Hibrida PLTB Semau - FOPID & Pelaporan Otomatis")
        self.root.geometry("1420x860")
        self.root.minsize(1160, 720)
        self.root.configure(bg=T["BG"])
        style_ttk(self.root)

        self.cfg_default = C.load_config()
        self.cfg = copy.deepcopy(self.cfg_default)
        self.m1: dict[str, Any] | None = None
        self.m2: dict[str, Any] | None = None
        self.m3: dict[str, Any] | None = None

        self.param_vars: dict[str, tk.StringVar] = {}
        self.fopid_method_var = tk.StringVar(value=self.cfg["frequency"]["fopid"].get("method", "grunwald_letnikov"))
        self.busy = False

        # State animasi Tab Ringkasan & Live Tab Frekuensi
        self.anim_playing = False
        self.anim_idx = 0
        self.anim_speed_idx = 2
        self.live: M3.FreqLive | None = None
        self.live_playing = False
        self.live_dPL = 0.0
        self.live_dPw = 0.0
        self.live_cards: dict[str, tk.Label] = {}

        self._build_ui()
        self._load_initial_async()

    def _build_ui(self) -> None:
        # Header atas
        hdr = tk.Frame(self.root, bg=T["PANEL"], height=52)
        hdr.pack(fill="x", side="top")
        tk.Label(
            hdr,
            text="SIMULASI PLTB SEMAU + SMR  |  Kendali FOPID (PI^lambda D^mu) & Ekspor Laporan",
            bg=T["PANEL"], fg=T["TEXT"], font=("Segoe UI", 12, "bold"),
        ).pack(side="left", padx=14, pady=10)

        self.prog_label = tk.Label(hdr, text="Siap", bg=T["PANEL"], fg=T["MUTED"], font=("Segoe UI", 9))
        self.prog_label.pack(side="right", padx=12)
        self.prog_bar = ttk.Progressbar(hdr, length=180, mode="determinate")
        self.prog_bar.pack(side="right", padx=6, pady=14)

        body = tk.Frame(self.root, bg=T["BG"])
        body.pack(fill="both", expand=True)

        # Sidebar parameter kiri
        side = tk.Frame(body, bg=T["PANEL"], width=320)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)

        top_btn = tk.Frame(side, bg=T["PANEL"])
        top_btn.pack(fill="x", padx=10, pady=(10, 6))
        ttk.Button(top_btn, text="Terapkan & Jalankan", style="Accent.TButton", command=self.apply_and_run).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ttk.Button(top_btn, text="Reset", style="Dark.TButton", command=self.reset_params).pack(side="left")

        sf = GA.ScrollFrame(side, width=305)
        sf.pack(fill="both", expand=True, padx=4, pady=4)
        cur_sec = ""
        for sec, lbl, path, unit, _typ, _rng, _grp in PARAMS:
            if sec != cur_sec:
                cur_sec = sec
                tk.Label(
                    sf.inner, text=sec.upper(), bg=T["PANEL"], fg=T["TEAL"],
                    font=("Segoe UI", 8, "bold"), anchor="w",
                ).pack(fill="x", padx=8, pady=(10, 2))
            row = tk.Frame(sf.inner, bg=T["PANEL"])
            row.pack(fill="x", padx=8, pady=2)
            tk.Label(row, text=lbl, bg=T["PANEL"], fg=T["MUTED"], font=("Segoe UI", 8), anchor="w").pack(side="left")
            if unit:
                tk.Label(row, text=unit, bg=T["PANEL"], fg=T["SUBTLE"], font=("Segoe UI", 7), width=6, anchor="e").pack(side="right")
            var = tk.StringVar(value=str(_get_path(self.cfg, path)))
            self.param_vars[path] = var
            ent = tk.Entry(
                row, textvariable=var, width=10, bg=T["CARD"], fg=T["TEXT"],
                insertbackground=T["TEXT"], relief="flat", font=("Consolas", 8), justify="right",
            )
            ent.pack(side="right", padx=4)

        # Pilihan metode aproksimasi FOPID
        mrow = tk.Frame(sf.inner, bg=T["PANEL"])
        mrow.pack(fill="x", padx=8, pady=(6, 12))
        tk.Label(mrow, text="Metode FOPID", bg=T["PANEL"], fg=T["MUTED"], font=("Segoe UI", 8)).pack(side="left")
        cb = ttk.Combobox(
            mrow, textvariable=self.fopid_method_var, state="readonly", width=18,
            values=["grunwald_letnikov", "oustaloup"],
        )
        cb.pack(side="right")

        # Notebook utama di kanan
        self.nb = ttk.Notebook(body)
        self.nb.pack(side="left", fill="both", expand=True, padx=6, pady=6)

        self.tab_sum = ttk.Frame(self.nb)
        self.tab_m1 = ttk.Frame(self.nb)
        self.tab_m2 = ttk.Frame(self.nb)
        self.tab_m3 = ttk.Frame(self.nb)
        self.tab_out = ttk.Frame(self.nb)

        self.nb.add(self.tab_sum, text="Ringkasan & Animasi")
        self.nb.add(self.tab_m1, text="Angin & Energi (M1)")
        self.nb.add(self.tab_m2, text="Beban & Operasi (M2)")
        self.nb.add(self.tab_m3, text="Frekuensi & FOPID (M3)")
        self.nb.add(self.tab_out, text="Hasil & Ekspor Laporan")

        self._build_sum()
        self._build_m1()
        self._build_m2()
        self._build_m3()
        self._build_out()

    def _build_sum(self) -> None:
        top = tk.Frame(self.tab_sum, bg=T["BG"])
        top.pack(fill="x", padx=8, pady=6)
        self.sum_cards: dict[str, tk.Label] = {}
        for key, title, col in [
            ("v_mean", "Angin Rata-rata", T["TEAL"]),
            ("p_mean", "Daya PLTB Rata-rata", T["GREEN"]),
            ("cf", "Capacity Factor", T["BLUE"]),
            ("hyb_srv", "Beban Terlayani", T["AMBER"]),
            ("fop_itae", "ITAE Total FOPID", T["PURPLE"]),
        ]:
            c = tk.Frame(top, bg=T["CARD"], highlightbackground=T["BORDER"], highlightthickness=1)
            c.pack(side="left", fill="x", expand=True, padx=4)
            tk.Label(c, text=title, bg=T["CARD"], fg=T["MUTED"], font=("Segoe UI", 8)).pack(anchor="w", padx=10, pady=(6, 0))
            lbl = tk.Label(c, text="-", bg=T["CARD"], fg=col, font=("Segoe UI", 13, "bold"))
            lbl.pack(anchor="w", padx=10, pady=(2, 8))
            self.sum_cards[key] = lbl

        ctrl = tk.Frame(self.tab_sum, bg=T["CARD"], highlightbackground=T["BORDER"], highlightthickness=1)
        ctrl.pack(fill="x", padx=12, pady=4)
        self.btn_play = ttk.Button(ctrl, text="Putar Animasi", style="Accent.TButton", command=self.toggle_anim)
        self.btn_play.pack(side="left", padx=8, pady=6)
        self.anim_lbl = tk.Label(ctrl, text="Jam: 0 / 219144", bg=T["CARD"], fg=T["TEXT"], font=("Segoe UI", 9))
        self.anim_lbl.pack(side="left", padx=10)

        self.scene = GA.TurbineScene(self.tab_sum)
        self.scene.pack(fill="both", expand=True, padx=12, pady=8)

    def _build_m1(self) -> None:
        grid = tk.Frame(self.tab_m1, bg=T["BG"])
        grid.pack(fill="both", expand=True, padx=6, pady=6)
        grid.columnconfigure((0, 1), weight=1)
        grid.rowconfigure((0, 1), weight=1)
        self.m1_figs: dict[str, tuple[Figure, FigureCanvasTkAgg]] = {}
        for idx, name in enumerate(["yearly", "monthly", "duration", "dist"]):
            fig, cv = GP.make_canvas(grid)
            cv.get_tk_widget().grid(row=idx // 2, column=idx % 2, sticky="nsew", padx=4, pady=4)
            self.m1_figs[name] = (fig, cv)

    def _build_m2(self) -> None:
        grid = tk.Frame(self.tab_m2, bg=T["BG"])
        grid.pack(fill="both", expand=True, padx=6, pady=6)
        grid.columnconfigure((0, 1), weight=1)
        grid.rowconfigure((0, 1), weight=1)
        self.m2_figs: dict[str, tuple[Figure, FigureCanvasTkAgg]] = {}
        for idx, name in enumerate(["diurnal", "monthly", "ramp"]):
            fig, cv = GP.make_canvas(grid)
            cv.get_tk_widget().grid(row=idx // 2, column=idx % 2, sticky="nsew", padx=4, pady=4)
            self.m2_figs[name] = (fig, cv)

        # Tabel ringkasan operasi di kuadran ke-4
        cols = ("Kasus", "PLTB MWh/th", "Beban MWh/th", "Kontribusi %")
        self.m2_tree = ttk.Treeview(grid, columns=cols, show="headings", height=6)
        for c in cols:
            self.m2_tree.heading(c, text=c)
            self.m2_tree.column(c, width=110, anchor="center")
        self.m2_tree.grid(row=1, column=1, sticky="nsew", padx=4, pady=4)

    def _build_m3(self) -> None:
        sub_nb = ttk.Notebook(self.tab_m3)
        sub_nb.pack(fill="both", expand=True, padx=6, pady=6)

        t_batch = ttk.Frame(sub_nb)
        t_live = ttk.Frame(sub_nb)
        t_tbl = ttk.Frame(sub_nb)
        sub_nb.add(t_batch, text="Grafik Respons & Perbandingan")
        sub_nb.add(t_live, text="Simulasi Frekuensi Real-Time")
        sub_nb.add(t_tbl, text="Tabel Metrik PID / FOPID / ZOA-PID")

        # Sub-tab Batch
        hdr_b = tk.Frame(t_batch, bg=T["BG"])
        hdr_b.pack(fill="x", padx=6, pady=4)
        ttk.Button(hdr_b, text="Jalankan Optimasi ZOA Penuh", style="Accent.TButton", command=self.run_full_zoa).pack(side="left", padx=4)
        ttk.Button(hdr_b, text="Evaluasi Cepat (PID vs FOPID vs ZOA)", style="Dark.TButton", command=self.run_quick_m3).pack(side="left", padx=4)

        g_b = tk.Frame(t_batch, bg=T["BG"])
        g_b.pack(fill="both", expand=True)
        g_b.columnconfigure((0, 1), weight=1)
        g_b.rowconfigure((0, 1), weight=1)
        self.f_charts: dict[str, tuple[Figure, FigureCanvasTkAgg]] = {}
        for idx, name in enumerate(["eight", "smr", "conv", "bars"]):
            fig, cv = GP.make_canvas(g_b)
            cv.get_tk_widget().grid(row=idx // 2, column=idx % 2, sticky="nsew", padx=4, pady=4)
            self.f_charts[name] = (fig, cv)

        # Sub-tab Live
        ctrl_l = tk.Frame(t_live, bg=T["CARD"], highlightbackground=T["BORDER"], highlightthickness=1)
        ctrl_l.pack(fill="x", padx=8, pady=6)
        ttk.Button(ctrl_l, text="Mulai / Jeda", style="Accent.TButton", command=self.toggle_live).pack(side="left", padx=6, pady=6)
        ttk.Button(ctrl_l, text="Reset t=0", style="Dark.TButton", command=self.reset_live).pack(side="left", padx=4)
        for idx_g, g_lbl in enumerate(["+Beban (G1)", "-Beban (G2)", "-Angin (G3)", "+Angin (G4)"]):
            ttk.Button(ctrl_l, text=g_lbl, style="Dark.TButton", command=lambda j=idx_g: self.trigger_live_dist(j)).pack(side="left", padx=3)

        self.meter = GA.FreqMeter(t_live, height=130)
        self.meter.pack(fill="x", padx=8, pady=4)

        cards_l = tk.Frame(t_live, bg=T["BG"])
        cards_l.pack(fill="x", padx=8, pady=4)
        for cname, col in [("PID konvensional", T["ORANGE"]), ("FOPID", T["TEAL"]), ("ZOA-PID", T["GREEN"]), ("Hanya droop", T["MUTED"])]:
            fr = tk.Frame(cards_l, bg=T["CARD"], highlightbackground=T["BORDER"], highlightthickness=1)
            fr.pack(side="left", fill="x", expand=True, padx=4)
            tk.Label(fr, text=cname, bg=T["CARD"], fg=col, font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=8, pady=(4, 0))
            lbl = tk.Label(fr, text="50,000 Hz", bg=T["CARD"], fg=T["TEXT"], font=("Consolas", 11, "bold"))
            lbl.pack(anchor="w", padx=8, pady=(0, 6))
            self.live_cards[cname] = lbl

        fig_l = Figure(figsize=(8.0, 3.4), dpi=100, facecolor=T["PANEL"])
        self.live_fig = fig_l
        self.live_cv = FigureCanvasTkAgg(fig_l, master=t_live)
        self.live_cv.get_tk_widget().pack(fill="both", expand=True, padx=8, pady=6)

        # Sub-tab Tabel
        cols_c = ("Pengendali", "Gangguan", "Dev. Maks (Hz)", "Overshoot (Hz)", "Settling (s)", "ITAE", "Std dPm (pu)")
        self.f_tree = ttk.Treeview(t_tbl, columns=cols_c, show="headings")
        for c in cols_c:
            self.f_tree.heading(c, text=c)
            self.f_tree.column(c, width=125, anchor="center")
        self.f_tree.pack(fill="both", expand=True, padx=8, pady=8)

    def _build_out(self) -> None:
        bar = tk.Frame(self.tab_out, bg=T["CARD"], highlightbackground=T["BORDER"], highlightthickness=1)
        bar.pack(fill="x", padx=10, pady=8)
        ttk.Button(bar, text="Ekspor Laporan PDF", style="Accent.TButton", command=lambda: self.export_report_action(("pdf",))).pack(side="left", padx=6, pady=8)
        ttk.Button(bar, text="Ekspor Laporan DOCX", style="Accent.TButton", command=lambda: self.export_report_action(("docx",))).pack(side="left", padx=6, pady=8)
        ttk.Button(bar, text="Ekspor PDF + DOCX", style="Dark.TButton", command=lambda: self.export_report_action(("pdf", "docx"))).pack(side="left", padx=6, pady=8)
        ttk.Button(bar, text="Simpan config.json", style="Dark.TButton", command=self.save_cfg_action).pack(side="right", padx=8, pady=8)

        self.log_text = tk.Text(
            self.tab_out, bg=T["CARD"], fg=T["TEXT"], insertbackground=T["TEXT"],
            font=("Consolas", 9), relief="flat", wrap="word",
        )
        self.log_text.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    def log(self, msg: str) -> None:
        self.root.after(0, lambda: (self.log_text.insert("end", msg + "\n"), self.log_text.see("end")))

    def set_progress(self, pct: float, text: str) -> None:
        def _upd() -> None:
            self.prog_bar["value"] = max(0.0, min(100.0, float(pct)))
            self.prog_label.config(text=text)
        self.root.after(0, _upd)

    def read_params(self) -> tuple[dict[str, Any], set[str]]:
        new_cfg = copy.deepcopy(self.cfg)
        groups: set[str] = set()
        for _sec, lbl, path, _unit, typ, rng, grp in PARAMS:
            raw = self.param_vars[path].get().strip().replace(",", ".")
            try:
                val = int(float(raw)) if typ == "int" else float(raw)
            except ValueError as exc:
                raise ValueError(f"Nilai '{lbl}' tidak valid: '{raw}'.") from exc
            if not (rng[0] <= val <= rng[1]):
                raise ValueError(f"'{lbl}' harus di antara {rng[0]} dan {rng[1]} (nilai: {val}).")
            if float(_get_path(self.cfg, path)) != float(val):
                groups.add(grp)
            _set_path(new_cfg, path, val)

        m_fop = self.fopid_method_var.get()
        if new_cfg["frequency"]["fopid"].get("method") != m_fop:
            new_cfg["frequency"]["fopid"]["method"] = m_fop
            groups.add("m3")

        t = new_cfg["turbine"]
        if not (0 < t["cut_in_ms"] < t["rated_speed_ms"] < t["cut_out_ms"]):
            raise ValueError("Harus berlaku: cut-in < rated speed < cut-out.")
        if new_cfg["load"]["peak_kw"] <= new_cfg["load"]["mean_kw"]:
            raise ValueError("Beban puncak harus lebih besar daripada beban rata-rata.")
        smr = new_cfg["frequency"]["smr"]
        if not (smr["min_kw"] < smr["op_kw"] < smr["max_kw"]):
            raise ValueError("Harus berlaku: SMR minimum < titik operasi < SMR maksimum.")
        new_cfg["frequency"]["s_base_kw"] = new_cfg["load"]["peak_kw"]
        smr["rated_kw"] = smr["max_kw"]
        return new_cfg, groups

    def reset_params(self) -> None:
        self.cfg = copy.deepcopy(self.cfg_default)
        for _sec, _lbl, path, _unit, _typ, _rng, _grp in PARAMS:
            self.param_vars[path].set(str(_get_path(self.cfg, path)))
        self.fopid_method_var.set(self.cfg["frequency"]["fopid"].get("method", "grunwald_letnikov"))
        self.apply_and_run(force_all=True)

    def _load_initial_async(self) -> None:
        self.apply_and_run(force_all=True)

    def apply_and_run(self, force_all: bool = False) -> None:
        if self.busy:
            return
        try:
            new_cfg, groups = self.read_params()
        except ValueError as err:
            messagebox.showerror("Input Tidak Valid", str(err))
            return
        if not force_all and not groups and self.m1 is not None:
            return
        self.cfg = new_cfg
        self.busy = True
        run_m12 = force_all or ("m12" in groups) or (self.m1 is None)

        def _worker() -> None:
            try:
                if run_m12:
                    self.set_progress(15, "Menjalankan Modul 1...")
                    self.m1 = M1.run(self.cfg, on_log=self.log)
                    self.set_progress(45, "Menjalankan Modul 2...")
                    self.m2 = M2.run(self.cfg, self.m1, on_log=self.log)
                self.set_progress(75, "Evaluasi PID vs FOPID vs ZOA-PID...")
                assert self.m2 is not None
                self.m3 = M3.quick_eval(self.cfg, self.m2["op"])
                self.set_progress(100, "Simulasi siap")
                self.root.after(0, self._refresh_all_views)
            except Exception as exc:
                self.log(f"[ERROR] {exc}")
                self.root.after(0, lambda e=exc: messagebox.showerror("Kesalahan Simulasi", str(e)))
            finally:
                self.busy = False

        threading.Thread(target=_worker, daemon=True).start()

    def run_quick_m3(self) -> None:
        if self.busy or self.m2 is None:
            return
        self.apply_and_run(force_all=False)

    def run_full_zoa(self) -> None:
        if self.busy or self.m2 is None:
            return
        try:
            new_cfg, _ = self.read_params()
        except ValueError as err:
            messagebox.showerror("Input Tidak Valid", str(err))
            return
        self.cfg = new_cfg
        self.busy = True

        def _worker() -> None:
            try:
                assert self.m2 is not None
                self.m3 = M3.run(self.cfg, self.m2["op"], on_progress=self.set_progress, on_log=self.log)
                self.set_progress(100, "Optimasi ZOA selesai")
                self.root.after(0, self._refresh_all_views)
            except Exception as exc:
                self.log(f"[ERROR ZOA] {exc}")
                self.root.after(0, lambda e=exc: messagebox.showerror("Kesalahan ZOA", str(e)))
            finally:
                self.busy = False

        threading.Thread(target=_worker, daemon=True).start()

    def _refresh_all_views(self) -> None:
        if self.m1 is None or self.m2 is None or self.m3 is None:
            return
        main = self.cfg["main_scenario"]
        srow = self.m1["df_scen"][self.m1["df_scen"]["Skenario"] == main].iloc[0]
        fop_itae = float(self.m3["comp"][self.m3["comp"]["Pengendali"] == "FOPID"]["ITAE"].sum())

        self.sum_cards["v_mean"].config(text=f"{C.fmt_id(srow['Kecepatan_angin_rata2_m_s'], 2)} m/s")
        self.sum_cards["p_mean"].config(text=f"{C.fmt_id(srow['Daya_rata2_kW'], 1)} kW")
        self.sum_cards["cf"].config(text=f"{C.fmt_id(srow['Capacity_factor_persen'], 2)} %")
        self.sum_cards["hyb_srv"].config(text=f"{C.fmt_id(self.m2['hyb_summary']['beban_terlayani_persen'], 2)} %")
        self.sum_cards["fop_itae"].config(text=f"{fop_itae:.3f}")

        GP.m1_yearly(self.m1_figs["yearly"][0], self.m1); self.m1_figs["yearly"][1].draw()
        GP.m1_monthly(self.m1_figs["monthly"][0], self.m1); self.m1_figs["monthly"][1].draw()
        GP.m1_duration(self.m1_figs["duration"][0], self.m1); self.m1_figs["duration"][1].draw()
        GP.m1_dist(self.m1_figs["dist"][0], self.m1); self.m1_figs["dist"][1].draw()

        GP.m2_diurnal(self.m2_figs["diurnal"][0], self.m2); self.m2_figs["diurnal"][1].draw()
        GP.m2_monthly(self.m2_figs["monthly"][0], self.m2); self.m2_figs["monthly"][1].draw()
        GP.m2_ramp(self.m2_figs["ramp"][0], self.m2); self.m2_figs["ramp"][1].draw()

        self.m2_tree.delete(*self.m2_tree.get_children())
        for _, r in self.m2["df_cases"].iterrows():
            self.m2_tree.insert("", "end", values=(
                r["Kasus_beban"],
                f"{r['Energi_PLTB_MWh_per_tahun']:.1f}",
                f"{r['Energi_beban_MWh_per_tahun']:.1f}",
                f"{r['Kontribusi_langsung_PLTB_persen']:.1f}%",
            ))

        GP.m3_eight(self.f_charts["eight"][0], self.m3); self.f_charts["eight"][1].draw()
        GP.m3_smr(self.f_charts["smr"][0], self.m3); self.f_charts["smr"][1].draw()
        GP.m3_conv(self.f_charts["conv"][0], self.m3); self.f_charts["conv"][1].draw()
        GP.m3_bars(self.f_charts["bars"][0], self.m3); self.f_charts["bars"][1].draw()

        self.f_tree.delete(*self.f_tree.get_children())
        for _, r in self.m3["comp"].iterrows():
            self.f_tree.insert("", "end", values=(
                r["Pengendali"],
                r["Gangguan"],
                f"{r['Deviasi_maks_Hz']:.4f}",
                f"{r['Overshoot_Hz']:.4f}",
                f"{r['Settling_time_s']:.2f}",
                f"{r['ITAE']:.4f}",
                f"{r['Std_dPm_pu']:.5f}",
            ))

        self._rebuild_live()
        self._render_anim_frame()

    def _rebuild_live(self) -> None:
        if self.m3 is None:
            return
        ctrls = {
            "PID konvensional": self.m3["pid0"],
            "FOPID": self.m3["fopid_params"],
            "ZOA-PID": self.m3["zoa_best"],
            "Hanya droop": (0.0, 0.0, 0.0),
        }
        self.live = M3.FreqLive(self.m3["sysp"], ctrls)
        self.live_dPL = 0.0
        self.live_dPw = 0.0
        self._live_redraw()

    def toggle_live(self) -> None:
        self.live_playing = not self.live_playing
        if self.live_playing:
            self._tick_live()

    def reset_live(self) -> None:
        self.live_playing = False
        self._rebuild_live()

    def trigger_live_dist(self, idx: int) -> None:
        if self.live is None or self.m3 is None:
            return
        d = self.m3["dists"][idx]
        self.live_dPL = float(d["dPL"])
        self.live_dPw = float(d["dPw"])
        self.live.mark_event(d["nama"])
        if not self.live_playing:
            self.live_playing = True
            self._tick_live()

    def _tick_live(self) -> None:
        if not self.live_playing or self.live is None:
            return
        for _ in range(3):
            self.live.step(self.live_dPL, self.live_dPw)
        self._live_redraw()
        self.root.after(50, self._tick_live)

    def _live_redraw(self) -> None:
        if self.live is None:
            return
        f0 = self.live.sysp["f0"]
        band = self.live.sysp["band"]
        vals = {name: f0 + self.live.df[i] for i, name in enumerate(self.live.names)}
        self.meter.set_freqs(f0, band, vals)
        for name, lbl in self.live_cards.items():
            if name in vals:
                lbl.config(text=f"{vals[name]:.4f} Hz")

        self.live_fig.clear()
        ax = self.live_fig.add_subplot(111)
        t_arr = np.asarray(self.live.hist_t)
        df_mat = np.asarray(self.live.hist_df)
        colors = {"PID konvensional": T["ORANGE"], "FOPID": T["TEAL"], "ZOA-PID": T["GREEN"], "Hanya droop": T["SUBTLE"]}
        for i, name in enumerate(self.live.names):
            ax.plot(t_arr, f0 + df_mat[:, i], color=colors.get(name, T["BLUE"]), linewidth=1.6, label=name)
        ax.axhspan(f0 - band, f0 + band, color=T["GREEN"], alpha=0.08)
        ax.set_title("Respons Frekuensi Real-Time (PID vs FOPID vs ZOA-PID)", color=T["TEXT"], fontsize=9.5, fontweight="bold")
        ax.set_xlabel("Waktu (s)", color=T["MUTED"], fontsize=8)
        ax.set_ylabel("Frekuensi (Hz)", color=T["MUTED"], fontsize=8)
        ax.set_facecolor(T["CARD"])
        ax.tick_params(colors=T["MUTED"], labelsize=8)
        ax.grid(True, color=T["BORDER"], alpha=0.4)
        ax.legend(facecolor=T["CARD2"], edgecolor=T["BORDER"], labelcolor=T["TEXT"], fontsize=7.5, ncol=4)
        self.live_fig.tight_layout(pad=1.0)
        self.live_cv.draw()

    def toggle_anim(self) -> None:
        self.anim_playing = not self.anim_playing
        self.btn_play.config(text="Jeda Animasi" if self.anim_playing else "Putar Animasi")
        if self.anim_playing:
            self._tick_anim()

    def _tick_anim(self) -> None:
        if not self.anim_playing or self.m1 is None:
            return
        n = len(self.m1["timestamps"])
        self.anim_idx = (self.anim_idx + 6) % n
        self._render_anim_frame()
        self.root.after(60, self._tick_anim)

    def _render_anim_frame(self) -> None:
        if self.m1 is None or self.m2 is None:
            return
        main = self.cfg["main_scenario"]
        v = float(self.m1["scen"][main]["v"][self.anim_idx])
        p = float(self.m1["scen"][main]["p"][self.anim_idx])
        ld = float(self.m2["profile"][self.anim_idx])
        smr_cfg = self.cfg["frequency"]["smr"]
        smr = float(np.clip(ld - p, smr_cfg["min_kw"], smr_cfg["max_kw"]))
        self.scene.set_state(v, p, smr, ld, self.m1["rated_kw"], status=f"Simulasi {main} | Jam ke-{self.anim_idx + 1}")
        self.anim_lbl.config(text=f"Jam: {self.anim_idx + 1:,} / {len(self.m1['timestamps']):,}")

    def save_cfg_action(self) -> None:
        try:
            new_cfg, _ = self.read_params()
        except ValueError as err:
            messagebox.showerror("Input Tidak Valid", str(err))
            return
        C.save_config(new_cfg)
        self.cfg = new_cfg
        self.log("Konfigurasi berhasil disimpan ke config.json.")
        messagebox.showinfo("Tersimpan", "Konfigurasi baru (termasuk parameter FOPID) berhasil disimpan ke config.json.")

    def export_report_action(self, formats: tuple[str, ...]) -> None:
        if self.m1 is None or self.m2 is None or self.m3 is None:
            messagebox.showwarning("Belum Siap", "Jalankan simulasi terlebih dahulu sebelum mengekspor laporan.")
            return
        out_dir = filedialog.askdirectory(title="Pilih Folder Tujuan Ekspor Laporan", initialdir=str(C.LAPORAN_DIR))
        if not out_dir:
            return

        def _worker() -> None:
            try:
                self.set_progress(30, "Menghasilkan grafik & laporan...")
                res = RE.export_reports(self.cfg, self.m1, self.m2, self.m3, out_dir=out_dir, formats=formats, on_log=self.log)
                self.set_progress(100, "Ekspor laporan selesai")
                paths_str = "\n".join(f"- {k.upper()}: {v}" for k, v in res.items())
                self.root.after(0, lambda: messagebox.showinfo("Ekspor Berhasil", f"Laporan berhasil dibuat:\n{paths_str}"))
            except Exception as exc:
                self.log(f"[ERROR EKSPOR] {exc}")
                self.root.after(0, lambda e=exc: messagebox.showerror("Gagal Ekspor", str(e)))

        threading.Thread(target=_worker, daemon=True).start()


def launch_gui() -> None:
    root = tk.Tk()
    SimulasiPLTBApp(root)
    root.mainloop()


if __name__ == "__main__":
    launch_gui()
