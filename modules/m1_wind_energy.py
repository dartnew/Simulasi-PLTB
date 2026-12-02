"""Modul 1: Analisis potensi energi angin dan produksi daya PLTB."""

from __future__ import annotations

from typing import Any
import numpy as np
import pandas as pd

from .common import (
    CSV_DIR,
    HEIGHTS,
    MONTH_NAMES,
    SURFACES,
    ensure_dirs,
    load_wind_dataset,
    save_csv,
)


def power_curve(
    v: np.ndarray,
    rated_kw: float,
    cut_in: float,
    rated_v: float,
    cut_out: float,
) -> np.ndarray:
    """Kurva daya pendekatan kubik antara cut-in dan rated speed."""
    if not (0 < cut_in < rated_v < cut_out):
        raise ValueError("Parameter turbin harus memenuhi 0 < cut_in < rated < cut_out.")
    v_arr = np.asarray(v, dtype=np.float64)
    p = np.zeros_like(v_arr, dtype=np.float64)
    ci3 = cut_in ** 3
    rv3 = rated_v ** 3
    mid = (v_arr >= cut_in) & (v_arr < rated_v)
    p[mid] = rated_kw * (v_arr[mid] ** 3 - ci3) / (rv3 - ci3)
    p[(v_arr >= rated_v) & (v_arr < cut_out)] = rated_kw
    return np.clip(p, 0.0, rated_kw)


def run(cfg: dict[str, Any], on_log: Any = None) -> dict[str, Any]:
    ensure_dirs()
    if on_log:
        on_log("=== MODUL 1: PRODUKSI DAYA DAN ENERGI PLTB ===")

    df_idx, series_map, checks = load_wind_dataset(cfg, on_log=on_log)
    ts = df_idx["timestamp_utc"]
    n_hours = len(ts)
    n_years = n_hours / 8766.0

    t = cfg["turbine"]
    rated = float(t["rated_kw"]) * float(t.get("units", 1))
    cut_in = float(t["cut_in_ms"])
    rated_v = float(t["rated_speed_ms"])
    cut_out = float(t["cut_out_ms"])

    scen: dict[str, dict[str, Any]] = {}
    scen_rows: list[dict[str, Any]] = []
    for name, sc in cfg["scenarios"].items():
        hm = int(sc["hub_height_m"])
        surf = str(sc["surface"])
        if (surf, hm) not in series_map:
            raise KeyError(f"Kombinasi skenario {name} ({surf}, {hm} m) tidak tersedia pada dataset.")
        v = series_map[(surf, hm)].astype(np.float64)
        p = power_curve(v, rated, cut_in, rated_v, cut_out)
        scen[name] = {"name": name, "hub_height_m": hm, "surface": surf, "v": v, "p": p}
        cf = float(100.0 * np.sum(p) / (rated * n_hours))
        v_mean = float(np.mean(v))
        p_mean = float(np.mean(p))
        if on_log:
            on_log(f"   {name}: {hm} m / {surf}  v_rata2={v_mean:.4f} m/s  P_rata2={p_mean:.1f} kW  CF={cf:.2f}%")
        scen_rows.append(
            {
                "Skenario": name,
                "Tinggi_hub_m": hm,
                "Permukaan": surf,
                "Kecepatan_angin_rata2_m_s": v_mean,
                "Daya_rata2_kW": p_mean,
                "Daya_maks_kW": float(np.max(p)),
                "Energi_total_25th_MWh": float(np.sum(p) / 1000.0),
                "Energi_tahunan_rata2_MWh": float(np.sum(p) / 1000.0 / n_years),
                "Capacity_factor_persen": cf,
                "Jam_di_bawah_cut_in_persen": float(np.mean(v < cut_in) * 100.0),
                "Jam_daya_nominal_persen": float(np.mean(p >= rated - 1e-6) * 100.0),
                "Jam_cut_out_persen": float(np.mean(v >= cut_out) * 100.0),
                "Jam_total": n_hours,
                "Tahun_ekuivalen": n_years,
            }
        )

    df_scen = pd.DataFrame(scen_rows)
    save_csv(df_scen, CSV_DIR / "m1_ringkasan_skenario.csv")

    main_name = cfg["main_scenario"]
    main_p = scen[main_name]["p"]
    df_cal = pd.DataFrame({"ts": ts, "p": main_p})
    df_cal["year"] = df_cal["ts"].dt.year
    df_cal["month"] = df_cal["ts"].dt.month

    grp_y = df_cal.groupby("year", as_index=False).agg(kwh=("p", "sum"), hrs=("p", "count"))
    grp_y["MWh"] = grp_y["kwh"] / 1000.0
    grp_y["CF_persen"] = 100.0 * grp_y["kwh"] / (rated * grp_y["hrs"])
    df_yearly = grp_y[["year", "MWh", "CF_persen"]].rename(columns={"year": "Tahun_UTC"})
    save_csv(df_yearly, CSV_DIR / "m1_energi_tahunan.csv")

    grp_ym = df_cal.groupby(["year", "month"], as_index=False).agg(kwh=("p", "sum"), hrs=("p", "count"))
    grp_ym["MWh"] = grp_ym["kwh"] / 1000.0
    grp_ym["CF_persen"] = 100.0 * grp_ym["kwh"] / (rated * grp_ym["hrs"])
    grp_ym["label"] = grp_ym.apply(lambda r: f"{int(r['year'])}-{int(r['month']):02d}", axis=1)
    save_csv(grp_ym, CSV_DIR / "m1_energi_bulanan.csv")

    clim_m = grp_ym.groupby("month", as_index=False).agg(kwh_mean=("kwh", "mean"), cf_mean=("CF_persen", "mean"))
    clim_m["Bulan"] = [MONTH_NAMES[int(m) - 1] for m in clim_m["month"]]
    clim_m["kWh_per_bulan"] = clim_m["kwh_mean"]
    clim_m["MWh_per_bulan"] = clim_m["kwh_mean"] / 1000.0
    clim = clim_m[["Bulan", "kWh_per_bulan", "MWh_per_bulan", "cf_mean"]].rename(columns={"cf_mean": "CF_persen"})
    save_csv(clim, CSV_DIR / "m1_klimatologi_energi_bulanan.csv")

    # Distribusi daya
    frac = main_p / rated
    dist_labels = [
        "0 (mati)", "0-10%", "10-20%", "20-30%", "30-40%", "40-50%",
        "50-60%", "60-70%", "70-80%", "80-90%", "90-<100%", "100% (nominal)",
    ]
    counts = [
        int(np.sum(frac <= 1e-9)),
        *[int(np.sum((frac > k * 0.1) & (frac < (k + 1) * 0.1))) if k == 0 else int(np.sum((frac >= k * 0.1) & (frac < (k + 1) * 0.1))) for k in range(9)],
        int(np.sum((frac >= 0.9) & (frac < 1.0 - 1e-9))),
        int(np.sum(frac >= 1.0 - 1e-9)),
    ]
    df_dist = pd.DataFrame({"label": dist_labels, "percent": [100.0 * c / n_hours for c in counts]})
    save_csv(df_dist, CSV_DIR / "m1_distribusi_daya.csv")

    # Kurva durasi (300 titik)
    sorted_p = np.sort(main_p)[::-1]
    idx_curve = np.linspace(0, n_hours - 1, 300, dtype=int)
    duration_curve = {
        "pct": (100.0 * idx_curve / n_hours).tolist(),
        "kw": sorted_p[idx_curve].tolist(),
    }

    # 28 kombinasi
    rows_28: list[dict[str, Any]] = []
    if cfg.get("run_all_28_combinations", True):
        for surf in SURFACES:
            for hm in HEIGHTS:
                v28 = series_map[(surf, hm)].astype(np.float64)
                p28 = power_curve(v28, rated, cut_in, rated_v, cut_out)
                rows_28.append(
                    {
                        "Permukaan": surf,
                        "Tinggi_hub_m": hm,
                        "Kecepatan_angin_rata2_m_s": float(np.mean(v28)),
                        "Daya_rata2_kW": float(np.mean(p28)),
                        "Energi_tahunan_rata2_MWh": float(np.sum(p28) / 1000.0 / n_years),
                        "Capacity_factor_persen": float(100.0 * np.sum(p28) / (rated * n_hours)),
                        "Jam_di_bawah_cut_in_persen": float(np.mean(v28 < cut_in) * 100.0),
                        "Jam_daya_nominal_persen": float(np.mean(p28 >= rated - 1e-6) * 100.0),
                    }
                )
    df_28 = pd.DataFrame(rows_28)
    if not df_28.empty:
        save_csv(df_28, CSV_DIR / "m1_sensitivitas_28_kombinasi.csv")
        if on_log:
            on_log(
                f"   Analisis sensitivitas 28 kombinasi selesai "
                f"(CF {df_28['Capacity_factor_persen'].min():.2f}-{df_28['Capacity_factor_persen'].max():.2f}%)."
            )

    if on_log:
        on_log("   Modul 1 selesai. Energi yang dilaporkan: BRUTO (tanpa rugi-rugi).")

    return {
        "timestamps": ts,
        "scen": scen,
        "rated_kw": rated,
        "df_scen": df_scen,
        "df_28": df_28,
        "df_yearly": df_yearly,
        "clim": clim,
        "monthly_series": grp_ym[["year", "month", "label", "MWh"]].rename(columns={"MWh": "mwh"}),
        "duration_curve": duration_curve,
        "df_dist": df_dist,
        "checks": checks,
    }
