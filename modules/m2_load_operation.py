"""MODUL 2 - Operasi PLTB terhadap beban (tanpa BESS).

Masukan: daya PLTB per jam dari Modul 1.
Beban : nilai jurnal (rata-rata 225,625 kW, puncak 1.005,38 kW, 5.415 kWh/hari) + PROFIL BEBAN SINTETIS
        (asumsi, bukan data pengukuran). Nilai jurnal TIDAK diubah.
Tidak ada perhitungan kapasitas BESS pada modul ini.
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import common as C
from .common import log

LOAD_CASES = ["Beban rata-rata (konstan)", "Beban puncak (konstan)", "Profil beban per jam (sintetis)"]
COL = {"S1": "#d95f02", "S2": "#1b9e77", "S3": "#7570b3", "S4": "#e7298a"}


# --------------------------------------------------------------------------- profil beban sintetis
def _circ_gauss(h: np.ndarray, mu: float, sigma: float) -> np.ndarray:
    d = np.abs(h - mu)
    d = np.minimum(d, 24.0 - d)  # jarak melingkar 24 jam
    return np.exp(-0.5 * (d / sigma) ** 2)


def build_load_profile(index_utc: pd.DatetimeIndex, cfg: dict) -> tuple[np.ndarray, dict]:
    """Profil beban per jam SINTETIS yang tetap konsisten dengan nilai jurnal.

    Langkah: bentuk harian (dua puncak + sedikit siang) x faktor hari (akhir pekan, musiman, derau)
    -> transformasi pangkat gamma dipilih (bisection) agar maksimum = beban puncak jurnal,
    rata-rata dinormalkan persis = beban rata-rata jurnal. Lantai beban = base_fraction x rata-rata.
    """
    L, P = cfg["load"], cfg["load"]["profile"]
    mean_kw, peak_kw = L["mean_kw"], L["peak_kw"]
    local = index_utc + pd.Timedelta(hours=cfg["data"]["utc_offset_hours"])
    h = local.hour.values.astype(float)
    shape = (P["morning_peak_weight"] * _circ_gauss(h, P["morning_peak_hour"], P["morning_peak_width_h"])
             + P["evening_peak_weight"] * _circ_gauss(h, P["evening_peak_hour"], P["evening_peak_width_h"])
             + P["midday_weight"] * _circ_gauss(h, P["midday_hour"], P["midday_width_h"]) + 0.15)
    rng = np.random.default_rng(P["seed"])
    day_id = (local.normalize() - local.normalize()[0]).days.values
    n_days = day_id.max() + 1
    day_noise = np.exp(P["day_noise_sigma"] * rng.standard_normal(n_days))[day_id]
    weekend = np.where(local.dayofweek.values >= 5, P["weekend_factor"], 1.0)
    seasonal = 1.0 + P["seasonal_amplitude"] * np.sin(2 * np.pi * (local.dayofyear.values - 80) / 365.25)
    hour_noise = np.exp(P["hour_noise_sigma"] * rng.standard_normal(len(h)))
    raw = shape * day_noise * weekend * seasonal * hour_noise

    f = float(P["base_fraction"])
    target_ratio = peak_kw / mean_kw

    def make(gamma):
        y = raw ** gamma
        y = y / y.mean()
        return f + (1.0 - f) * y  # rata-rata tetap 1 (karena y rata-rata 1)

    lo, hi = 0.2, 12.0
    if make(hi).max() < target_ratio:
        raise ValueError("Profil sintetis tidak mampu mencapai rasio puncak/rata-rata jurnal; ubah parameter profil.")
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if make(mid).max() < target_ratio:
            lo = mid
        else:
            hi = mid
    gamma = 0.5 * (lo + hi)
    prof = make(gamma)
    prof = prof * (mean_kw / prof.mean())  # rata-rata persis = jurnal
    # koreksi kecil numerik: skala ulang bagian di atas lantai agar maksimum persis puncak jurnal, rata-rata tetap
    floor = f * mean_kw
    for _ in range(30):
        prof = floor + (prof - floor) * ((peak_kw - floor) / (prof.max() - floor))
        prof = prof * (mean_kw / prof.mean())
        if abs(prof.max() - peak_kw) < 1e-6:
            break
    info = {"gamma": gamma, "rata2_kW": float(prof.mean()), "maks_kW": float(prof.max()), "min_kW": float(prof.min()),
            "energi_harian_rata2_kWh": float(prof.mean() * 24), "load_factor": float(prof.mean() / prof.max())}
    return prof, info


# --------------------------------------------------------------------------- metrik surplus/defisit
def _episodes(mask: np.ndarray) -> tuple[int, float, int]:
    """Jumlah episode, rata-rata durasi (jam), durasi terpanjang (jam) dari deret boolean per jam."""
    if not mask.any():
        return 0, 0.0, 0
    m = np.concatenate(([False], mask, [False])).astype(np.int8)
    d = np.diff(m)
    starts, ends = np.where(d == 1)[0], np.where(d == -1)[0]
    dur = ends - starts
    return int(len(dur)), float(dur.mean()), int(dur.max())


def _ramp(p: np.ndarray) -> np.ndarray:
    """Ramp rate [kW/jam] = (P(t) - P(t-1)) / dt, dt = 1 jam. Jam pertama = NaN (tidak ada t-1)."""
    r = np.empty_like(p, dtype=float)
    r[0] = np.nan
    r[1:] = np.diff(p) / 1.0
    return r


def _case_metrics(scn, case, p, load, rated):
    dP = p - load
    sur, dfc = np.clip(dP, 0, None), np.clip(-dP, 0, None)
    used = np.minimum(p, load)
    n_s, md_s, mx_s = _episodes(dP > 0)
    n_d, md_d, mx_d = _episodes(dP < 0)
    yrs = len(p) / 8766.0
    return {
        "Skenario": scn, "Kasus_beban": case,
        "Energi_PLTB_MWh_per_tahun": p.sum() / 1e3 / yrs, "Energi_beban_MWh_per_tahun": load.sum() / 1e3 / yrs,
        "Rasio_energi_PLTB_terhadap_beban_persen": 100 * p.sum() / load.sum(),
        "Kontribusi_langsung_PLTB_persen": 100 * used.sum() / load.sum(),
        "Energi_surplus_MWh_per_tahun": sur.sum() / 1e3 / yrs, "Energi_defisit_MWh_per_tahun": dfc.sum() / 1e3 / yrs,
        "Jam_surplus_persen": 100 * float((dP > 0).mean()), "Jam_defisit_persen": 100 * float((dP < 0).mean()),
        "Episode_surplus_per_tahun": n_s / yrs, "Durasi_rata2_surplus_jam": md_s, "Durasi_maks_surplus_jam": mx_s,
        "Episode_defisit_per_tahun": n_d / yrs, "Durasi_rata2_defisit_jam": md_d, "Durasi_maks_defisit_jam": mx_d,
        "Surplus_maks_kW": float(sur.max()), "Defisit_maks_kW": float(dfc.max()),
        "Daya_PLTB_rata2_kW": float(p.mean()), "Beban_rata2_kW": float(load.mean()),
    }


# --------------------------------------------------------------------------- jalankan
def run(cfg: dict, m1: dict | None = None) -> dict:
    log("\n=== MODUL 2: OPERASI PLTB TERHADAP BEBAN ===")
    st = C.load_state(cfg, "m1_state")
    if st is None:
        raise FileNotFoundError("Hasil Modul 1 belum ada. Jalankan Modul 1 dulu (atau gunakan --modul all).")
    idx = pd.DatetimeIndex(pd.to_datetime(st["timestamps"]))
    names = [str(n) for n in st["names"]]
    meta = C.load_json(cfg, "m1_meta")
    if meta.get("signature") != C.input_signature(cfg, "m1"):
        raise ValueError("Hasil Modul 1 tersimpan dibuat dengan parameter berbeda (skenario/turbin). Jalankan Modul 1 lagi atau gunakan --modul all.")
    rated = meta["rated_kw"]
    main = cfg.get("main_scenario", "S2")
    if main not in names:
        raise ValueError(f"main_scenario '{main}' tidak ada di hasil Modul 1 ({names}).")
    P = {n: st[f"p_{n}"] for n in names}
    L = cfg["load"]

    profile, pinfo = build_load_profile(idx, cfg)
    loads = {LOAD_CASES[0]: np.full(len(idx), L["mean_kw"]),
             LOAD_CASES[1]: np.full(len(idx), L["peak_kw"]),
             LOAD_CASES[2]: profile}
    log(f"   Profil beban SINTETIS: rata2={pinfo['rata2_kW']:.3f} kW, maks={pinfo['maks_kW']:.2f} kW, "
        f"min={pinfo['min_kW']:.1f} kW, energi harian={pinfo['energi_harian_rata2_kWh']:.1f} kWh/hari")

    # ---- metrik semua skenario x kasus beban
    rows = [_case_metrics(n, c, P[n], loads[c], rated) for n in names for c in LOAD_CASES]
    df_cases = pd.DataFrame(rows)

    # ---- ramp rate
    ramp_rows, ramps = [], {}
    thr = cfg["operation"]["ramp_threshold_fraction_rated_per_h"] * rated
    for n in names:
        r = _ramp(P[n]); ramps[n] = r; a = np.abs(r[1:])
        ramp_rows.append({
            "Objek": f"PLTB {n}", "Ramp_naik_maks_kW_per_jam": float(np.nanmax(r)), "Ramp_turun_maks_kW_per_jam": float(np.nanmin(r)),
            "Rata2_abs_kW_per_jam": float(a.mean()), "P95_abs_kW_per_jam": float(np.percentile(a, 95)),
            "Std_kW_per_jam": float(np.nanstd(r)), "Maks_abs_persen_nominal_per_jam": float(100 * a.max() / rated),
            f"Jam_ramp_abs_lebih_dari_{int(cfg['operation']['ramp_threshold_fraction_rated_per_h'] * 100)}persen_nominal_per_jam_persen": float(100 * (a > thr).mean()),
        })
    rl = _ramp(profile); al = np.abs(rl[1:])
    ramp_rows.append({"Objek": "Beban sintetis", "Ramp_naik_maks_kW_per_jam": float(np.nanmax(rl)),
                      "Ramp_turun_maks_kW_per_jam": float(np.nanmin(rl)), "Rata2_abs_kW_per_jam": float(al.mean()),
                      "P95_abs_kW_per_jam": float(np.percentile(al, 95)), "Std_kW_per_jam": float(np.nanstd(rl)),
                      "Maks_abs_persen_nominal_per_jam": float(100 * al.max() / rated),
                      f"Jam_ramp_abs_lebih_dari_{int(cfg['operation']['ramp_threshold_fraction_rated_per_h'] * 100)}persen_nominal_per_jam_persen": float(100 * (al > thr).mean())})
    df_ramp = pd.DataFrame(ramp_rows)

    # ---- evaluasi satu turbin vs beban rata-rata dan puncak
    eval_rows = []
    for n in names:
        p = P[n]
        eval_rows.append({
            "Skenario": n, "Daya_nominal_kW": rated,
            "Nominal/Beban_rata2": rated / L["mean_kw"], "Nominal/Beban_puncak": rated / L["peak_kw"],
            "Kekurangan_pada_nominal_vs_puncak_kW": max(0.0, L["peak_kw"] - rated),
            "Jam_P>=beban_rata2_persen": 100 * float((p >= L["mean_kw"]).mean()),
            "Jam_P>=beban_puncak_persen": 100 * float((p >= L["peak_kw"]).mean()),
            "Daya_rata2_PLTB_kW": float(p.mean()),
            "Daya_rata2_PLTB/Beban_rata2_persen": 100 * float(p.mean()) / L["mean_kw"],
            "Kapasitas_efektif_P95_kW": float(np.percentile(p, 95)),
        })
    df_eval = pd.DataFrame(eval_rows)

    # ---- tabel energi & daya (skenario utama, profil per jam) dan per tahun
    prof_df = pd.Series(profile, index=idx)
    p_main = pd.Series(P[main], index=idx)
    yearly = pd.DataFrame({
        "Energi_PLTB_MWh": p_main.resample("YS").sum() / 1e3, "Energi_beban_MWh": prof_df.resample("YS").sum() / 1e3,
        "Energi_surplus_MWh": np.clip(p_main - prof_df, 0, None).resample("YS").sum() / 1e3,
        "Energi_defisit_MWh": np.clip(prof_df - p_main, 0, None).resample("YS").sum() / 1e3,
        "Energi_langsung_PLTB_MWh": np.minimum(p_main, prof_df).resample("YS").sum() / 1e3})
    yearly["Kontribusi_langsung_persen"] = 100 * yearly["Energi_langsung_PLTB_MWh"] / yearly["Energi_beban_MWh"]
    yearly.index = yearly.index.year; yearly.index.name = "Tahun_UTC"
    monthly = pd.DataFrame({"PLTB": p_main.resample("MS").sum() / 1e3, "Beban": prof_df.resample("MS").sum() / 1e3,
                            "Langsung": np.minimum(p_main, prof_df).resample("MS").sum() / 1e3})
    mclim = monthly.groupby(monthly.index.month).mean()
    mclim["Kontribusi_langsung_persen"] = 100 * mclim["Langsung"] / mclim["Beban"]
    mclim.insert(0, "Bulan", C.MONTH_NAMES); mclim.columns = ["Bulan", "Energi_PLTB_MWh_per_bulan", "Energi_beban_MWh_per_bulan",
                                                             "Energi_langsung_MWh_per_bulan", "Kontribusi_langsung_persen"]

    # ---- profil harian rata-rata (jam lokal)
    local_h = ((idx + pd.Timedelta(hours=cfg["data"]["utc_offset_hours"])).hour).values
    diurnal = pd.DataFrame({"Jam_lokal_WITA": np.arange(24),
                            "Beban_rata2_kW": [profile[local_h == k].mean() for k in range(24)],
                            "PLTB_rata2_kW": [P[main][local_h == k].mean() for k in range(24)]})
    diurnal["Beban_P95_kW"] = [np.percentile(profile[local_h == k], 95) for k in range(24)]

    # ---- catatan konsistensi data jurnal (tidak ada koreksi diam-diam)
    notes = _consistency_notes(cfg, pinfo, rated, idx)

    # ---- titik operasi + besar gangguan untuk Modul 3 (dari hasil Modul 2)
    rp = ramps[main][1:]
    pct = cfg["frequency"]["disturbance_percentile"]
    op = {
        "signature": C.input_signature(cfg, "m2"),
        "skenario_utama": main, "kasus_beban": LOAD_CASES[2],
        "beban_rata2_kW": float(profile.mean()), "beban_puncak_kW": float(profile.max()),
        "pltb_rata2_kW": float(P[main].mean()),
        "pltb_langsung_rata2_kW": float(np.minimum(P[main], profile).mean()),
        "pltb_langsung_pada_jam_beban_rata2": float(np.minimum(P[main], profile)[(profile > 0.8 * profile.mean()) & (profile < 1.2 * profile.mean())].mean()),
        "smr_titik_operasi_kW": float(profile.mean() - np.minimum(P[main], profile).mean()),
        "persentil": pct,
        "pltb_ramp_naik_pXX_kW_per_jam": float(np.percentile(rp[rp > 0], pct)),
        "pltb_ramp_turun_pXX_kW_per_jam": float(np.percentile(-rp[rp < 0], pct)),
        "beban_ramp_naik_pXX_kW_per_jam": float(np.percentile(rl[1:][rl[1:] > 0], pct)),
        "beban_ramp_turun_pXX_kW_per_jam": float(np.percentile(-rl[1:][rl[1:] < 0], pct)),
    }
    C.save_json(cfg, "m2_operating_point", op)
    log(f"   Titik operasi untuk Modul 3: beban={op['beban_rata2_kW']:.1f} kW, PLTB langsung={op['pltb_langsung_rata2_kW']:.1f} kW, "
        f"SMR={op['smr_titik_operasi_kW']:.1f} kW; ramp P{pct} PLTB naik/turun = "
        f"{op['pltb_ramp_naik_pXX_kW_per_jam']:.0f}/{op['pltb_ramp_turun_pXX_kW_per_jam']:.0f} kW/jam")

    # ---- simpan CSV
    C.save_table(cfg, df_cases.round(5), "m2_ringkasan_semua_skenario_kasus_beban")
    C.save_table(cfg, df_ramp.round(4), "m2_ramp_rate_ringkasan")
    C.save_table(cfg, df_eval.round(4), "m2_evaluasi_satu_turbin")
    C.save_table(cfg, yearly.reset_index().round(4), "m2_energi_tahunan_skenario_utama")
    C.save_table(cfg, mclim.round(4), "m2_energi_bulanan_klimatologi_skenario_utama")
    C.save_table(cfg, diurnal.round(4), "m2_profil_harian_rata2")
    C.save_table(cfg, pd.DataFrame(notes), "m2_catatan_konsistensi_data_jurnal")
    hourly = pd.DataFrame({"Timestamp_UTC": idx, "Jam_lokal_WITA": local_h, "P_PLTB_kW": P[main], "Beban_sintetis_kW": profile})
    hourly["Delta_P_kW"] = hourly["P_PLTB_kW"] - hourly["Beban_sintetis_kW"]
    hourly["Surplus_kW"] = hourly["Delta_P_kW"].clip(lower=0); hourly["Defisit_kW"] = (-hourly["Delta_P_kW"]).clip(lower=0)
    hourly["Kontribusi_langsung_persen"] = 100 * np.minimum(hourly["P_PLTB_kW"], hourly["Beban_sintetis_kW"]) / hourly["Beban_sintetis_kW"]
    hourly["Ramp_PLTB_kW_per_jam"] = ramps[main]; hourly["Ramp_beban_kW_per_jam"] = rl
    hourly.to_csv(C.output_dirs(cfg)["csv"] / f"m2_hourly_operasi_{main}.csv", index=False, float_format="%.4f")
    C.save_state(cfg, "m2_state", timestamps=idx.values.astype("datetime64[ns]"), profile=profile)

    res = {"idx": idx, "P": P, "loads": loads, "profile": profile, "pinfo": pinfo, "df_cases": df_cases, "df_ramp": df_ramp,
           "df_eval": df_eval, "yearly": yearly, "mclim": mclim, "diurnal": diurnal, "notes": notes, "op": op,
           "hourly": hourly, "ramps": ramps, "rl": rl, "main": main, "rated": rated}
    make_plots(cfg, res)
    log("   Modul 2 selesai.")
    return res


def _consistency_notes(cfg, pinfo, rated, idx) -> list[dict]:
    L = cfg["load"]
    e365 = L["energy_daily_kwh"] * 365 / 1e3
    notes = [
        {"No": 1, "Topik": "Energi tahunan vs harian",
         "Catatan": f"5.415 kWh/hari x 365 = {e365:.3f} MWh/tahun; nilai jurnal {L['energy_annual_mwh']:.0f} MWh/tahun "
                    f"(selisih {abs(e365 - L['energy_annual_mwh']):.3f} MWh = {100 * abs(e365 - L['energy_annual_mwh']) / L['energy_annual_mwh']:.3f}%). Konsisten (pembulatan). Nilai jurnal tidak diubah."},
        {"No": 2, "Topik": "Beban rata-rata",
         "Catatan": f"5.415 kWh/hari / 24 jam = {L['energy_daily_kwh'] / 24:.3f} kW, sama dengan beban rata-rata jurnal {L['mean_kw']} kW."},
        {"No": 3, "Topik": "Faktor beban",
         "Catatan": f"Beban rata-rata/puncak = {L['mean_kw'] / L['peak_kw'] * 100:.2f}% (puncak {L['peak_kw'] / L['mean_kw']:.2f}x rata-rata). "
                    "Rasio ini sangat 'runcing'; profil sintetis dipaksa mengikutinya sehingga puncak harian tertinggi jarang terjadi."},
        {"No": 4, "Topik": "Kapasitas turbin vs beban puncak",
         "Catatan": f"Satu turbin {rated:.0f} kW tidak dapat memenuhi beban puncak {L['peak_kw']} kW sendirian; kekurangan pada daya nominal penuh = {L['peak_kw'] - rated:.2f} kW."},
        {"No": 5, "Topik": "Tahun kabisat",
         "Catatan": f"Rata-rata beban pada profil sintetis menghasilkan {pinfo['rata2_kW'] * 8766 / 1e3:.1f} MWh/tahun (8.766 jam/tahun rata-rata); "
                    "tahun kabisat (8.784 jam) sedikit lebih besar daripada 1.976 MWh. Ini efek kalender, bukan koreksi."},
        {"No": 6, "Topik": "Populasi",
         "Catatan": f"Populasi {L['population_min']:,}-{L['population_max']:,} jiwa -> {L['energy_daily_kwh'] / L['population_max']:.2f}-{L['energy_daily_kwh'] / L['population_min']:.2f} kWh/orang/hari. "
                    "Dicantumkan apa adanya; tidak dipakai dalam perhitungan."},
        {"No": 7, "Topik": "Profil beban SINTETIS",
         "Catatan": "Data beban per jam aktual belum tersedia. Profil per jam dibangun (parameter di config.json) agar rata-rata dan maksimum persis sama dengan jurnal. BUKAN data pengukuran."},
        {"No": 8, "Topik": "Basis energi",
         "Catatan": "Energi PLTB adalah energi BRUTO (rugi-rugi belum dimodelkan). BESS tidak dihitung pada program ini."},
    ]
    return notes


# --------------------------------------------------------------------------- grafik
def make_plots(cfg: dict, res: dict) -> None:
    plt.rcParams.update({"font.size": 9.5, "axes.grid": True, "grid.alpha": 0.3, "axes.spines.top": False,
                         "axes.spines.right": False, "figure.constrained_layout.use": True})
    dirs = C.output_dirs(cfg)["grafik"]; dpi = cfg["plots"]["dpi"]
    idx, P, main, rated, prof = res["idx"], res["P"], res["main"], res["rated"], res["profile"]
    L = cfg["load"]
    t0 = pd.Timestamp(cfg["plots"]["zoom_start"]); t1 = t0 + pd.Timedelta(days=cfg["plots"]["zoom_days"])
    win = (idx >= t0) & (idx < t1)

    # 1. daya PLTB dan beban
    fig, ax = plt.subplots(2, 1, figsize=(11, 7.5))
    ax[0].plot(idx[win], P[main][win], color="#1b9e77", lw=1.3, label=f"PLTB {main} ({rated:.0f} kW nominal)")
    ax[0].plot(idx[win], prof[win], color="#e6550d", lw=1.3, label="Beban sintetis per jam (ASUMSI)")
    ax[0].axhline(L["mean_kw"], color="k", ls="--", lw=0.9, label=f"Beban rata-rata jurnal {L['mean_kw']} kW")
    ax[0].axhline(L["peak_kw"], color="r", ls=":", lw=1.1, label=f"Beban puncak jurnal {L['peak_kw']} kW")
    ax[0].set(title=f"Daya PLTB vs beban, {t0.date()} s.d. {t1.date()} (UTC)", ylabel="Daya (kW)", xlabel="Waktu (UTC)")
    ax[0].legend(ncol=2, fontsize=8)
    d = res["diurnal"]
    ax[1].plot(d["Jam_lokal_WITA"], d["Beban_rata2_kW"], color="#e6550d", marker="o", ms=3, label="Beban sintetis rata-rata")
    ax[1].fill_between(d["Jam_lokal_WITA"], d["Beban_rata2_kW"], d["Beban_P95_kW"], color="#e6550d", alpha=0.15, label="Beban hingga persentil-95")
    ax[1].plot(d["Jam_lokal_WITA"], d["PLTB_rata2_kW"], color="#1b9e77", marker="s", ms=3, label=f"PLTB {main} rata-rata")
    ax[1].set(title="Profil harian rata-rata (jam lokal WITA = UTC+8)", xlabel="Jam lokal (WITA)", ylabel="Daya (kW)")
    ax[1].set_xticks(range(0, 24, 2)); ax[1].legend(fontsize=8)
    fig.savefig(dirs / "m2_01_daya_pltb_dan_beban.png", dpi=dpi); plt.close(fig)

    # 2. surplus dan defisit
    h = res["hourly"]
    fig, ax = plt.subplots(2, 1, figsize=(11, 7.5))
    ax[0].fill_between(idx[win], 0, h["Surplus_kW"].values[win], color="#2ca25f", label="Surplus (PLTB > beban)")
    ax[0].fill_between(idx[win], 0, -h["Defisit_kW"].values[win], color="#de2d26", label="Defisit (PLTB < beban)")
    ax[0].axhline(0, color="k", lw=0.6)
    ax[0].set(title=f"Selisih daya dP = P_PLTB - P_beban, skenario {main}, {t0.date()} s.d. {t1.date()} (UTC)",
              ylabel="dP (kW)", xlabel="Waktu (UTC)"); ax[0].legend(fontsize=8)
    mc = res["mclim"]; x = np.arange(12)
    sur_m = h.set_index("Timestamp_UTC")["Surplus_kW"].resample("MS").sum(); def_m = h.set_index("Timestamp_UTC")["Defisit_kW"].resample("MS").sum()
    sur_c = sur_m.groupby(sur_m.index.month).mean() / 1e3; def_c = def_m.groupby(def_m.index.month).mean() / 1e3
    ax[1].bar(x - 0.2, sur_c.values, 0.4, color="#2ca25f", label="Energi surplus"); ax[1].bar(x + 0.2, def_c.values, 0.4, color="#de2d26", label="Energi defisit")
    ax[1].set_xticks(x); ax[1].set_xticklabels(C.MONTH_NAMES)
    ax[1].set(title="Energi surplus dan defisit bulanan rata-rata 2001-2025 (profil beban sintetis, tanpa BESS)", ylabel="Energi (MWh/bulan)")
    ax[1].legend(fontsize=8)
    fig.savefig(dirs / "m2_02_surplus_defisit.png", dpi=dpi); plt.close(fig)

    # 3. ramp rate
    fig, ax = plt.subplots(1, 2, figsize=(11.5, 4.3))
    r = res["ramps"][main]
    ax[0].plot(idx[win], r[win], color="#7570b3", lw=1.1, label=f"Ramp PLTB {main}")
    ax[0].plot(idx[win], res["rl"][win], color="#e6550d", lw=1.0, alpha=0.8, label="Ramp beban sintetis")
    ax[0].axhline(0, color="k", lw=0.6)
    ax[0].set(title=f"Ramp rate per jam, {t0.date()} s.d. {t1.date()}", ylabel="Ramp rate (kW/jam)", xlabel="Waktu (UTC)")
    ax[0].legend(fontsize=8); ax[0].tick_params(axis="x", rotation=30)
    for n in P:
        rr = res["ramps"][n][1:]
        ax[1].hist(rr, bins=120, range=(-rated, rated), histtype="step", color=COL.get(n), label=n, density=True)
    ax[1].set_yscale("log")
    ax[1].set(title="Distribusi ramp rate PLTB (skala log)", xlabel="Ramp rate (kW/jam)", ylabel="Kerapatan"); ax[1].legend(fontsize=8)
    fig.savefig(dirs / "m2_03_ramp_rate.png", dpi=dpi); plt.close(fig)

    # 4. kontribusi PLTB terhadap beban
    dc = res["df_cases"]
    fig, ax = plt.subplots(1, 2, figsize=(11.5, 4.5))
    cases = LOAD_CASES; w = 0.25; xs = np.arange(len(P))
    for i, c in enumerate(cases):
        vals = [dc[(dc.Skenario == n) & (dc.Kasus_beban == c)]["Kontribusi_langsung_PLTB_persen"].iloc[0] for n in P]
        b = ax[0].bar(xs + (i - 1) * w, vals, w, label=c); ax[0].bar_label(b, fmt="%.1f", fontsize=7)
    ax[0].set_xticks(xs); ax[0].set_xticklabels(list(P))
    ax[0].set(title="Kontribusi langsung PLTB terhadap energi beban", ylabel="% energi beban"); ax[0].legend(fontsize=7.5)
    ax[1].bar(x - 0.2, mc["Energi_beban_MWh_per_bulan"].values, 0.4, color="#fdae6b", label="Energi beban")
    ax[1].bar(x + 0.2, mc["Energi_langsung_MWh_per_bulan"].values, 0.4, color="#31a354", label="Energi PLTB yang langsung terpakai")
    ax[1].set_xticks(x); ax[1].set_xticklabels(C.MONTH_NAMES)
    ax[1].set(title=f"Skenario {main}, profil beban sintetis (rata-rata 2001-2025)", ylabel="Energi (MWh/bulan)"); ax[1].legend(fontsize=8)
    fig.savefig(dirs / "m2_04_kontribusi_pltb.png", dpi=dpi); plt.close(fig)

    # 5. evaluasi satu turbin terhadap beban rata2 dan puncak (kurva durasi)
    fig, ax = plt.subplots(figsize=(8.5, 4.6))
    for n in P:
        srt = np.sort(P[n])[::-1]
        ax.plot(100 * np.arange(len(srt)) / len(srt), srt, color=COL.get(n), label=n)
    ax.axhline(L["mean_kw"], color="k", ls="--", lw=1, label=f"Beban rata-rata {L['mean_kw']} kW")
    ax.axhline(L["peak_kw"], color="r", ls=":", lw=1.2, label=f"Beban puncak {L['peak_kw']} kW (di atas nominal {rated:.0f} kW)")
    ax.set(title="Kurva durasi daya PLTB terhadap beban rata-rata dan puncak jurnal", xlabel="Persentase waktu daya terlampaui (%)", ylabel="Daya (kW)")
    ax.legend(fontsize=8)
    fig.savefig(dirs / "m2_05_evaluasi_turbin_vs_beban.png", dpi=dpi); plt.close(fig)
