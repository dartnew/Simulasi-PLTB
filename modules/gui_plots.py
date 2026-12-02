"""Grafik Matplotlib tertanam untuk Tab Modul 1, Modul 2, dan Modul 3."""

from __future__ import annotations

from typing import Any
import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from .gui_theme import SCEN_COLORS, T
from .m3_frequency import SCEN_SHORT


def _style_ax(ax: Any, title: str, xlabel: str = "", ylabel: str = "") -> None:
    ax.set_facecolor(T["CARD"])
    ax.tick_params(colors=T["MUTED"], labelsize=8)
    for spine in ax.spines.values():
        spine.set_color(T["BORDER"])
    ax.grid(True, color=T["BORDER"], alpha=0.45, linewidth=0.6)
    ax.set_title(title, color=T["TEXT"], fontsize=9.5, fontweight="bold", pad=6)
    if xlabel:
        ax.set_xlabel(xlabel, color=T["MUTED"], fontsize=8)
    if ylabel:
        ax.set_ylabel(ylabel, color=T["MUTED"], fontsize=8)


def make_canvas(parent: Any, figsize: tuple[float, float] = (5.4, 3.2)) -> tuple[Figure, FigureCanvasTkAgg]:
    fig = Figure(figsize=figsize, dpi=100, facecolor=T["PANEL"])
    canvas = FigureCanvasTkAgg(fig, master=parent)
    return fig, canvas


def m1_yearly(fig: Figure, m1: dict[str, Any]) -> None:
    fig.clear()
    ax = fig.add_subplot(111)
    df = m1["df_yearly"]
    ax.bar(df["Tahun_UTC"], df["MWh"], color=T["TEAL"], alpha=0.85, width=0.68)
    _style_ax(ax, "Produksi Energi Tahunan PLTB (2001-2025)", "Tahun (UTC)", "Energi (MWh/th)")
    fig.tight_layout(pad=1.2)


def m1_monthly(fig: Figure, m1: dict[str, Any]) -> None:
    fig.clear()
    ax = fig.add_subplot(111)
    clim = m1["clim"]
    ax.plot(clim["Bulan"], clim["MWh_per_bulan"], marker="o", color=T["GREEN"], linewidth=2.0)
    ax.fill_between(range(len(clim)), clim["MWh_per_bulan"], color=T["GREEN"], alpha=0.16)
    _style_ax(ax, "Klimatologi Energi Bulanan Rata-rata", "Bulan", "MWh / bulan")
    fig.tight_layout(pad=1.2)


def m1_duration(fig: Figure, m1: dict[str, Any]) -> None:
    fig.clear()
    ax = fig.add_subplot(111)
    dc = m1["duration_curve"]
    ax.plot(dc["pct"], dc["kw"], color=T["BLUE"], linewidth=2.0)
    ax.fill_between(dc["pct"], dc["kw"], color=T["BLUE"], alpha=0.15)
    _style_ax(ax, "Kurva Durasi Daya PLTB", "Persentase Waktu (%)", "Daya (kW)")
    fig.tight_layout(pad=1.2)


def m1_dist(fig: Figure, m1: dict[str, Any]) -> None:
    fig.clear()
    ax = fig.add_subplot(111)
    df = m1["df_dist"]
    ax.barh(df["label"], df["percent"], color=T["PURPLE"], alpha=0.85)
    _style_ax(ax, "Distribusi Kelas Daya Turbin", "Persentase Jam (%)", "")
    fig.tight_layout(pad=1.2)


def m2_diurnal(fig: Figure, m2: dict[str, Any]) -> None:
    fig.clear()
    ax = fig.add_subplot(111)
    d = m2["diurnal"]
    ax.plot(d["Jam_lokal_WITA"], d["Beban_rata2_kW"], color=T["AMBER"], linewidth=2.0, label="Beban rata-rata")
    ax.plot(d["Jam_lokal_WITA"], d["Beban_P95_kW"], color=T["RED"], linestyle="--", linewidth=1.4, label="Beban P95")
    ax.plot(d["Jam_lokal_WITA"], d["PLTB_rata2_kW"], color=T["TEAL"], linewidth=2.0, label="PLTB rata-rata")
    ax.legend(facecolor=T["CARD2"], edgecolor=T["BORDER"], labelcolor=T["TEXT"], fontsize=7.5)
    _style_ax(ax, "Profil Diurnal 24 Jam (WITA)", "Jam Lokal (WITA)", "Daya (kW)")
    fig.tight_layout(pad=1.2)


def m2_monthly(fig: Figure, m2: dict[str, Any]) -> None:
    fig.clear()
    ax = fig.add_subplot(111)
    mc = m2["monthly_clim"]
    x = np.arange(len(mc))
    w = 0.28
    ax.bar(x - w, mc["Energi_PLTB_MWh_per_bulan"], width=w, color=T["TEAL"], label="PLTB")
    ax.bar(x, mc["Energi_beban_MWh_per_bulan"], width=w, color=T["AMBER"], label="Beban")
    ax.bar(x + w, mc["Defisit_MWh_per_bulan"], width=w, color=T["RED"], label="Defisit")
    ax.set_xticks(x)
    ax.set_xticklabels(mc["Bulan"], fontsize=7.5)
    ax.legend(facecolor=T["CARD2"], edgecolor=T["BORDER"], labelcolor=T["TEXT"], fontsize=7.5)
    _style_ax(ax, "Neraca Energi Bulanan Rata-rata", "Bulan", "MWh / bulan")
    fig.tight_layout(pad=1.2)


def m2_ramp(fig: Figure, m2: dict[str, Any]) -> None:
    fig.clear()
    ax = fig.add_subplot(111)
    rh = m2["ramp_hist"]
    ax.plot(rh["centers"], rh["density"], color=T["ORANGE"], linewidth=1.8)
    ax.fill_between(rh["centers"], rh["density"], color=T["ORANGE"], alpha=0.18)
    _style_ax(ax, "Distribusi Ramp Rate Daya PLTB", "Ramp Rate (kW/jam)", "Densitas")
    fig.tight_layout(pad=1.2)


def m3_eight(fig: Figure, m3: dict[str, Any]) -> None:
    fig.clear()
    t = m3["tr_pid"]["t"]
    f0 = m3["sysp"]["f0"]
    band = m3["sysp"]["band"]
    axes = fig.subplots(2, 2, sharex=True)
    for j, ax in enumerate(axes.flat):
        ax.axhspan(f0 - band, f0 + band, color=T["GREEN"], alpha=0.08)
        ax.axhline(f0, color=T["SUBTLE"], linestyle=":", linewidth=0.9)
        ax.plot(t, f0 + m3["tr_none"]["df"][j], color=T["SUBTLE"], linestyle="--", linewidth=1.1, label="Hanya droop")
        ax.plot(t, f0 + m3["tr_pid"]["df"][j], color=T["ORANGE"], linewidth=1.4, label="PID konv.")
        if "tr_fopid" in m3 and m3["tr_fopid"] is not None:
            ax.plot(t, f0 + m3["tr_fopid"]["df"][j], color=T["TEAL"], linewidth=1.8, label="FOPID")
        ax.plot(t, f0 + m3["tr_zoa"]["df"][j], color=T["GREEN"], linewidth=1.5, linestyle="-.", label="ZOA-PID")
        _style_ax(ax, f"{SCEN_SHORT[j]} ({m3['dists'][j]['kW']:+.1f} kW)", "Waktu (s)" if j >= 2 else "", "f (Hz)" if j % 2 == 0 else "")
        if j == 0:
            ax.legend(facecolor=T["CARD2"], edgecolor=T["BORDER"], labelcolor=T["TEXT"], fontsize=7, ncol=2)
    fig.tight_layout(pad=1.0)


def m3_smr(fig: Figure, m3: dict[str, Any]) -> None:
    fig.clear()
    t = m3["tr_pid"]["t"]
    base = m3["sysp"]["base_kw"]
    smr0 = m3["sysp"]["smr0_kw"]
    axes = fig.subplots(2, 2, sharex=True)
    for j, ax in enumerate(axes.flat):
        ax.plot(t, smr0 + m3["tr_pid"]["dpm"][j] * base, color=T["ORANGE"], linewidth=1.4, label="PID konv.")
        if "tr_fopid" in m3 and m3["tr_fopid"] is not None:
            ax.plot(t, smr0 + m3["tr_fopid"]["dpm"][j] * base, color=T["TEAL"], linewidth=1.8, label="FOPID")
        ax.plot(t, smr0 + m3["tr_zoa"]["dpm"][j] * base, color=T["GREEN"], linewidth=1.5, linestyle="-.", label="ZOA-PID")
        _style_ax(ax, f"Daya SMR - {SCEN_SHORT[j]}", "Waktu (s)" if j >= 2 else "", "Daya SMR (kW)" if j % 2 == 0 else "")
        if j == 0:
            ax.legend(facecolor=T["CARD2"], edgecolor=T["BORDER"], labelcolor=T["TEXT"], fontsize=7)
    fig.tight_layout(pad=1.0)


def m3_conv(fig: Figure, m3: dict[str, Any]) -> None:
    fig.clear()
    ax = fig.add_subplot(111)
    conv = m3.get("conv")
    if conv is not None and len(conv) > 0:
        ax.plot(conv["Iterasi"], conv["ITAE_total_terbaik"], color=T["GREEN"], linewidth=2.0)
        _style_ax(ax, "Kurva Konvergensi Optimasi ZOA", "Iterasi", "ITAE Total Terbaik")
    else:
        _style_ax(ax, "Kurva Konvergensi ZOA (Belum ada data iterasi)", "Iterasi", "ITAE")
    fig.tight_layout(pad=1.2)


def m3_bars(fig: Figure, m3: dict[str, Any]) -> None:
    fig.clear()
    ax = fig.add_subplot(111)
    comp = m3["comp"]
    ctrls = [c for c in ["PID konvensional", "FOPID", "ZOA-PID"] if c in set(comp["Pengendali"])]
    colors = {"PID konvensional": T["ORANGE"], "FOPID": T["TEAL"], "ZOA-PID": T["GREEN"]}
    x = np.arange(len(SCEN_SHORT))
    w = 0.25 if len(ctrls) == 3 else 0.35
    for idx, c in enumerate(ctrls):
        sub = comp[comp["Pengendali"] == c]
        vals = [float(sub.iloc[j]["ITAE"]) for j in range(min(4, len(sub)))]
        offset = (idx - (len(ctrls) - 1) / 2.0) * w
        ax.bar(x + offset, vals, width=w, color=colors.get(c, T["BLUE"]), label=c)
    ax.set_xticks(x)
    ax.set_xticklabels(SCEN_SHORT)
    ax.legend(facecolor=T["CARD2"], edgecolor=T["BORDER"], labelcolor=T["TEXT"], fontsize=8)
    _style_ax(ax, "Perbandingan ITAE per Gangguan", "Skenario Gangguan", "ITAE")
    fig.tight_layout(pad=1.2)
