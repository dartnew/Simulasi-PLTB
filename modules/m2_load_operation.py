"""Modul 2: Analisis operasi PLTB terhadap beban, ramp rate, dan titik operasi Modul 3."""

from __future__ import annotations

import gzip
from typing import Any
import numpy as np
import pandas as pd

from .common import CSV_DIR, MONTH_NAMES, ROOT, ensure_dirs, save_csv
from .hybrid import hybrid_summary

LOAD_CASES = [
    "Beban rata-rata (konstan)",
    "Beban puncak (konstan)",
    "Profil beban per jam (sintetis)",
]


def _circ_gauss(h: np.ndarray | float, mu: float, sigma: float) -> np.ndarray | float:
    d = np.abs(h - mu)
    d = np.minimum(d, 24.0 - d)
    return np.exp(-0.5 * (d / sigma) ** 2)


def build_load_profile(cfg: dict[str, Any], timestamps: pd.Series) -> np.ndarray:
    """Bangun profil beban sintetis per jam yang menjaga rata-rata dan puncak target."""
    L = cfg["load"]
    P = L["profile"]
    mean_target = float(L["mean_kw"])
    peak_target = float(L["peak_kw"])
    base_frac = float(P["base_fraction"])
    seed = int(P["seed"])

    # Gunakan profil cache bawaan jika parameter beban identik dengan default
    default_bin = ROOT / "public" / "data" / "load_default.zbin"
    if (
        default_bin.exists()
        and abs(mean_target - 225.625) < 1e-6
        and abs(peak_target - 1005.38) < 1e-4
        and abs(base_frac - 0.3) < 1e-6
        and seed == 20260101
    ):
        with gzip.open(default_bin, "rb") as f:
            raw = f.read()
        arr = np.frombuffer(raw, dtype="<f4").astype(np.float64)
        if len(arr) == len(timestamps):
            return arr

    offset_h = int(cfg.get("data", {}).get("utc_offset_hours", 8))
    local_ts = timestamps + pd.Timedelta(hours=offset_h)
    hours = local_ts.dt.hour.to_numpy(dtype=np.float64)
    dow = local_ts.dt.dayofweek.to_numpy()
    doy = local_ts.dt.dayofyear.to_numpy(dtype=np.float64)

    shape = (
        float(P["morning_peak_weight"]) * _circ_gauss(hours, float(P["morning_peak_hour"]), float(P["morning_peak_width_h"]))
        + float(P["evening_peak_weight"]) * _circ_gauss(hours, float(P["evening_peak_hour"]), float(P["evening_peak_width_h"]))
        + float(P["midday_weight"]) * _circ_gauss(hours, float(P["midday_hour"]), float(P["midday_width_h"]))
        + 0.15
    )

    rng = np.random.default_rng(seed)
    n = len(timestamps)
    day_ids = (local_ts.dt.floor("D") - local_ts.dt.floor("D").iloc[0]).dt.days.to_numpy()
    n_days = int(day_ids.max()) + 1
    day_noise = np.exp(float(P["day_noise_sigma"]) * rng.standard_normal(n_days))[day_ids]
    weekend = np.where(dow >= 5, float(P["weekend_factor"]), 1.0)
    seasonal = 1.0 + float(P["seasonal_amplitude"]) * np.sin(2.0 * np.pi * (doy - 80.0) / 365.25)
    hour_noise = np.exp(float(P["hour_noise_sigma"]) * rng.standard_normal(n))
    raw = shape * day_noise * weekend * seasonal * hour_noise

    target_ratio = peak_target / mean_target
    lo, hi = 0.2, 12.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        tmp = raw ** mid
        mx = float(np.max(base_frac + (1.0 - base_frac) * tmp / np.mean(tmp)))
        if mx < target_ratio:
            lo = mid
        else:
            hi = mid
    gamma = 0.5 * (lo + hi)

    prof = raw ** gamma
    prof = (base_frac + (1.0 - base_frac) * (prof / np.mean(prof))) * mean_target
    floor = base_frac * mean_target
    for _ in range(30):
        mx = float(np.max(prof))
        if mx <= floor:
            break
        prof = floor + (prof - floor) * ((peak_target - floor) / (mx - floor))
        prof *= mean_target / np.mean(prof)
        if abs(mx - peak_target) < 1e-4:
            break
    return prof


def _episodes(mask: np.ndarray) -> tuple[int, float, int]:
    padded = np.concatenate([[0], mask.astype(np.int8), [0]])
    diff = np.diff(padded)
    starts = np.where(diff == 1)[0]
    ends = np.where(diff == -1)[0]
    if len(starts) == 0:
        return 0, 0.0, 0
    durs = ends - starts
    return int(len(durs)), float(np.mean(durs)), int(np.max(durs))


def run(cfg: dict[str, Any], m1: dict[str, Any], on_log: Any = None) -> dict[str, Any]:
    ensure_dirs()
    if on_log:
        on_log("=== MODUL 2: OPERASI PLTB TERHADAP BEBAN ===")

    main = cfg["main_scenario"]
    ts = m1["timestamps"]
    n_hours = len(ts)
    yrs = n_hours / 8766.0
    p_main = np.asarray(m1["scen"][main]["p"], dtype=np.float64)
    rated = float(m1["rated_kw"])
    L = cfg["load"]
    profile = build_load_profile(cfg, ts)

    mean_prof = float(np.mean(profile))
    max_prof = float(np.max(profile))
    min_prof = float(np.min(profile))
    if on_log:
        on_log(
            f"   Profil beban SINTETIS: rata2={mean_prof:.3f} kW, maks={max_prof:.2f} kW, "
            f"min={min_prof:.1f} kW, energi harian={mean_prof * 24.0:.1f} kWh/hari"
        )

    case_rows: list[dict[str, Any]] = []
    for cname in LOAD_CASES:
        if cname == LOAD_CASES[0]:
            load_arr = np.full(n_hours, float(L["mean_kw"]), dtype=np.float64)
        elif cname == LOAD_CASES[1]:
            load_arr = np.full(n_hours, float(L["peak_kw"]), dtype=np.float64)
        else:
            load_arr = profile

        dp = p_main - load_arr
        sur = np.maximum(dp, 0.0)
        dfn = np.maximum(-dp, 0.0)
        used = np.minimum(p_main, load_arr)
        es_n, es_m, es_mx = _episodes(dp > 0)
        ed_n, ed_m, ed_mx = _episodes(dp < 0)
        sum_l = float(np.sum(load_arr))
        case_rows.append(
            {
                "Skenario": main,
                "Kasus_beban": cname,
                "Energi_PLTB_MWh_per_tahun": float(np.sum(p_main) / 1000.0 / yrs),
                "Energi_beban_MWh_per_tahun": sum_l / 1000.0 / yrs,
                "Rasio_energi_PLTB_terhadap_beban_persen": 100.0 * float(np.sum(p_main)) / sum_l,
                "Kontribusi_langsung_PLTB_persen": 100.0 * float(np.sum(used)) / sum_l,
                "Energi_surplus_MWh_per_tahun": float(np.sum(sur) / 1000.0 / yrs),
                "Energi_defisit_MWh_per_tahun": float(np.sum(dfn) / 1000.0 / yrs),
                "Jam_surplus_persen": float(np.mean(dp > 0) * 100.0),
                "Jam_defisit_persen": float(np.mean(dp < 0) * 100.0),
                "Episode_surplus_per_tahun": es_n / yrs,
                "Durasi_rata2_surplus_jam": es_m,
                "Durasi_maks_surplus_jam": es_mx,
                "Episode_defisit_per_tahun": ed_n / yrs,
                "Durasi_rata2_defisit_jam": ed_m,
                "Durasi_maks_defisit_jam": ed_mx,
                "Surplus_maks_kW": float(np.max(sur)),
                "Defisit_maks_kW": float(np.max(dfn)),
            }
        )

    df_cases = pd.DataFrame(case_rows)
    save_csv(df_cases, CSV_DIR / "m2_ringkasan_semua_skenario_kasus_beban.csv")

    ramp_p = np.zeros(n_hours, dtype=np.float64)
    ramp_l = np.zeros(n_hours, dtype=np.float64)
    ramp_p[1:] = np.diff(p_main)
    ramp_l[1:] = np.diff(profile)

    thr_frac = float(cfg["operation"]["ramp_threshold_fraction_rated_per_h"])
    thr = thr_frac * rated

    def _ramp_row(obj: str, arr: np.ndarray) -> dict[str, Any]:
        r = arr[1:]
        ar = np.abs(r)
        return {
            "Objek": obj,
            "Ramp_naik_maks_kW_per_jam": float(np.max(r)),
            "Ramp_turun_maks_kW_per_jam": float(np.min(r)),
            "Rata2_abs_kW_per_jam": float(np.mean(ar)),
            "P95_abs_kW_per_jam": float(np.percentile(ar, 95)),
            "Std_kW_per_jam": float(np.std(r)),
            "Maks_abs_persen_nominal_per_jam": float(100.0 * np.max(ar) / rated),
            f"Jam_ramp_abs_lebih_dari_{round(thr_frac * 100)}persen": float(np.mean(ar > thr) * 100.0),
        }

    df_ramp = pd.DataFrame([_ramp_row(f"PLTB {main}", ramp_p), _ramp_row("Beban sintetis", ramp_l)])
    save_csv(df_ramp, CSV_DIR / "m2_ramp_rate_ringkasan.csv")

    counts_h, edges_h = np.histogram(ramp_p[1:], bins=80, range=(-rated, rated), density=True)
    ramp_hist = {
        "centers": (0.5 * (edges_h[:-1] + edges_h[1:])).tolist(),
        "density": counts_h.tolist(),
    }

    df_eval = pd.DataFrame(
        [
            {
                "Skenario": main,
                "Daya_nominal_kW": rated,
                "Nominal/Beban_rata2": rated / float(L["mean_kw"]),
                "Nominal/Beban_puncak": rated / float(L["peak_kw"]),
                "Kekurangan_pada_nominal_vs_puncak_kW": max(0.0, float(L["peak_kw"]) - rated),
                "Jam_P>=beban_rata2_persen": float(np.mean(p_main >= float(L["mean_kw"])) * 100.0),
                "Jam_P>=beban_puncak_persen": float(np.mean(p_main >= float(L["peak_kw"])) * 100.0),
                "Daya_rata2_PLTB_kW": float(np.mean(p_main)),
                "Daya_rata2_PLTB/Beban_rata2_persen": float(100.0 * np.mean(p_main) / float(L["mean_kw"])),
                "Kapasitas_efektif_P95_kW": float(np.percentile(p_main, 95)),
            }
        ]
    )
    save_csv(df_eval, CSV_DIR / "m2_evaluasi_satu_turbin.csv")

    # Diurnal & klimatologi bulanan
    offset_h = int(cfg.get("data", {}).get("utc_offset_hours", 8))
    local_ts = ts + pd.Timedelta(hours=offset_h)
    df_op = pd.DataFrame(
        {
            "month": ts.dt.month,
            "local_h": local_ts.dt.hour,
            "p": p_main,
            "load": profile,
            "direct": np.minimum(p_main, profile),
            "surplus": np.maximum(p_main - profile, 0.0),
            "defisit": np.maximum(profile - p_main, 0.0),
        }
    )

    m_agg = df_op.groupby("month", as_index=False).sum(numeric_only=True)
    monthly_clim = pd.DataFrame(
        {
            "Bulan": [MONTH_NAMES[int(m) - 1] for m in m_agg["month"]],
            "Energi_PLTB_MWh_per_bulan": m_agg["p"] / 25.0 / 1000.0,
            "Energi_beban_MWh_per_bulan": m_agg["load"] / 25.0 / 1000.0,
            "Energi_langsung_MWh_per_bulan": m_agg["direct"] / 25.0 / 1000.0,
            "Surplus_MWh_per_bulan": m_agg["surplus"] / 25.0 / 1000.0,
            "Defisit_MWh_per_bulan": m_agg["defisit"] / 25.0 / 1000.0,
        }
    )
    save_csv(monthly_clim, CSV_DIR / "m2_energi_bulanan_klimatologi_skenario_utama.csv")

    d_agg = df_op.groupby("local_h", as_index=False).agg(
        Beban_rata2_kW=("load", "mean"),
        Beban_P95_kW=("load", lambda x: float(np.percentile(x, 95))),
        PLTB_rata2_kW=("p", "mean"),
    ).rename(columns={"local_h": "Jam_lokal_WITA"})
    save_csv(d_agg, CSV_DIR / "m2_profil_harian_rata2.csv")

    pct = int(cfg["frequency"]["disturbance_percentile"])
    rp_up = ramp_p[1:][ramp_p[1:] > 0]
    rp_dn = -ramp_p[1:][ramp_p[1:] < 0]
    rl_up = ramp_l[1:][ramp_l[1:] > 0]
    rl_dn = -ramp_l[1:][ramp_l[1:] < 0]
    direct_all = np.minimum(p_main, profile)
    near_mask = (profile > 0.8 * mean_prof) & (profile < 1.2 * mean_prof)

    op = {
        "skenario_utama": main,
        "kasus_beban": LOAD_CASES[2],
        "beban_rata2_kW": mean_prof,
        "beban_puncak_kW": max_prof,
        "pltb_rata2_kW": float(np.mean(p_main)),
        "pltb_langsung_rata2_kW": float(np.mean(direct_all)),
        "pltb_langsung_pada_jam_beban_rata2": float(np.mean(direct_all[near_mask])) if np.any(near_mask) else float(np.mean(direct_all)),
        "smr_titik_operasi_kW": mean_prof - float(np.mean(direct_all)),
        "persentil": pct,
        "pltb_ramp_naik_pXX_kW_per_jam": float(np.percentile(rp_up, pct)) if len(rp_up) else 0.0,
        "pltb_ramp_turun_pXX_kW_per_jam": float(np.percentile(rp_dn, pct)) if len(rp_dn) else 0.0,
        "beban_ramp_naik_pXX_kW_per_jam": float(np.percentile(rl_up, pct)) if len(rl_up) else 0.0,
        "beban_ramp_turun_pXX_kW_per_jam": float(np.percentile(rl_dn, pct)) if len(rl_dn) else 0.0,
    }

    if on_log:
        on_log(
            f"   Titik operasi untuk Modul 3: beban={op['beban_rata2_kW']:.1f} kW, "
            f"PLTB langsung={op['pltb_langsung_rata2_kW']:.1f} kW, SMR={op['smr_titik_operasi_kW']:.1f} kW; "
            f"ramp P{pct} PLTB naik/turun = {op['pltb_ramp_naik_pXX_kW_per_jam']:.0f}/{op['pltb_ramp_turun_pXX_kW_per_jam']:.0f} kW/jam"
        )

    smr = cfg["frequency"]["smr"]
    hyb = hybrid_summary(p_main, profile, float(smr["min_kw"]), float(smr["max_kw"]))
    if on_log:
        on_log("   Modul 2 selesai.")

    return {
        "main": main,
        "rated": rated,
        "p_main": p_main,
        "profile": profile,
        "ramp_p": ramp_p,
        "ramp_l": ramp_l,
        "df_cases": df_cases,
        "df_ramp": df_ramp,
        "df_eval": df_eval,
        "diurnal": d_agg,
        "monthly_clim": monthly_clim,
        "op": op,
        "hyb_summary": hyb,
        "ramp_hist": ramp_hist,
    }
