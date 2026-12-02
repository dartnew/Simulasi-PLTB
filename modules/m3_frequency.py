"""Modul 3: Simulasi kestabilan frekuensi (PID, FOPID, ZOA-PID, dan Hanya droop)."""

from __future__ import annotations

import json
from typing import Any
import numpy as np
import pandas as pd

from .common import CSV_DIR, ROOT, ensure_dirs, save_csv
from .fopid import FOPIDController, FOPIDParams

SCEN_NAMES = [
    "G1 Beban meningkat",
    "G2 Beban menurun",
    "G3 Daya angin menurun",
    "G4 Daya angin meningkat",
]
SCEN_SHORT = ["G1", "G2", "G3", "G4"]


def standard_operating_point(cfg: dict[str, Any], op: dict[str, Any]) -> dict[str, Any]:
    smr0 = float(cfg["frequency"]["smr"]["op_kw"])
    pw0 = float(op["pltb_rata2_kW"])
    return {
        "smr0_kw": smr0,
        "Pw0_kw": pw0,
        "L0_kw": pw0 + smr0,
        "sumber": "titik standar (SMR di titik tengah rentang)",
    }


def hour_operating_point(cfg: dict[str, Any], p_kw: float, load_kw: float) -> tuple[dict[str, Any], bool]:
    smr = cfg["frequency"]["smr"]
    need = float(load_kw - p_kw)
    ok = (float(smr["min_kw"]) - 1e-9) <= need <= (float(smr["max_kw"]) + 1e-9)
    return {"smr0_kw": need, "Pw0_kw": float(p_kw), "L0_kw": float(load_kw), "sumber": "jam pada waktu simulasi"}, ok


def system_params(cfg: dict[str, Any], op: dict[str, Any], point: dict[str, Any] | None = None) -> dict[str, Any]:
    F = cfg["frequency"]
    base = float(F["s_base_kw"])
    pt = point if point is not None else standard_operating_point(cfg, op)
    smr = F["smr"]
    smr0_kw = float(pt["smr0_kw"])
    if not (float(smr["min_kw"]) - 1e-9 <= smr0_kw <= float(smr["max_kw"]) + 1e-9):
        raise ValueError(
            f"Titik operasi SMR ({smr0_kw:.1f} kW) berada di luar rentang SMR {smr['min_kw']:.0f}-{smr['max_kw']:.0f} kW."
        )
    return {
        "f0": float(F["f0_hz"]),
        "H": float(F["H_s"]),
        "D": float(F["D_pu"]),
        "R": float(F["droop_R_pu"]),
        "K": float(smr["K"]),
        "T": float(smr["T_s"]),
        "ramp": float(smr["ramp_limit_pu_per_s"]),
        "smr0_pu": smr0_kw / base,
        "smr0_kw": smr0_kw,
        "smr_min_kw": float(smr["min_kw"]),
        "smr_max_kw": float(smr["max_kw"]),
        "dt": float(F["dt_s"]),
        "t_end": float(F["t_end_s"]),
        "t_d": float(F["t_disturbance_s"]),
        "u_max": float(F["pid_limits"]["u_max_pu"]),
        "u_min": float(F["pid_limits"]["u_min_pu"]),
        "tau_d": float(F["pid_limits"]["deriv_filter_tau_s"]),
        "band": float(F["settling_band_hz"]),
        "base_kw": base,
        "L0_pu": float(pt["L0_kw"]) / base,
        "Pw0_pu": float(pt["Pw0_kw"]) / base,
        "point": pt,
        "dpm_lo": (float(smr["min_kw"]) - smr0_kw) / base,
        "dpm_hi": (float(smr["max_kw"]) - smr0_kw) / base,
    }


def disturbances(cfg: dict[str, Any], op: dict[str, Any], base_kw: float, pw0_kw: float | None = None) -> list[dict[str, Any]]:
    s = float(cfg["frequency"]["disturbance_scale"])
    base = float(base_kw)
    load_up = (s * float(op["beban_ramp_naik_pXX_kW_per_jam"])) / base
    load_dn = (s * float(op["beban_ramp_turun_pXX_kW_per_jam"])) / base
    w_dn = (s * float(op["pltb_ramp_turun_pXX_kW_per_jam"])) / base
    w_up = (s * float(op["pltb_ramp_naik_pXX_kW_per_jam"])) / base
    pw0 = float(op["pltb_rata2_kW"]) if pw0_kw is None else float(pw0_kw)
    w_dn = min(w_dn, pw0 / base)
    return [
        {"nama": SCEN_NAMES[0], "dPL": +load_up, "dPw": 0.0, "kW": load_up * base},
        {"nama": SCEN_NAMES[1], "dPL": -load_dn, "dPw": 0.0, "kW": -load_dn * base},
        {"nama": SCEN_NAMES[2], "dPL": 0.0, "dPw": -w_dn, "kW": -w_dn * base},
        {"nama": SCEN_NAMES[3], "dPL": 0.0, "dPw": +w_up, "kW": w_up * base},
    ]


def build_fopid_params(cfg: dict[str, Any], sysp: dict[str, Any]) -> FOPIDParams:
    fc = cfg["frequency"]["fopid"]
    return FOPIDParams(
        Kp=float(fc["Kp"]),
        Ki=float(fc["Ki"]),
        Kd=float(fc["Kd"]),
        lam=float(fc["lambda"]),
        mu=float(fc["mu"]),
        method=str(fc.get("method", "grunwald_letnikov")),  # type: ignore[arg-type]
        gl_memory=int(fc.get("gl_memory", 2401)),
        oustaloup_order=int(fc.get("oustaloup_order", 5)),
        w_low=float(fc.get("oustaloup_w_low", 0.001)),
        w_high=float(fc.get("oustaloup_w_high", 100.0)),
        u_min=float(sysp["u_min"]),
        u_max=float(sysp["u_max"]),
        tau_d=float(sysp["tau_d"]),
        dt=float(sysp["dt"]),
    )


def simulate_single(
    gains: tuple[float, float, float],
    sysp: dict[str, Any],
    dists: list[dict[str, Any]],
    record: bool = False,
) -> dict[str, Any]:
    Kp, Ki, Kd = gains
    S = len(dists)
    f0, H, D, R = sysp["f0"], sysp["H"], sysp["D"], sysp["R"]
    K, T, ramp = sysp["K"], sysp["T"], sysp["ramp"]
    dt, t_end, t_d = sysp["dt"], sysp["t_end"], sysp["t_d"]
    u_max, u_min, tau_d = sysp["u_max"], sysp["u_min"], sysp["tau_d"]
    dpm_lo, dpm_hi = sysp["dpm_lo"], sysp["dpm_hi"]

    n = round(t_end / dt)
    k_swing = f0 / (2.0 * H)
    alpha = dt / (tau_d + dt)

    itae = [0.0] * S
    iae = [0.0] * S
    ise = [0.0] * S
    t_arr = np.arange(n + 1, dtype=np.float64) * dt if record else None
    df_rec = np.zeros((S, n + 1), dtype=np.float64) if record else None
    dpm_rec = np.zeros((S, n + 1), dtype=np.float64) if record else None
    u_rec = np.zeros((S, n + 1), dtype=np.float64) if record else None

    for j, dst in enumerate(dists):
        dPL, dPw = dst["dPL"], dst["dPw"]
        df = dpm = integ = ef = 0.0
        for k in range(n + 1):
            t = k * dt
            step_on = 1.0 if t >= t_d - 1e-12 else 0.0
            e = -df
            ef_new = ef + alpha * (e - ef)
            de = (ef_new - ef) / dt
            ef = ef_new
            u_unsat = Kp * e + Ki * integ + Kd * de
            u_pid = max(u_min, min(u_max, u_unsat))
            windup = (u_unsat > u_max and e > 0.0) or (u_unsat < u_min and e < 0.0)
            if not windup:
                integ += e * dt
            u = u_pid - df / f0 / R
            d_dpm = max(-ramp, min(ramp, (K * u - dpm) / T))

            if record:
                df_rec[j, k] = df
                dpm_rec[j, k] = dpm
                u_rec[j, k] = u
            if step_on > 0.0:
                ae = abs(df)
                itae[j] += (t - t_d) * ae * dt
                iae[j] += ae * dt
                ise[j] += df * df * dt

            d_df = k_swing * (dpm + dPw * step_on - dPL * step_on - D * df / f0)
            df += d_df * dt
            dpm = max(dpm_lo, min(dpm_hi, dpm + d_dpm * dt))

    return {
        "ITAE": itae,
        "IAE": iae,
        "ISE": ise,
        "rec": {"t": t_arr, "df": df_rec, "dpm": dpm_rec, "u": u_rec} if record else None,
    }


def simulate_fopid(
    fopid_params: FOPIDParams,
    sysp: dict[str, Any],
    dists: list[dict[str, Any]],
    record: bool = True,
) -> dict[str, Any]:
    S = len(dists)
    f0, H, D, R = sysp["f0"], sysp["H"], sysp["D"], sysp["R"]
    K, T, ramp = sysp["K"], sysp["T"], sysp["ramp"]
    dt, t_end, t_d = sysp["dt"], sysp["t_end"], sysp["t_d"]
    dpm_lo, dpm_hi = sysp["dpm_lo"], sysp["dpm_hi"]

    n = round(t_end / dt)
    k_swing = f0 / (2.0 * H)
    ctrl = FOPIDController(fopid_params)

    itae = [0.0] * S
    iae = [0.0] * S
    ise = [0.0] * S
    t_arr = np.arange(n + 1, dtype=np.float64) * dt if record else None
    df_rec = np.zeros((S, n + 1), dtype=np.float64) if record else None
    dpm_rec = np.zeros((S, n + 1), dtype=np.float64) if record else None
    u_rec = np.zeros((S, n + 1), dtype=np.float64) if record else None

    for j, dst in enumerate(dists):
        dPL, dPw = dst["dPL"], dst["dPw"]
        ctrl.reset()
        df = dpm = 0.0
        for k in range(n + 1):
            t = k * dt
            step_on = 1.0 if t >= t_d - 1e-12 else 0.0
            u_fopid = ctrl.step(-df)
            u = u_fopid - df / f0 / R
            d_dpm = max(-ramp, min(ramp, (K * u - dpm) / T))

            if record:
                df_rec[j, k] = df
                dpm_rec[j, k] = dpm
                u_rec[j, k] = u
            if step_on > 0.0:
                ae = abs(df)
                itae[j] += (t - t_d) * ae * dt
                iae[j] += ae * dt
                ise[j] += df * df * dt

            d_df = k_swing * (dpm + dPw * step_on - dPL * step_on - D * df / f0)
            df += d_df * dt
            dpm = max(dpm_lo, min(dpm_hi, dpm + d_dpm * dt))

    return {
        "ITAE": itae,
        "IAE": iae,
        "ISE": ise,
        "rec": {"t": t_arr, "df": df_rec, "dpm": dpm_rec, "u": u_rec} if record else None,
    }


def _metrics_for(
    t: np.ndarray,
    df: np.ndarray,
    dpm: np.ndarray,
    sysp: dict[str, Any],
    itae: float,
    iae: float,
    ise: float,
) -> dict[str, float]:
    f0, band, t_d = sysp["f0"], sysp["band"], sysp["t_d"]
    post = t >= t_d
    f_post = f0 + df[post]
    df_post = df[post]
    f_max = float(np.max(f_post))
    f_min = float(np.min(f_post))
    max_dev = float(np.max(np.abs(df_post)))

    out_idx = np.where(post & (np.abs(df) > band))[0]
    if len(out_idx) == 0:
        ts = 0.0
    elif int(out_idx[-1]) >= len(t) - 1:
        ts = float("nan")
    else:
        ts = float(t[int(out_idx[-1]) + 1] - t_d)

    return {
        "f_maks_Hz": f_max,
        "f_min_Hz": f_min,
        "Deviasi_maks_Hz": max_dev,
        "Overshoot_Hz": max(0.0, f_max - f0),
        "Undershoot_Hz": max(0.0, f0 - f_min),
        "Settling_time_s": ts,
        "Deviasi_akhir_Hz": float(df[-1]),
        "ITAE": float(itae),
        "IAE": float(iae),
        "ISE": float(ise),
        "dPm_maks_pu": float(np.max(dpm)),
        "dPm_min_pu": float(np.min(dpm)),
        "Std_dPm_pu": float(np.std(dpm[post])),
    }


def _build_eval_rows(
    label: str,
    sim_out: dict[str, Any],
    sysp: dict[str, Any],
    dists: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    rec = sim_out["rec"]
    rows: list[dict[str, Any]] = []
    for j, d in enumerate(dists):
        m = _metrics_for(rec["t"], rec["df"][j], rec["dpm"][j], sysp, sim_out["ITAE"][j], sim_out["IAE"][j], sim_out["ISE"][j])
        need = d["dPL"] - d["dPw"]
        rows.append(
            {
                "Pengendali": label,
                "Gangguan": d["nama"],
                "Besar_gangguan_kW": d["kW"],
                "Kebutuhan_dPm_tunak_kW": need * sysp["base_kw"],
                "Dalam_batas_output_SMR": bool(sysp["dpm_lo"] <= need <= sysp["dpm_hi"]),
                **m,
            }
        )
    return rows


def evaluate_controller(
    label: str,
    gains: tuple[float, float, float],
    sysp: dict[str, Any],
    dists: list[dict[str, Any]],
) -> tuple[pd.DataFrame, dict[str, Any]]:
    out = simulate_single(gains, sysp, dists, record=True)
    return pd.DataFrame(_build_eval_rows(label, out, sysp, dists)), out["rec"]


def evaluate_fopid(
    label: str,
    fopid_params: FOPIDParams,
    sysp: dict[str, Any],
    dists: list[dict[str, Any]],
) -> tuple[pd.DataFrame, dict[str, Any]]:
    out = simulate_fopid(fopid_params, sysp, dists, record=True)
    return pd.DataFrame(_build_eval_rows(label, out, sysp, dists)), out["rec"]


def load_saved_zoa_gains(cfg: dict[str, Any]) -> tuple[tuple[float, float, float], list[dict[str, Any]], pd.DataFrame | None]:
    p_csv = CSV_DIR / "m3_parameter_pid.csv"
    c_csv = CSV_DIR / "m3_konvergensi_zoa.csv"
    if p_csv.exists():
        dfp = pd.read_csv(p_csv)
        zoa_row = dfp[dfp["Pengendali"] == "ZOA-PID"]
        if not zoa_row.empty:
            r = zoa_row.iloc[0]
            gains = (float(r["Kp"]), float(r["Ki"]), float(r["Kd"]))
            conv = pd.read_csv(c_csv) if c_csv.exists() else None
            return gains, dfp.to_dict("records"), conv

    def_json = ROOT / "public" / "data" / "default_zoa.json"
    if def_json.exists():
        data = json.loads(def_json.read_text(encoding="utf-8"))
        zrow = data["params"][1]
        gains = (float(zrow["Kp"]), float(zrow["Ki"]), float(zrow["Kd"]))
        conv = pd.DataFrame(
            [{"Iterasi": int(r["Iterasi"]), "ITAE_total_terbaik": float(r["ITAE_total_terbaik"])} for r in data.get("conv", [])]
        )
        return gains, data["params"], conv

    return (8.368815, 0.435484, 4.584569), [], None


def quick_eval(
    cfg: dict[str, Any],
    op: dict[str, Any],
    zoa_gains: tuple[float, float, float] | None = None,
) -> dict[str, Any]:
    ensure_dirs()
    sysp = system_params(cfg, op)
    dists = disturbances(cfg, op, sysp["base_kw"], sysp["Pw0_pu"] * sysp["base_kw"])
    F = cfg["frequency"]
    pid0 = (float(F["pid_conventional"]["Kp"]), float(F["pid_conventional"]["Ki"]), float(F["pid_conventional"]["Kd"]))
    fop = build_fopid_params(cfg, sysp)

    if zoa_gains is None:
        zoa_gains, saved_params, conv_df = load_saved_zoa_gains(cfg)
    else:
        _, saved_params, conv_df = load_saved_zoa_gains(cfg)

    df_pid, tr_pid = evaluate_controller("PID konvensional", pid0, sysp, dists)
    df_fop, tr_fop = evaluate_fopid("FOPID", fop, sysp, dists)
    df_zoa, tr_zoa = evaluate_controller("ZOA-PID", zoa_gains, sysp, dists)
    df_none, tr_none = evaluate_controller("Hanya droop (Kp=Ki=Kd=0)", (0.0, 0.0, 0.0), sysp, dists)

    comp = pd.concat([df_pid, df_fop, df_zoa], ignore_index=True)
    fop_itae = float(df_fop["ITAE"].sum())

    params_rows = [
        {"Pengendali": "PID konvensional", "Kp": pid0[0], "Ki": pid0[1], "Kd": pid0[2], "lambda": 1.0, "mu": 1.0, "Sumber": "nilai awal manual"},
        {
            "Pengendali": "FOPID (PI^lambda D^mu)",
            "Kp": fop.Kp,
            "Ki": fop.Ki,
            "Kd": fop.Kd,
            "lambda": fop.lam,
            "mu": fop.mu,
            "Sumber": f"FOPID ({fop.method}), ITAE total = {fop_itae:.5f}",
        },
        {
            "Pengendali": "ZOA-PID",
            "Kp": zoa_gains[0],
            "Ki": zoa_gains[1],
            "Kd": zoa_gains[2],
            "lambda": 1.0,
            "mu": 1.0,
            "Sumber": saved_params[1]["Sumber"] if len(saved_params) > 1 else "gain ZOA tersimpan",
        },
    ]
    df_params = pd.DataFrame(params_rows)
    save_csv(comp, CSV_DIR / "m3_perbandingan_pid_zoa_pid.csv")
    save_csv(df_fop, CSV_DIR / "m3_evaluasi_fopid.csv")
    save_csv(df_params, CSV_DIR / "m3_parameter_pid.csv")
    save_csv(df_none, CSV_DIR / "m3_pembanding_hanya_droop.csv")

    return {
        "sysp": sysp,
        "dists": dists,
        "op": op,
        "pid0": pid0,
        "fopid_params": fop,
        "zoa_best": zoa_gains,
        "comp": comp,
        "extra": df_none,
        "params": df_params,
        "conv": conv_df,
        "tr_pid": tr_pid,
        "tr_fopid": tr_fop,
        "tr_zoa": tr_zoa,
        "tr_none": tr_none,
    }


def run(
    cfg: dict[str, Any],
    op: dict[str, Any],
    on_progress: Any = None,
    on_log: Any = None,
) -> dict[str, Any]:
    ensure_dirs()
    if on_log:
        on_log("=== MODUL 3: KESTABILAN FREKUENSI (PID vs FOPID vs ZOA-PID) ===")

    sysp = system_params(cfg, op)
    dists = disturbances(cfg, op, sysp["base_kw"], sysp["Pw0_pu"] * sysp["base_kw"])
    F = cfg["frequency"]
    pid0 = (float(F["pid_conventional"]["Kp"]), float(F["pid_conventional"]["Ki"]), float(F["pid_conventional"]["Kd"]))
    fop = build_fopid_params(cfg, sysp)

    df_pid, tr_pid = evaluate_controller("PID konvensional", pid0, sysp, dists)
    df_fop, tr_fop = evaluate_fopid("FOPID", fop, sysp, dists)
    if on_log:
        on_log(
            f"   FOPID ({fop.method}): Kp={fop.Kp:.3f}, Ki={fop.Ki:.3f}, Kd={fop.Kd:.3f}, "
            f"lambda={fop.lam:.3f}, mu={fop.mu:.3f} -> ITAE total = {df_fop['ITAE'].sum():.4f}"
        )

    zc = cfg["zoa"]
    b = zc["bounds"]
    lo = np.array([b["Kp"][0], b["Ki"][0], b["Kd"][0]], dtype=np.float64)
    hi = np.array([b["Kp"][1], b["Ki"][1], b["Kd"][1]], dtype=np.float64)
    N = int(zc["population"])
    T = int(zc["iterations"])
    n_runs = int(zc["n_independent_runs"])
    stall_lim = int(zc["stall_iterations"])
    stall_tol = float(zc["stall_tolerance"])

    def _obj(x: np.ndarray) -> float:
        res = simulate_single((float(x[0]), float(x[1]), float(x[2])), sysp, dists, record=False)
        return float(sum(res["ITAE"]))

    global_best_x = np.zeros(3, dtype=np.float64)
    global_best_f = float("inf")
    global_hist: list[float] = []

    for r_idx in range(n_runs):
        rng = np.random.default_rng(int(zc["seed"]) + r_idx)
        if on_log:
            on_log(f"   --- Run ZOA ke-{r_idx + 1}/{n_runs} (seed {int(zc['seed']) + r_idx}) ---")
        X = lo + rng.random((N, 3)) * (hi - lo)
        fit = np.array([_obj(X[i]) for i in range(N)], dtype=np.float64)
        best_i = int(np.argmin(fit))
        best_x = X[best_i].copy()
        best_f = float(fit[best_i])
        hist = [best_f]
        stall = 0

        for it in range(1, T + 1):
            pz = X[int(np.argmin(fit))].copy()
            for i in range(N):
                I = 1 if rng.random() < 0.5 else 2
                cand = np.clip(X[i] + rng.random(3) * (pz - I * X[i]), lo, hi)
                fn = _obj(cand)
                if fn < fit[i]:
                    X[i] = cand
                    fit[i] = fn

            for i in range(N):
                az = X[int(rng.integers(0, N))]
                I = 1 if rng.random() < 0.5 else 2
                if rng.random() <= 0.5:
                    factor = 0.01 * (1.0 - it / T)
                    cand = np.clip(X[i] + factor * (2.0 * rng.random(3) - 1.0) * X[i], lo, hi)
                else:
                    cand = np.clip(X[i] + rng.random(3) * (az - I * X[i]), lo, hi)
                fn = _obj(cand)
                if fn < fit[i]:
                    X[i] = cand
                    fit[i] = fn

            idx_min = int(np.argmin(fit))
            improved = (best_f - fit[idx_min]) > stall_tol
            if fit[idx_min] < best_f:
                best_f = float(fit[idx_min])
                best_x = X[idx_min].copy()
            hist.append(best_f)
            stall = 0 if improved else stall + 1

            if on_progress:
                pct = 100.0 * (r_idx + it / T) / n_runs
                on_progress(pct, f"Optimasi ZOA: run {r_idx + 1}/{n_runs}, iterasi {it}/{T}, ITAE={best_f:.4f}")
            if on_log and (it == 1 or it % 10 == 0 or it == T):
                on_log(
                    f"   ZOA iterasi {it}/{T}: ITAE terbaik = {best_f:.5f} "
                    f"[Kp={best_x[0]:.3f}, Ki={best_x[1]:.3f}, Kd={best_x[2]:.3f}]"
                )
            if stall >= stall_lim:
                break

        if best_f < global_best_f:
            global_best_f = best_f
            global_best_x = best_x.copy()
            global_hist = hist

    zoa_best = (float(global_best_x[0]), float(global_best_x[1]), float(global_best_x[2]))
    df_zoa, tr_zoa = evaluate_controller("ZOA-PID", zoa_best, sysp, dists)
    df_none, tr_none = evaluate_controller("Hanya droop (Kp=Ki=Kd=0)", (0.0, 0.0, 0.0), sysp, dists)

    comp = pd.concat([df_pid, df_fop, df_zoa], ignore_index=True)
    df_params = pd.DataFrame(
        [
            {"Pengendali": "PID konvensional", "Kp": pid0[0], "Ki": pid0[1], "Kd": pid0[2], "lambda": 1.0, "mu": 1.0, "Sumber": "nilai awal manual"},
            {
                "Pengendali": "FOPID (PI^lambda D^mu)",
                "Kp": fop.Kp,
                "Ki": fop.Ki,
                "Kd": fop.Kd,
                "lambda": fop.lam,
                "mu": fop.mu,
                "Sumber": f"FOPID ({fop.method}), ITAE total = {df_fop['ITAE'].sum():.5f}",
            },
            {
                "Pengendali": "ZOA-PID",
                "Kp": zoa_best[0],
                "Ki": zoa_best[1],
                "Kd": zoa_best[2],
                "lambda": 1.0,
                "mu": 1.0,
                "Sumber": f"hasil optimasi ZOA, ITAE total = {global_best_f:.5f}",
            },
        ]
    )
    conv_df = pd.DataFrame({"Iterasi": list(range(len(global_hist))), "ITAE_total_terbaik": global_hist})

    save_csv(comp, CSV_DIR / "m3_perbandingan_pid_zoa_pid.csv")
    save_csv(df_fop, CSV_DIR / "m3_evaluasi_fopid.csv")
    save_csv(df_params, CSV_DIR / "m3_parameter_pid.csv")
    save_csv(conv_df, CSV_DIR / "m3_konvergensi_zoa.csv")
    save_csv(df_none, CSV_DIR / "m3_pembanding_hanya_droop.csv")

    if on_log:
        on_log("   Modul 3 selesai.")

    return {
        "sysp": sysp,
        "dists": dists,
        "op": op,
        "pid0": pid0,
        "fopid_params": fop,
        "zoa_best": zoa_best,
        "comp": comp,
        "extra": df_none,
        "params": df_params,
        "conv": conv_df,
        "tr_pid": tr_pid,
        "tr_fopid": tr_fop,
        "tr_zoa": tr_zoa,
        "tr_none": tr_none,
    }


class FreqLive:
    """Simulator frekuensi langkah-demi-langkah (mendukung PID, FOPID, ZOA-PID, dan Hanya droop)."""

    def __init__(
        self,
        sysp: dict[str, Any],
        controllers: dict[str, tuple[float, float, float] | FOPIDParams],
    ) -> None:
        self.sysp = sysp
        self.names = list(controllers.keys())
        self.specs = [controllers[n] for n in self.names]
        self.fopid_ctrls: list[FOPIDController | None] = [
            FOPIDController(sp) if isinstance(sp, FOPIDParams) else None for sp in self.specs
        ]
        self.reset()

    def reset(self) -> None:
        n = len(self.names)
        self.t = 0.0
        self.df = [0.0] * n
        self.dpm = [0.0] * n
        self.integ = [0.0] * n
        self.e_f = [0.0] * n
        self.u = [0.0] * n
        for fc in self.fopid_ctrls:
            if fc is not None:
                fc.reset()
        self.hist_t = [0.0]
        self.hist_df = [list(self.df)]
        self.hist_dpm = [list(self.dpm)]
        self.event_t0: float | None = None
        self.itae = [0.0] * n
        self.iae = [0.0] * n
        self.maxdev = [0.0] * n
        self.last_out = [float("nan")] * n
        self.maxpos = [0.0] * n
        self.maxneg = [0.0] * n
        self.peak_t = [float("nan")] * n
        self.peak_df = [0.0] * n
        self.events: list[tuple[float, str]] = []

    def mark_event(self, label: str = "") -> None:
        self.event_t0 = self.t
        self.events.append((self.t, label))
        n = len(self.names)
        self.itae = [0.0] * n
        self.iae = [0.0] * n
        self.maxdev = [0.0] * n
        self.last_out = [float("nan")] * n
        self.maxpos = [0.0] * n
        self.maxneg = [0.0] * n
        self.peak_t = [float("nan")] * n
        self.peak_df = [0.0] * n

    def step(self, dPL: float, dPw: float) -> None:
        sp = self.sysp
        dt = sp["dt"]
        f0 = sp["f0"]
        alpha = dt / (sp["tau_d"] + dt)
        k_swing = f0 / (2.0 * sp["H"])

        for i in range(len(self.names)):
            e = -self.df[i]
            fc = self.fopid_ctrls[i]
            if fc is not None:
                u_ctrl = fc.step(e)
            else:
                Kp, Ki, Kd = self.specs[i]  # type: ignore[misc]
                ef_new = self.e_f[i] + alpha * (e - self.e_f[i])
                de = (ef_new - self.e_f[i]) / dt
                self.e_f[i] = ef_new
                u_unsat = Kp * e + Ki * self.integ[i] + Kd * de
                u_ctrl = max(sp["u_min"], min(sp["u_max"], u_unsat))
                windup = (u_unsat > sp["u_max"] and e > 0.0) or (u_unsat < sp["u_min"] and e < 0.0)
                if not windup:
                    self.integ[i] += e * dt

            u = u_ctrl - self.df[i] / f0 / sp["R"]
            self.u[i] = u
            d_dpm = max(-sp["ramp"], min(sp["ramp"], (sp["K"] * u - self.dpm[i]) / sp["T"]))

            if self.event_t0 is not None:
                tt = self.t - self.event_t0
                ae = abs(self.df[i])
                self.itae[i] += tt * ae * dt
                self.iae[i] += ae * dt
                if ae > self.maxdev[i]:
                    self.peak_t[i] = self.t
                    self.peak_df[i] = self.df[i]
                    self.maxdev[i] = ae
                if self.df[i] > self.maxpos[i]:
                    self.maxpos[i] = self.df[i]
                if -self.df[i] > self.maxneg[i]:
                    self.maxneg[i] = -self.df[i]
                if ae > sp["band"]:
                    self.last_out[i] = self.t

            d_df = k_swing * (self.dpm[i] + dPw - dPL - (sp["D"] * self.df[i]) / f0)
            self.df[i] += d_df * dt
            self.dpm[i] = max(sp["dpm_lo"], min(sp["dpm_hi"], self.dpm[i] + d_dpm * dt))

        self.t += dt
        self.hist_t.append(self.t)
        self.hist_df.append(list(self.df))
        self.hist_dpm.append(list(self.dpm))
        if len(self.hist_t) > 6000:
            self.hist_t.pop(0)
            self.hist_df.pop(0)
            self.hist_dpm.pop(0)

    def settling_estimate(self, i: int) -> float | None:
        if self.event_t0 is None:
            return None
        if abs(self.df[i]) > self.sysp["band"]:
            return None
        lo = self.last_out[i]
        return 0.0 if np.isnan(lo) else float(lo + self.sysp["dt"] - self.event_t0)
