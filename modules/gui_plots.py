"""Grafik analisis bertema gelap untuk disematkan di jendela (matplotlib Figure, tanpa pyplot).

Setiap fungsi: draw_xxx(fig, cfg, res) -> menggambar ulang pada Figure yang diberikan.
Isi grafik sama dengan PNG yang dibuat modul (m1_*, m2_*, m3_*), hanya bertema gelap dan dapat di-zoom.
"""
from __future__ import annotations

import matplotlib as mpl
import numpy as np
import pandas as pd

from . import common as C
from . import gui_theme as T

DARK_RC = {
    "figure.facecolor": T.BG, "axes.facecolor": T.CARD, "savefig.facecolor": T.BG,
    "axes.edgecolor": T.BORDER, "axes.labelcolor": T.MUTED, "axes.titlecolor": T.TEXT,
    "xtick.color": T.MUTED, "ytick.color": T.MUTED, "text.color": T.TEXT,
    "grid.color": T.BORDER, "grid.alpha": 0.7, "axes.grid": True, "axes.spines.top": False, "axes.spines.right": False,
    "legend.facecolor": T.PANEL, "legend.edgecolor": T.BORDER, "legend.labelcolor": T.TEXT, "legend.fontsize": 8,
    "font.size": 9, "axes.titlesize": 10, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "figure.constrained_layout.use": True, "lines.linewidth": 1.5,
}
COL = T.SCEN_COLORS


def _ctx():
    return mpl.rc_context(DARK_RC)


def _window(cfg, idx):
    t0 = pd.Timestamp(cfg["plots"]["zoom_start"])
    t1 = t0 + pd.Timedelta(days=cfg["plots"]["zoom_days"])
    return t0, t1, (idx >= t0) & (idx < t1)


def _lab(n, sc):
    return f"{n} ({sc['hub_height_m']} m, {sc['surface']})"


# =========================================================================== MODUL 1
def m1_wind(fig, cfg, r):
    with _ctx():
        fig.clear(); ax = fig.subplots(2, 1)
        idx, scen = r["index"], r["scen"]; main = cfg["main_scenario"]
        vs = pd.Series(scen[main]["v"], index=idx)
        ax[0].plot(vs.resample("D").mean(), lw=0.5, color=T.mix(T.BLUE, T.CARD, 0.35), label="Rata-rata harian")
        ax[0].plot(vs.resample("30D").mean(), lw=1.8, color=T.BLUE, label="Rata-rata 30 hari")
        ax[0].axhline(cfg["turbine"]["cut_in_ms"], color=T.MUTED, ls="--", lw=0.8)
        ax[0].set(title=f"Kecepatan angin WSC skenario {_lab(main, scen[main]['cfg'])}", ylabel="m/s"); ax[0].legend(loc="upper right")
        t0, t1, w = _window(cfg, idx)
        for n, s in scen.items():
            ax[1].plot(idx[w], s["v"][w], color=COL.get(n), label=_lab(n, s["cfg"]), lw=1.2)
        ax[1].set(title=f"Cuplikan per jam {t0.date()} s.d. {t1.date()} (UTC)", ylabel="m/s"); ax[1].legend(ncol=2)


def m1_power(fig, cfg, r):
    with _ctx():
        fig.clear(); ax = fig.subplots(2, 1)
        idx, scen, rated = r["index"], r["scen"], r["rated_kw"]; main = cfg["main_scenario"]
        t0, t1, w = _window(cfg, idx)
        for n, s in scen.items():
            ax[0].plot(idx[w], s["p"][w], color=COL.get(n), label=_lab(n, s["cfg"]), lw=1.2)
        ax[0].axhline(rated, color=T.MUTED, ls=":", lw=0.9)
        ax[0].set(title=f"Daya keluaran turbin (kurva daya pendekatan akademik), {t0.date()} s.d. {t1.date()}", ylabel="kW"); ax[0].legend(ncol=2)
        ps = pd.Series(scen[main]["p"], index=idx)
        ax[1].plot(ps.resample("D").mean(), lw=0.5, color=T.mix(T.GREEN, T.CARD, 0.4), label="Rata-rata harian")
        ax[1].plot(ps.resample("30D").mean(), lw=1.8, color=T.GREEN, label="Rata-rata 30 hari")
        ax[1].set(title=f"Daya keluaran skenario {main} sepanjang periode", ylabel="kW"); ax[1].legend(loc="upper right")


def m1_dist(fig, cfg, r):
    with _ctx():
        fig.clear(); ax = fig.subplots(1, 2)
        for n, s in r["scen"].items():
            srt = np.sort(s["p"])[::-1]
            ax[0].plot(100 * np.arange(len(srt)) / len(srt), srt, color=COL.get(n), label=_lab(n, s["cfg"]))
        ax[0].set(title="Kurva durasi daya keluaran", xlabel="% waktu daya terlampaui", ylabel="kW"); ax[0].legend()
        d = r["df_dist"]; x = np.arange(len(d))
        for i, n in enumerate(r["scen"]):
            ax[1].bar(x + (i - 1.5) * 0.2, d[n].values, 0.2, color=COL.get(n), label=n)
        ax[1].set_xticks(x); ax[1].set_xticklabels(d.index, rotation=60, ha="right", fontsize=7.5)
        ax[1].set(title="Distribusi kelas daya", ylabel="% jam"); ax[1].legend()


def m1_monthly(fig, cfg, r):
    with _ctx():
        fig.clear(); ax = fig.subplots(2, 1); x = np.arange(12); main = cfg["main_scenario"]
        for i, n in enumerate(r["scen"]):
            ax[0].bar(x + (i - 1.5) * 0.2, r["clim"][f"{n}_kWh_per_bulan"].values / 1e3, 0.2, color=COL.get(n), label=_lab(n, r["scen"][n]["cfg"]))
        ax[0].set_xticks(x); ax[0].set_xticklabels(C.MONTH_NAMES)
        ax[0].set(title="Energi bulanan rata-rata 2001-2025 (BRUTO)", ylabel="MWh/bulan"); ax[0].legend(ncol=2)
        m = r["monthly"][main] / 1e3
        ax[1].bar(m.index, m.values, width=25, color=T.GREEN)
        ax[1].set(title=f"Energi bulanan deret waktu skenario {main} (BRUTO)", ylabel="MWh/bulan")


def m1_annual(fig, cfg, r):
    with _ctx():
        fig.clear(); ax = fig.subplots(2, 1); y = r["df_yearly"]; main = cfg["main_scenario"]
        for n, s in r["scen"].items():
            ax[0].plot(y.index, y[f"{n}_MWh"], marker="o", ms=3, color=COL.get(n), label=_lab(n, s["cfg"]))
        ax[0].set(title="Energi tahunan (BRUTO)", ylabel="MWh/tahun"); ax[0].legend(ncol=2)
        ax[1].bar(y.index, y[f"{main}_CF_persen"], color=T.GREEN)
        ax[1].set(title=f"Capacity factor tahunan skenario {main}", ylabel="%")


def m1_compare(fig, cfg, r):
    with _ctx():
        fig.clear(); ax = fig.subplots(1, 3); d = r["df_scen"]
        cols = [COL.get(n) for n in d["Skenario"]]
        for a, (k, ttl, fm) in zip(ax, [("Kecepatan_angin_rata2_m_s", "Rata-rata angin (m/s)", "%.2f"), ("Energi_tahunan_rata2_MWh", "Energi tahunan (MWh, bruto)", "%.0f"),
                                        ("Capacity_factor_persen", "Capacity factor (%)", "%.2f")]):
            b = a.bar(d["Skenario"], d[k], color=cols); a.bar_label(b, fmt=fm, fontsize=8, color=T.TEXT); a.set_title(ttl)


def m1_heat(fig, cfg, r):
    with _ctx():
        fig.clear(); d = r["df_28"]
        if d is None or d.empty:
            return
        ax = fig.subplots(1, 2)
        for a, (k, ttl, fm) in zip(ax, [("Capacity_factor_persen", "Capacity factor (%), 28 kombinasi", "%.1f"), ("Energi_tahunan_rata2_MWh", "Energi tahunan (MWh), 28 kombinasi", "%.0f")]):
            pv = d.pivot(index="Permukaan", columns="Tinggi_hub_m", values=k).reindex(C.SURFACES)
            im = a.imshow(pv.values, cmap="viridis", aspect="auto"); a.grid(False)
            a.set_xticks(range(len(pv.columns))); a.set_xticklabels([f"{c} m" for c in pv.columns])
            a.set_yticks(range(len(pv.index))); a.set_yticklabels(pv.index)
            for i in range(pv.shape[0]):
                for j in range(pv.shape[1]):
                    a.text(j, i, fm % pv.values[i, j], ha="center", va="center", color="w", fontsize=8)
            a.set_title(ttl); fig.colorbar(im, ax=a, shrink=0.8)


def m1_cfh(fig, cfg, r):
    with _ctx():
        fig.clear(); d = r["df_28"]
        if d is None or d.empty:
            return
        ax = fig.subplots()
        for sfc, c in zip(C.SURFACES, [T.GREEN, T.MUTED, T.PURPLE, T.PINK]):
            sub = d[d["Permukaan"] == sfc]
            ax.plot(sub["Tinggi_hub_m"], sub["Capacity_factor_persen"], marker="o", ms=4, ls="--" if sfc == "vegtype_8" else "-", color=c, label=sfc)
        ax.set(title="Capacity factor terhadap tinggi hub (vegtype_8 identik dengan vegtype_7)", xlabel="Tinggi hub (m)", ylabel="%"); ax.legend()


M1_PLOTS = [("Angin per jam", m1_wind), ("Daya turbin", m1_power), ("Distribusi daya", m1_dist), ("Energi bulanan", m1_monthly),
            ("Energi tahunan", m1_annual), ("Perbandingan S1-S4", m1_compare), ("28 kombinasi", m1_heat), ("CF vs tinggi", m1_cfh)]


# =========================================================================== MODUL 2
def m2_power_load(fig, cfg, r):
    with _ctx():
        fig.clear(); ax = fig.subplots(2, 1); L = cfg["load"]; idx, main, prof = r["idx"], r["main"], r["profile"]
        t0, t1, w = _window(cfg, idx)
        ax[0].plot(idx[w], r["P"][main][w], color=T.GREEN, label=f"PLTB {main}")
        ax[0].plot(idx[w], prof[w], color=T.ORANGE, label="Beban sintetis per jam (ASUMSI)")
        ax[0].axhline(L["mean_kw"], color=T.MUTED, ls="--", lw=0.9, label=f"Rata-rata jurnal {L['mean_kw']} kW")
        ax[0].axhline(L["peak_kw"], color=T.RED, ls=":", lw=1.1, label=f"Puncak jurnal {L['peak_kw']} kW")
        ax[0].set(title=f"Daya PLTB vs beban, {t0.date()} s.d. {t1.date()} (UTC)", ylabel="kW"); ax[0].legend(ncol=2)
        d = r["diurnal"]
        ax[1].plot(d["Jam_lokal_WITA"], d["Beban_rata2_kW"], color=T.ORANGE, marker="o", ms=3, label="Beban sintetis rata-rata")
        ax[1].fill_between(d["Jam_lokal_WITA"], d["Beban_rata2_kW"], d["Beban_P95_kW"], color=T.ORANGE, alpha=0.18, label="hingga persentil-95")
        ax[1].plot(d["Jam_lokal_WITA"], d["PLTB_rata2_kW"], color=T.GREEN, marker="s", ms=3, label=f"PLTB {main} rata-rata")
        ax[1].set(title="Profil harian rata-rata (jam lokal WITA)", xlabel="Jam lokal", ylabel="kW"); ax[1].set_xticks(range(0, 24, 2)); ax[1].legend()


def m2_surplus(fig, cfg, r):
    with _ctx():
        fig.clear(); ax = fig.subplots(2, 1); h = r["hourly"]; idx = r["idx"]; main = r["main"]
        t0, t1, w = _window(cfg, idx)
        ax[0].fill_between(idx[w], 0, h["Surplus_kW"].values[w], color=T.GREEN, alpha=0.85, label="Surplus")
        ax[0].fill_between(idx[w], 0, -h["Defisit_kW"].values[w], color=T.RED, alpha=0.85, label="Defisit")
        ax[0].axhline(0, color=T.MUTED, lw=0.6)
        ax[0].set(title=f"dP = P_PLTB - P_beban, skenario {main}, {t0.date()} s.d. {t1.date()}", ylabel="kW"); ax[0].legend()
        s = h.set_index("Timestamp_UTC"); s.index = pd.to_datetime(s.index)
        sm = s["Surplus_kW"].resample("MS").sum(); dm = s["Defisit_kW"].resample("MS").sum()
        sc = sm.groupby(sm.index.month).mean() / 1e3; dc = dm.groupby(dm.index.month).mean() / 1e3; x = np.arange(12)
        ax[1].bar(x - 0.2, sc.values, 0.4, color=T.GREEN, label="Energi surplus"); ax[1].bar(x + 0.2, dc.values, 0.4, color=T.RED, label="Energi defisit")
        ax[1].set_xticks(x); ax[1].set_xticklabels(C.MONTH_NAMES)
        ax[1].set(title="Energi surplus dan defisit bulanan rata-rata (tanpa BESS)", ylabel="MWh/bulan"); ax[1].legend()


def m2_ramp(fig, cfg, r):
    with _ctx():
        fig.clear(); ax = fig.subplots(1, 2); idx, main = r["idx"], r["main"]; t0, t1, w = _window(cfg, idx)
        ax[0].plot(idx[w], r["ramps"][main][w], color=T.PURPLE, label=f"PLTB {main}")
        ax[0].plot(idx[w], r["rl"][w], color=T.ORANGE, alpha=0.85, label="Beban sintetis"); ax[0].axhline(0, color=T.MUTED, lw=0.6)
        ax[0].set(title=f"Ramp rate per jam, {t0.date()} s.d. {t1.date()}", ylabel="kW/jam"); ax[0].legend(); ax[0].tick_params(axis="x", rotation=30)
        for n in r["P"]:
            ax[1].hist(r["ramps"][n][1:], bins=120, range=(-r["rated"], r["rated"]), histtype="step", color=COL.get(n), label=n, density=True)
        ax[1].set_yscale("log"); ax[1].set(title="Distribusi ramp rate PLTB (log)", xlabel="kW/jam"); ax[1].legend()


def m2_contrib(fig, cfg, r):
    with _ctx():
        fig.clear(); ax = fig.subplots(1, 2); dc = r["df_cases"]; mc = r["mclim"]; main = r["main"]
        from .m2_load_operation import LOAD_CASES
        xs = np.arange(len(r["P"]))
        for i, (c, col) in enumerate(zip(LOAD_CASES, [T.BLUE, T.RED, T.GREEN])):
            vals = [dc[(dc.Skenario == n) & (dc.Kasus_beban == c)]["Kontribusi_langsung_PLTB_persen"].iloc[0] for n in r["P"]]
            b = ax[0].bar(xs + (i - 1) * 0.25, vals, 0.25, label=c, color=col); ax[0].bar_label(b, fmt="%.1f", fontsize=7, color=T.TEXT)
        ax[0].set_xticks(xs); ax[0].set_xticklabels(list(r["P"])); ax[0].set(title="Kontribusi langsung PLTB terhadap energi beban", ylabel="%"); ax[0].legend(fontsize=7)
        x = np.arange(12)
        ax[1].bar(x - 0.2, mc["Energi_beban_MWh_per_bulan"].values, 0.4, color=T.ORANGE, label="Energi beban")
        ax[1].bar(x + 0.2, mc["Energi_langsung_MWh_per_bulan"].values, 0.4, color=T.GREEN, label="PLTB langsung terpakai")
        ax[1].set_xticks(x); ax[1].set_xticklabels(C.MONTH_NAMES); ax[1].set(title=f"Skenario {main}, profil sintetis", ylabel="MWh/bulan"); ax[1].legend()


def m2_eval(fig, cfg, r):
    with _ctx():
        fig.clear(); ax = fig.subplots(); L = cfg["load"]
        for n in r["P"]:
            srt = np.sort(r["P"][n])[::-1]; ax.plot(100 * np.arange(len(srt)) / len(srt), srt, color=COL.get(n), label=n)
        ax.axhline(L["mean_kw"], color=T.MUTED, ls="--", label=f"Beban rata-rata {L['mean_kw']} kW")
        ax.axhline(L["peak_kw"], color=T.RED, ls=":", label=f"Beban puncak {L['peak_kw']} kW (> nominal {r['rated']:.0f} kW)")
        ax.set(title="Kurva durasi daya PLTB terhadap beban rata-rata dan puncak", xlabel="% waktu daya terlampaui", ylabel="kW"); ax.legend()


M2_PLOTS = [("PLTB vs beban", m2_power_load), ("Surplus & defisit", m2_surplus), ("Ramp rate", m2_ramp), ("Kontribusi", m2_contrib), ("Turbin vs beban", m2_eval)]


# =========================================================================== MODUL 3
def m3_eight(fig, cfg, r):
    with _ctx():
        fig.clear(); ax = fig.subplots(2, 2); sp, dists, t = r["sysp"], r["dists"], r["tr_pid"]["t"]; f0 = sp["f0"]; p = r["params"]
        for j, a in enumerate(ax.ravel()):
            a.plot(t, f0 + r["tr_none"]["df"][j], color=T.SUBTLE, lw=1.1, label="Hanya droop")
            a.plot(t, f0 + r["tr_pid"]["df"][j], color=T.ORANGE, lw=1.8, label=f"PID (Kp={p.Kp[0]:.2f}, Ki={p.Ki[0]:.2f}, Kd={p.Kd[0]:.2f})")
            a.plot(t, f0 + r["tr_zoa"]["df"][j], color=T.BLUE, lw=1.8, label=f"ZOA-PID (Kp={p.Kp[1]:.2f}, Ki={p.Ki[1]:.2f}, Kd={p.Kd[1]:.2f})")
            a.axhline(f0, color=T.MUTED, lw=0.7, ls="--"); a.axhspan(f0 - sp["band"], f0 + sp["band"], color=T.GREEN, alpha=0.10)
            a.axvline(sp["t_d"], color=T.MUTED, lw=0.7, ls=":")
            a.set(title=f"{dists[j]['nama']} ({dists[j]['kW']:+.1f} kW)", xlabel="Waktu (s)", ylabel="Hz"); a.legend(fontsize=7)


def m3_smr(fig, cfg, r):
    with _ctx():
        fig.clear(); ax = fig.subplots(2, 2); sp, dists, t = r["sysp"], r["dists"], r["tr_pid"]["t"]
        for j, a in enumerate(ax.ravel()):
            a.plot(t, r["tr_pid"]["dpm"][j] * sp["base_kw"], color=T.ORANGE, label="PID konvensional")
            a.plot(t, r["tr_zoa"]["dpm"][j] * sp["base_kw"], color=T.BLUE, label="ZOA-PID")
            a.set(title=f"Perubahan daya SMR, {dists[j]['nama']}", xlabel="Waktu (s)", ylabel="kW"); a.legend(fontsize=7)


def m3_conv(fig, cfg, r):
    with _ctx():
        fig.clear(); ax = fig.subplots()
        if r.get("conv") is None:
            ax.text(0.5, 0.5, "Belum ada data konvergensi.\nJalankan Modul 3 (optimasi ZOA) untuk melihatnya.", ha="center", va="center", color=T.MUTED)
            ax.set_axis_off(); return
        ax.plot(r["conv"]["Iterasi"], r["conv"]["ITAE_total_terbaik"], marker="o", ms=3, color=T.BLUE, label="ZOA (run terbaik)")
        if r.get("rs_best") is not None:
            ax.axhline(r["rs_best"], color=T.AMBER, ls="--", label="Pencarian acak (evaluasi sama, validasi)")
        ax.set(title="Konvergensi ZOA (jumlah ITAE empat gangguan)", xlabel="Iterasi", ylabel="ITAE total terbaik"); ax.legend()


def m3_bars(fig, cfg, r):
    with _ctx():
        fig.clear(); ax = fig.subplots(1, 3); c = r["comp"]; x = np.arange(4)
        for a, k, ttl in zip(ax, ["Deviasi_maks_Hz", "ITAE", "IAE"], ["Deviasi frekuensi maksimum (Hz)", "ITAE", "IAE"]):
            a.bar(x - 0.2, c[c.Pengendali == "PID konvensional"][k].values, 0.4, color=T.ORANGE, label="PID konvensional")
            a.bar(x + 0.2, c[c.Pengendali == "ZOA-PID"][k].values, 0.4, color=T.BLUE, label="ZOA-PID")
            a.set_xticks(x); a.set_xticklabels(["G1", "G2", "G3", "G4"]); a.set_title(ttl); a.legend(fontsize=7)


M3_PLOTS = [("Respons 4 gangguan", m3_eight), ("Daya SMR", m3_smr), ("Konvergensi ZOA", m3_conv), ("Indikator", m3_bars)]
