"""MODUL 1 - Produksi daya dan energi PLTB (EWT DW61, kurva daya pendekatan akademik).

Semua energi pada modul ini adalah ENERGI BRUTO (rugi-rugi transmisi, ketersediaan, wake, dan
rugi-rugi lain belum dimodelkan).
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import common as C
from .common import log

LABEL_KURVA = "kurva daya pendekatan akademik"


# --------------------------------------------------------------------------- model daya
def power_curve(v: np.ndarray, rated_kw: float, cut_in: float, rated_v: float, cut_out: float) -> np.ndarray:
    """P(v) [kW] sesuai persamaan di spesifikasi (kubik antara cut-in dan rated).

    v < cut_in            : 0
    cut_in <= v < rated_v : rated * (v^3 - cut_in^3) / (rated_v^3 - cut_in^3)
    rated_v <= v < cut_out: rated
    v >= cut_out          : 0
    """
    if not (0 < cut_in < rated_v < cut_out):
        raise ValueError("Parameter turbin harus memenuhi 0 < cut_in < rated < cut_out.")
    v = np.asarray(v, dtype=float)
    cubic = rated_kw * (v ** 3 - cut_in ** 3) / (rated_v ** 3 - cut_in ** 3)
    p = np.where(v < cut_in, 0.0, np.where(v < rated_v, cubic, np.where(v < cut_out, rated_kw, 0.0)))
    return np.clip(p, 0.0, rated_kw)  # tidak negatif, tidak melebihi kapasitas nominal


def turbine_power(v: np.ndarray, cfg: dict) -> np.ndarray:
    t = cfg["turbine"]
    return power_curve(v, t["rated_kw"] * t.get("units", 1), t["cut_in_ms"], t["rated_speed_ms"], t["cut_out_ms"])


# --------------------------------------------------------------------------- agregasi
def _agg(index: pd.DatetimeIndex, p_kw: np.ndarray):
    s = pd.Series(p_kw, index=index)  # kW rata-rata per jam == kWh per jam
    daily = s.resample("D").sum()
    monthly = s.resample("MS").sum()
    yearly = s.resample("YS").sum()
    return daily, monthly, yearly


def _scenario_metrics(name, height, surface, v, p, index, rated_kw):
    hours = len(p)
    energy_kwh = float(p.sum())
    n_years = hours / 8766.0
    return {
        "Skenario": name, "Tinggi_hub_m": height, "Permukaan": surface,
        "Kecepatan_angin_rata2_m_s": float(v.mean()),
        "Daya_rata2_kW": float(p.mean()), "Daya_maks_kW": float(p.max()),
        "Energi_total_25th_MWh": energy_kwh / 1e3,
        "Energi_tahunan_rata2_MWh": energy_kwh / 1e3 / (hours / 8766.0),
        "Capacity_factor_persen": 100.0 * energy_kwh / (rated_kw * hours),
        "Jam_di_bawah_cut_in_persen": 100.0 * float((v < 3.0).mean()),
        "Jam_daya_nominal_persen": 100.0 * float((p >= rated_kw - 1e-9).mean()),
        "Jam_cut_out_persen": 100.0 * float((v >= 25.0).mean()),
        "Jam_total": hours, "Tahun_ekuivalen": n_years,
    }


# --------------------------------------------------------------------------- jalankan
def run(cfg: dict, wind: C.WindData | None = None) -> dict:
    log("\n=== MODUL 1: PRODUKSI DAYA DAN ENERGI PLTB ===")
    wind = wind or C.load_wind_data(cfg)
    idx = wind.index
    t = cfg["turbine"]
    rated = t["rated_kw"] * t.get("units", 1)
    dirs = C.output_dirs(cfg)

    # ---- empat skenario utama
    scen = {}
    for name, sc in cfg["scenarios"].items():
        v = wind.series(sc["surface"], sc["hub_height_m"])
        p = turbine_power(v, cfg)
        scen[name] = {"cfg": sc, "v": v, "p": p}
        log(f"   {name}: {sc['hub_height_m']} m / {sc['surface']}  v_rata2={v.mean():.4f} m/s  "
            f"P_rata2={p.mean():.1f} kW  CF={100 * p.sum() / (rated * len(p)):.2f}%")

    rows = [_scenario_metrics(n, s["cfg"]["hub_height_m"], s["cfg"]["surface"], s["v"], s["p"], idx, rated)
            for n, s in scen.items()]
    df_scen = pd.DataFrame(rows)

    # ---- tabel harian/bulanan/tahunan per skenario
    daily_all, monthly_all, yearly_all = {}, {}, {}
    for n, s in scen.items():
        d, m, y = _agg(idx, s["p"])
        daily_all[n], monthly_all[n], yearly_all[n] = d, m, y
    df_daily = pd.DataFrame({f"{n}_kWh": daily_all[n] for n in scen}); df_daily.index.name = "Tanggal_UTC"
    df_monthly = pd.DataFrame({f"{n}_kWh": monthly_all[n] for n in scen}); df_monthly.index.name = "Bulan_UTC"
    df_yearly = pd.DataFrame({f"{n}_MWh": yearly_all[n] / 1e3 for n in scen}); df_yearly.index.name = "Tahun_UTC"
    df_yearly.index = df_yearly.index.year
    for n in scen:  # capacity factor tahunan
        hrs = pd.Series(1, index=idx).resample("YS").sum().values
        df_yearly[f"{n}_CF_persen"] = 100 * yearly_all[n].values / (rated * hrs)
    df_monthly_idx = df_monthly.copy(); df_monthly_idx.index = df_monthly_idx.index.strftime("%Y-%m")

    # klimatologi bulanan energi (rata-rata 25 tahun per bulan-kalender, kWh/bulan)
    clim = pd.DataFrame({f"{n}_kWh_per_bulan": monthly_all[n].groupby(monthly_all[n].index.month).mean()
                         for n in scen})
    clim.insert(0, "Bulan", C.MONTH_NAMES); clim.index.name = "No_bulan"
    clim_cf = {}
    for n in scen:
        hrs_m = pd.Series(1, index=idx).resample("MS").sum()
        clim_cf[f"{n}_CF_persen"] = (100 * monthly_all[n] / (rated * hrs_m)).groupby(monthly_all[n].index.month).mean()
    for k, v in clim_cf.items():
        clim[k] = v.values

    # distribusi daya (kelas persen dari nominal)
    bins = [-1e-9, 1e-9, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0 - 1e-9, 1.0 + 1e-9]
    labels = ["0 (mati)", "0-10%", "10-20%", "20-30%", "30-40%", "40-50%", "50-60%", "60-70%", "70-80%",
              "80-90%", "90-<100%", "100% (nominal)"]
    dist = {}
    for n, s in scen.items():
        frac = s["p"] / rated
        cat = pd.cut(frac, bins=bins, labels=labels)
        dist[n] = 100.0 * pd.Series(cat).value_counts(sort=False).reindex(labels).fillna(0).values / len(frac)
    df_dist = pd.DataFrame(dist, index=labels); df_dist.index.name = "Kelas_daya_terhadap_nominal"

    # ---- 28 kombinasi
    df_28 = pd.DataFrame()
    if cfg.get("run_all_28_combinations", True):
        recs = []
        for (surf, h) in wind.columns:
            v = wind.series(surf, h); p = turbine_power(v, cfg)
            recs.append({
                "Permukaan": surf, "Tinggi_hub_m": h, "Kecepatan_angin_rata2_m_s": v.mean(),
                "Daya_rata2_kW": p.mean(), "Energi_tahunan_rata2_MWh": p.sum() / 1e3 / (len(p) / 8766.0),
                "Capacity_factor_persen": 100 * p.sum() / (rated * len(p)),
                "Jam_di_bawah_cut_in_persen": 100 * (v < 3.0).mean(),
                "Jam_daya_nominal_persen": 100 * (p >= rated - 1e-9).mean(),
            })
        df_28 = pd.DataFrame(recs)
        log(f"   Analisis sensitivitas 28 kombinasi selesai (CF {df_28['Capacity_factor_persen'].min():.2f}-"
            f"{df_28['Capacity_factor_persen'].max():.2f}%).")

    # ---- validasi hasil terhadap data ringkasan (rata-rata angin)
    val = []
    for n, s in scen.items():
        key = (s["cfg"]["surface"], s["cfg"]["hub_height_m"])
        val.append({"Skenario": n, "Rata2_angin_hasil_olah": float(s["v"].mean()),
                    "Daya_rata2_maks_batas": rated, "Lolos_batas_daya": bool(0 <= s["p"].min() and s["p"].max() <= rated + 1e-9)})
    df_val = pd.DataFrame(val)

    # ---- simpan tabel CSV
    stats = []
    for n, s_ in scen.items():
        v = s_["v"]
        stats.append({"Skenario": n, "Tinggi_hub_m": s_["cfg"]["hub_height_m"], "Permukaan": s_["cfg"]["surface"],
                      "Rata2_m_s": v.mean(), "Median_m_s": np.median(v), "P05_m_s": np.percentile(v, 5),
                      "P95_m_s": np.percentile(v, 95), "Maks_m_s": v.max(), "Std_m_s": v.std(ddof=1),
                      "Jam_di_bawah_3m_s_persen": 100 * (v < 3).mean(), "Jam_di_atas_11p5m_s_persen": 100 * (v >= 11.5).mean()})
    clim_w = pd.DataFrame({f"{n}_m_s": pd.Series(s_["v"], index=idx).groupby(idx.month).mean() for n, s_ in scen.items()})
    clim_w.insert(0, "Bulan", C.MONTH_NAMES)
    C.save_table(cfg, pd.DataFrame(stats).round(4), "m1_statistik_angin_S1_S4")
    C.save_table(cfg, clim_w.round(4), "m1_klimatologi_angin_bulanan_S1_S4")
    C.save_table(cfg, pd.DataFrame(wind.checks), "m1_validasi_data")
    C.save_table(cfg, df_scen.round(4), "m1_ringkasan_skenario")
    C.save_table(cfg, df_daily.reset_index(), "m1_energi_harian")
    C.save_table(cfg, df_monthly_idx.reset_index(), "m1_energi_bulanan")
    C.save_table(cfg, df_yearly.reset_index(), "m1_energi_tahunan")
    C.save_table(cfg, clim.reset_index(drop=True), "m1_klimatologi_energi_bulanan")
    C.save_table(cfg, df_dist.reset_index(), "m1_distribusi_daya")
    if not df_28.empty:
        C.save_table(cfg, df_28, "m1_sensitivitas_28_kombinasi")
    hourly = pd.DataFrame({"Timestamp_UTC": idx})
    for n, s in scen.items():
        hourly[f"{n}_angin_m_s"] = s["v"]; hourly[f"{n}_daya_kW"] = s["p"]
    hourly.to_csv(dirs["csv"] / "m1_hourly_angin_daya_S1_S4.csv", index=False, float_format="%.4f")

    C.save_state(cfg, "m1_state", timestamps=idx.values.astype("datetime64[ns]"),
                 names=np.array(list(scen)), **{f"p_{n}": s["p"] for n, s in scen.items()},
                 **{f"v_{n}": s["v"] for n, s in scen.items()})
    C.save_json(cfg, "m1_meta", {"rated_kw": rated, "scenarios": {n: s["cfg"] for n, s in scen.items()},
                                 "energi_basis": "bruto", "kurva": LABEL_KURVA, "signature": C.input_signature(cfg, "m1")})

    res = {"scen": scen, "index": idx, "rated_kw": rated, "df_scen": df_scen, "df_daily": df_daily,
           "df_monthly": df_monthly_idx, "df_yearly": df_yearly, "clim": clim, "df_dist": df_dist,
           "df_28": df_28, "df_val": df_val, "daily": daily_all, "monthly": monthly_all, "yearly": yearly_all,
           "checks": wind.checks}
    make_plots(cfg, res)
    log("   Modul 1 selesai. Energi yang dilaporkan: BRUTO (tanpa rugi-rugi).")
    return res


# --------------------------------------------------------------------------- grafik
COL = {"S1": "#d95f02", "S2": "#1b9e77", "S3": "#7570b3", "S4": "#e7298a"}


def _style():
    plt.rcParams.update({"font.size": 9.5, "axes.grid": True, "grid.alpha": 0.3, "axes.spines.top": False,
                         "axes.spines.right": False, "figure.constrained_layout.use": True})


def _scen_label(n, sc):
    return f"{n} ({sc['hub_height_m']} m, {sc['surface']})"


def make_plots(cfg: dict, res: dict) -> None:
    _style()
    dirs = C.output_dirs(cfg)["grafik"]; dpi = cfg["plots"]["dpi"]
    scen, idx, rated = res["scen"], res["index"], res["rated_kw"]
    main = cfg.get("main_scenario", "S2")
    t0 = pd.Timestamp(cfg["plots"]["zoom_start"]); t1 = t0 + pd.Timedelta(days=cfg["plots"]["zoom_days"])
    win = (idx >= t0) & (idx < t1)

    # 1. kecepatan angin per jam
    fig, ax = plt.subplots(2, 1, figsize=(11, 7))
    vs = pd.Series(scen[main]["v"], index=idx)
    ax[0].plot(vs.resample("D").mean().index, vs.resample("D").mean().values, lw=0.5, color="#9ecae1", label="Rata-rata harian")
    ax[0].plot(vs.resample("30D").mean().index, vs.resample("30D").mean().values, lw=1.6, color="#08519c", label="Rata-rata 30 hari")
    ax[0].axhline(3, color="gray", ls="--", lw=0.8); ax[0].text(idx[0], 3.15, "cut-in 3 m/s", fontsize=8, color="gray")
    ax[0].set(title=f"Kecepatan angin WSC, skenario {_scen_label(main, scen[main]['cfg'])} (2001-2025, UTC)",
              ylabel="Kecepatan angin (m/s)", xlabel="Waktu (UTC)"); ax[0].legend(loc="upper right")
    for n, s in scen.items():
        ax[1].plot(idx[win], s["v"][win], lw=1.0, color=COL.get(n), label=_scen_label(n, s["cfg"]))
    ax[1].set(title=f"Cuplikan per jam, {t0.date()} s.d. {t1.date()} (UTC)", ylabel="Kecepatan angin (m/s)", xlabel="Waktu (UTC)")
    ax[1].legend(ncol=2, fontsize=8)
    fig.savefig(dirs / "m1_01_kecepatan_angin_hourly.png", dpi=dpi); plt.close(fig)

    # 2. daya keluaran turbin
    fig, ax = plt.subplots(2, 1, figsize=(11, 7))
    for n, s in scen.items():
        ax[0].plot(idx[win], s["p"][win], lw=1.0, color=COL.get(n), label=_scen_label(n, s["cfg"]))
    ax[0].axhline(rated, color="k", ls=":", lw=0.8); ax[0].text(idx[win][0], rated + 15, f"nominal {rated:.0f} kW", fontsize=8)
    ax[0].set(title=f"Daya keluaran turbin ({LABEL_KURVA}), {t0.date()} s.d. {t1.date()} (UTC)",
              ylabel="Daya (kW)", xlabel="Waktu (UTC)"); ax[0].legend(ncol=2, fontsize=8)
    ps = pd.Series(scen[main]["p"], index=idx)
    ax[1].plot(ps.resample("D").mean().index, ps.resample("D").mean().values, lw=0.5, color="#a1d99b", label="Rata-rata harian")
    ax[1].plot(ps.resample("30D").mean().index, ps.resample("30D").mean().values, lw=1.6, color="#006d2c", label="Rata-rata 30 hari")
    ax[1].set(title=f"Daya keluaran skenario {main} sepanjang periode", ylabel="Daya (kW)", xlabel="Waktu (UTC)")
    ax[1].legend(loc="upper right")
    fig.savefig(dirs / "m1_02_daya_keluaran_turbin.png", dpi=dpi); plt.close(fig)

    # 2b. distribusi daya keluaran
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    for n, s in scen.items():
        srt = np.sort(s["p"])[::-1]
        ax[0].plot(100 * np.arange(len(srt)) / len(srt), srt, color=COL.get(n), label=_scen_label(n, s["cfg"]))
    ax[0].set(title="Kurva durasi daya keluaran", xlabel="Persentase waktu daya terlampaui (%)", ylabel="Daya (kW)")
    ax[0].legend(fontsize=8)
    dist = res["df_dist"]; w = 0.2; x = np.arange(len(dist))
    for i, n in enumerate(scen):
        ax[1].bar(x + (i - 1.5) * w, dist[n].values, w, color=COL.get(n), label=n)
    ax[1].set_xticks(x); ax[1].set_xticklabels(dist.index, rotation=60, ha="right", fontsize=7.5)
    ax[1].set(title="Distribusi kelas daya keluaran", ylabel="Persentase jam (%)"); ax[1].legend(fontsize=8)
    fig.savefig(dirs / "m1_03_distribusi_daya.png", dpi=dpi); plt.close(fig)

    # 3. energi bulanan
    clim = res["clim"]
    fig, ax = plt.subplots(2, 1, figsize=(11, 7.5))
    x = np.arange(12)
    for i, n in enumerate(scen):
        ax[0].bar(x + (i - 1.5) * 0.2, clim[f"{n}_kWh_per_bulan"].values / 1e3, 0.2, color=COL.get(n), label=_scen_label(n, scen[n]["cfg"]))
    ax[0].set_xticks(x); ax[0].set_xticklabels(C.MONTH_NAMES)
    ax[0].set(title="Energi bulanan rata-rata 2001-2025 (bruto)", ylabel="Energi (MWh/bulan)"); ax[0].legend(fontsize=8, ncol=2)
    m = res["monthly"][main] / 1e3
    ax[1].bar(m.index, m.values, width=25, color="#1b9e77")
    ax[1].set(title=f"Energi bulanan deret waktu, skenario {main} (bruto)", ylabel="Energi (MWh/bulan)", xlabel="Bulan (UTC)")
    fig.savefig(dirs / "m1_04_energi_bulanan.png", dpi=dpi); plt.close(fig)

    # 4. energi tahunan
    ydf = res["df_yearly"]
    fig, ax = plt.subplots(2, 1, figsize=(11, 7.5))
    for n, s in scen.items():
        ax[0].plot(ydf.index, ydf[f"{n}_MWh"], marker="o", ms=3, color=COL.get(n), label=_scen_label(n, s["cfg"]))
    ax[0].set(title="Energi tahunan PLTB (bruto)", ylabel="Energi (MWh/tahun)", xlabel="Tahun (UTC)"); ax[0].legend(fontsize=8, ncol=2)
    ax[1].bar(ydf.index, ydf[f"{main}_CF_persen"], color="#1b9e77")
    ax[1].set(title=f"Capacity factor tahunan skenario {main}", ylabel="Capacity factor (%)", xlabel="Tahun (UTC)")
    fig.savefig(dirs / "m1_05_energi_tahunan.png", dpi=dpi); plt.close(fig)

    # 5. perbandingan empat skenario
    ds = res["df_scen"]
    fig, ax = plt.subplots(1, 3, figsize=(12, 4.2))
    cols = [COL.get(n) for n in ds["Skenario"]]
    for a, (k, ttl, yl) in zip(ax, [("Kecepatan_angin_rata2_m_s", "Rata-rata kecepatan angin", "m/s"),
                                    ("Energi_tahunan_rata2_MWh", "Energi tahunan rata-rata (bruto)", "MWh/tahun"),
                                    ("Capacity_factor_persen", "Capacity factor", "%")]):
        bars = a.bar(ds["Skenario"], ds[k], color=cols)
        a.bar_label(bars, fmt="%.2f" if k != "Energi_tahunan_rata2_MWh" else "%.0f", fontsize=8)
        a.set(title=ttl, ylabel=yl)
    fig.suptitle("Perbandingan skenario S1-S4 (S1 46 m vegtype_7; S2 69 m vegtype_7; S3 69 m vegtype_11; S4 69 m airportgrass)", fontsize=9)
    fig.savefig(dirs / "m1_06_perbandingan_skenario.png", dpi=dpi); plt.close(fig)

    # 6. seluruh 28 kombinasi
    d28 = res["df_28"]
    if not d28.empty:
        fig, ax = plt.subplots(1, 2, figsize=(12.5, 4.8))
        for a, (k, ttl, fmt) in zip(ax, [("Capacity_factor_persen", "Capacity factor (%) - 28 kombinasi", "%.1f"),
                                         ("Energi_tahunan_rata2_MWh", "Energi tahunan rata-rata (MWh) - 28 kombinasi", "%.0f")]):
            pv = d28.pivot(index="Permukaan", columns="Tinggi_hub_m", values=k).reindex(C.SURFACES)
            im = a.imshow(pv.values, cmap="viridis", aspect="auto")
            a.set_xticks(range(len(pv.columns))); a.set_xticklabels([f"{c} m" for c in pv.columns])
            a.set_yticks(range(len(pv.index))); a.set_yticklabels(pv.index); a.grid(False)
            for i in range(pv.shape[0]):
                for j in range(pv.shape[1]):
                    a.text(j, i, fmt % pv.values[i, j], ha="center", va="center", color="w", fontsize=8)
            a.set(title=ttl, xlabel="Tinggi hub"); fig.colorbar(im, ax=a, shrink=0.8)
        fig.savefig(dirs / "m1_07_sensitivitas_28_kombinasi.png", dpi=dpi); plt.close(fig)
        fig, ax = plt.subplots(figsize=(8.5, 4.5))
        for sfc in C.SURFACES:
            sub = d28[d28["Permukaan"] == sfc]
            ax.plot(sub["Tinggi_hub_m"], sub["Capacity_factor_persen"], marker="o", ms=4,
                    ls="--" if sfc == "vegtype_8" else "-", label=sfc)
        ax.set(title="Capacity factor terhadap tinggi hub dan jenis permukaan (vegtype_8 identik dengan vegtype_7)",
               xlabel="Tinggi hub (m)", ylabel="Capacity factor (%)"); ax.legend()
        fig.savefig(dirs / "m1_08_cf_vs_tinggi.png", dpi=dpi); plt.close(fig)
