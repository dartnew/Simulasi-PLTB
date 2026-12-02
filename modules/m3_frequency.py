"""MODUL 3 - Kestabilan frekuensi: PID konvensional vs ZOA-PID.

MODEL AKADEMIK SEDERHANA (bukan desain teknis SMR). Parameter H, D, K, T, droop, batas ramp adalah
ASUMSI AKADEMIK yang dapat diubah di config.json.

Basis per-unit: S_base = config frequency.s_base_kw (default = beban puncak jurnal 1.005,38 kW).
Daya dalam pu terhadap S_base; frekuensi dalam Hz.

Persamaan ayunan (Hz):   d(df)/dt = f0/(2H) * [dPm + dPw - dPL - D * (df/f0)]
  D tak berdimensi (pu daya per pu frekuensi); df/f0 adalah deviasi frekuensi per-unit.
SMR (orde satu):        d(dPm)/dt = (K * u - dPm) / T, dengan pembatas laju (ramp) dan batas output
Pengendali:             u = u_PID(e) - (df/f0)/R   (droop primer),   e = f_ref - f = -df
PID:                    u_PID = Kp*e + Ki*integral(e) + Kd*d(e_filter)/dt   (turunan terfilter,
                        saturasi keluaran dan anti-windup bersyarat)

Hubungan dengan data hourly (agar tidak salah skala waktu):
  Data hourly TIDAK dipakai sebagai sinyal frekuensi detik-demi-detik. Dari Modul 2 hanya diambil
  (a) titik operasi (rata-rata beban, kontribusi langsung PLTB, daya SMR) dan
  (b) besar gangguan = persentil perubahan daya per jam (kW/jam) x disturbance_scale.
  Besaran tersebut diterapkan sebagai gangguan STEP tunggal pada t = t_disturbance dalam model
  detik-demi-detik (dt = dt_s di config, default 0,05 s). Jadi data hourly hanya menentukan AMPLITUDO gangguan, bukan waktunya.
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import common as C
from .common import log

SCEN_NAMES = ["G1 Beban meningkat", "G2 Beban menurun", "G3 Daya angin menurun", "G4 Daya angin meningkat"]
SCEN_SHORT = ["G1", "G2", "G3", "G4"]


# --------------------------------------------------------------------------- parameter sistem
def standard_operating_point(cfg: dict, op: dict) -> dict:
    """Titik operasi standar: SMR di op_kw (default 250 kW, tengah rentang 200-300 kW), PLTB pada daya rata-rata,
    beban = PLTB + SMR (neraca daya seimbang sebelum gangguan)."""
    smr0 = float(cfg["frequency"]["smr"]["op_kw"])
    pw0 = float(op["pltb_rata2_kW"])
    return {"smr0_kw": smr0, "Pw0_kw": pw0, "L0_kw": pw0 + smr0, "sumber": "titik standar (SMR di titik tengah rentang)"}


def hour_operating_point(cfg: dict, p_kw: float, load_kw: float) -> tuple[dict, bool]:
    """Titik operasi dari satu jam data: SMR = beban - PLTB. Valid bila berada di dalam rentang SMR."""
    smr = cfg["frequency"]["smr"]
    need = float(load_kw) - float(p_kw)
    ok = smr["min_kw"] - 1e-9 <= need <= smr["max_kw"] + 1e-9
    return {"smr0_kw": need, "Pw0_kw": float(p_kw), "L0_kw": float(load_kw), "sumber": "jam pada waktu simulasi"}, ok


def system_params(cfg: dict, op: dict, point: dict | None = None) -> dict:
    F = cfg["frequency"]
    base = F["s_base_kw"]
    point = point or standard_operating_point(cfg, op)
    smr = F["smr"]
    smr0_pu = point["smr0_kw"] / base
    p = {
        "f0": F["f0_hz"], "H": F["H_s"], "D": F["D_pu"], "R": F["droop_R_pu"],
        "K": smr["K"], "T": smr["T_s"], "ramp": smr["ramp_limit_pu_per_s"],
        "smr0_pu": smr0_pu, "smr0_kw": point["smr0_kw"], "smr_min_kw": smr["min_kw"], "smr_max_kw": smr["max_kw"],
        "dt": F["dt_s"], "t_end": F["t_end_s"], "t_d": F["t_disturbance_s"],
        "u_max": F["pid_limits"]["u_max_pu"], "u_min": F["pid_limits"]["u_min_pu"],
        "tau_d": F["pid_limits"]["deriv_filter_tau_s"], "band": F["settling_band_hz"],
        "base_kw": base, "L0_pu": point["L0_kw"] / base, "Pw0_pu": point["Pw0_kw"] / base, "point": point,
    }
    # batas dPm relatif titik operasi: SMR hanya boleh bergerak di dalam [min_kw, max_kw]
    p["dpm_lo"] = (smr["min_kw"] - point["smr0_kw"]) / base
    p["dpm_hi"] = (smr["max_kw"] - point["smr0_kw"]) / base
    if not (smr["min_kw"] - 1e-9 <= point["smr0_kw"] <= smr["max_kw"] + 1e-9):
        raise ValueError(f"Titik operasi SMR ({point['smr0_kw']:.1f} kW) berada di luar rentang SMR {smr['min_kw']:.0f}-{smr['max_kw']:.0f} kW.")
    return p


def disturbances(cfg: dict, op: dict, base_kw: float, pw0_kw: float | None = None) -> list[dict]:
    """Empat gangguan step (pu) dari hasil Modul 2. Tanda: dPL > 0 = beban naik; dPw > 0 = daya angin naik."""
    s = cfg["frequency"]["disturbance_scale"]
    base = base_kw
    load_up = s * op["beban_ramp_naik_pXX_kW_per_jam"] / base
    load_dn = s * op["beban_ramp_turun_pXX_kW_per_jam"] / base
    w_dn = s * op["pltb_ramp_turun_pXX_kW_per_jam"] / base
    w_up = s * op["pltb_ramp_naik_pXX_kW_per_jam"] / base
    pw0 = op["pltb_rata2_kW"] if pw0_kw is None else pw0_kw
    w_dn = min(w_dn, pw0 / base)  # PLTB tidak dapat turun melebihi dayanya saat ini
    return [
        {"nama": SCEN_NAMES[0], "dPL": +load_up, "dPw": 0.0, "kW": load_up * base},
        {"nama": SCEN_NAMES[1], "dPL": -load_dn, "dPw": 0.0, "kW": -load_dn * base},
        {"nama": SCEN_NAMES[2], "dPL": 0.0, "dPw": -w_dn, "kW": -w_dn * base},
        {"nama": SCEN_NAMES[3], "dPL": 0.0, "dPw": +w_up, "kW": w_up * base},
    ]


# --------------------------------------------------------------------------- simulasi (vektor)
def simulate(gains: np.ndarray, sysp: dict, dists: list[dict], record: bool = False):
    """Simulasikan N set gain PID terhadap S gangguan sekaligus (vektorisasi numpy).

    gains: (N,3) -> [Kp, Ki, Kd]. Kembalian: dict berisi ITAE/IAE/ISE bentuk (N,S) dan, jika record,
    lintasan (N,S,steps).
    """
    g = np.atleast_2d(np.asarray(gains, float)); N = g.shape[0]; S = len(dists)
    Kp, Ki, Kd = g[:, 0:1], g[:, 1:2], g[:, 2:3]
    dPL = np.array([d["dPL"] for d in dists])[None, :]; dPw = np.array([d["dPw"] for d in dists])[None, :]
    f0, H, D, R, K, T = sysp["f0"], sysp["H"], sysp["D"], sysp["R"], sysp["K"], sysp["T"]
    dt, n = sysp["dt"], int(round(sysp["t_end"] / sysp["dt"]))
    k_swing = f0 / (2.0 * H)
    df = np.zeros((N, S)); dpm = np.zeros((N, S)); integ = np.zeros((N, S)); e_f = np.zeros((N, S))
    itae = np.zeros((N, S)); iae = np.zeros((N, S)); ise = np.zeros((N, S))
    alpha = dt / (sysp["tau_d"] + dt)  # filter turunan (orde satu, diskret)
    if record:
        rec = {k: np.zeros((N, S, n + 1)) for k in ("df", "dpm", "u")}
    t = 0.0
    for k in range(n + 1):
        step_on = 1.0 if t >= sysp["t_d"] - 1e-12 else 0.0
        e = -df                                   # e = f_ref - f
        e_f_new = e_f + alpha * (e - e_f)         # turunan terfilter: (e_f_new - e_f)/dt
        de = (e_f_new - e_f) / dt; e_f = e_f_new
        u_unsat = Kp * e + Ki * integ + Kd * de
        u_pid = np.clip(u_unsat, sysp["u_min"], sysp["u_max"])
        # anti-windup bersyarat: integral hanya bertambah bila tidak jenuh atau error mengurangi jenuh
        windup = ((u_unsat > sysp["u_max"]) & (e > 0)) | ((u_unsat < sysp["u_min"]) & (e < 0))
        integ = integ + np.where(windup, 0.0, e) * dt
        u = u_pid - (df / f0) / R                 # droop primer
        # SMR: orde satu + pembatas laju + batas output
        d_dpm = np.clip((K * u - dpm) / T, -sysp["ramp"], sysp["ramp"])
        if record:
            rec["df"][:, :, k] = df; rec["dpm"][:, :, k] = dpm; rec["u"][:, :, k] = u
        # kriteria kinerja (error = deviasi frekuensi), hanya setelah gangguan
        if step_on:
            tt = t - sysp["t_d"]
            ae = np.abs(df)
            itae += tt * ae * dt; iae += ae * dt; ise += df * df * dt
        # integrasi swing dan SMR (Euler maju)
        d_df = k_swing * (dpm + dPw * step_on - dPL * step_on - D * df / f0)
        df = df + d_df * dt
        dpm = np.clip(dpm + d_dpm * dt, sysp["dpm_lo"], sysp["dpm_hi"])
        t += dt
    out = {"ITAE": itae, "IAE": iae, "ISE": ise}
    if record:
        rec["t"] = np.arange(n + 1) * dt
        out["rec"] = rec
    return out


def objective(gains: np.ndarray, sysp: dict, dists: list[dict]) -> np.ndarray:
    """Fungsi objektif ZOA: jumlah ITAE keempat skenario (kecil lebih baik). Lintasan tak hingga -> penalti."""
    out = simulate(gains, sysp, dists)["ITAE"].sum(axis=1)
    out = np.where(np.isfinite(out), out, 1e12)
    return out


# --------------------------------------------------------------------------- ZOA
def zoa_optimize(sysp: dict, dists: list[dict], zcfg: dict, progress=True, callback=None) -> dict:
    """Zebra Optimization Algorithm (Trojovska dkk., 2022) untuk mencari [Kp, Ki, Kd] dengan ITAE minimum.

    Tiap iterasi:
      Fase 1 (foraging)         : X_new = X + r * (PZ - I * X),  PZ = zebra terbaik, I in {1,2}
      Fase 2 (defense strategy) : dengan peluang 0,5
          S1 (singa menyerang)  : X_new = X + R * (2r - 1) * (1 - t/T) * X   (R = 0,01)
          S2 (predator lain)    : X_new = X + r * (AZ - I * X), AZ = zebra lain terpilih acak
    Anggota diganti hanya bila fungsi objektif membaik (greedy). Evaluasi dilakukan per batch
    (populasi diperbarui 'paralel') untuk kecepatan.
    """
    rng = np.random.default_rng(zcfg["seed"])
    names = ["Kp", "Ki", "Kd"]
    lo = np.array([zcfg["bounds"][k][0] for k in names]); hi = np.array([zcfg["bounds"][k][1] for k in names])
    N, T = int(zcfg["population"]), int(zcfg["iterations"])
    X = lo + rng.random((N, 3)) * (hi - lo)
    fit = objective(X, sysp, dists)
    hist = [float(fit.min())]
    best_i = int(np.argmin(fit)); best_x, best_f = X[best_i].copy(), float(fit[best_i])
    stall, n_eval = 0, N
    stop_reason = f"iterasi maksimum ({T}) tercapai"
    for it in range(1, T + 1):
        # --- Fase 1
        PZ = X[np.argmin(fit)]
        I = rng.integers(1, 3, size=(N, 1)); r = rng.random((N, 3))
        Xn = np.clip(X + r * (PZ - I * X), lo, hi)
        fn = objective(Xn, sysp, dists); n_eval += N
        better = fn < fit; X[better], fit[better] = Xn[better], fn[better]
        # --- Fase 2
        ps = rng.random((N, 1)); r = rng.random((N, 3)); I = rng.integers(1, 3, size=(N, 1))
        AZ = X[rng.integers(0, N, size=N)]
        s1 = X + 0.01 * (2 * r - 1) * (1 - it / T) * X
        s2 = X + r * (AZ - I * X)
        Xn = np.clip(np.where(ps <= 0.5, s1, s2), lo, hi)
        fn = objective(Xn, sysp, dists); n_eval += N
        better = fn < fit; X[better], fit[better] = Xn[better], fn[better]
        # --- catat
        i = int(np.argmin(fit))
        improved = best_f - float(fit[i]) > zcfg["stall_tolerance"]
        if fit[i] < best_f:
            best_f, best_x = float(fit[i]), X[i].copy()
        hist.append(best_f)
        stall = 0 if improved else stall + 1
        if callback is not None:
            callback(it, T, best_f, best_x)
        if progress and (it == 1 or it % 5 == 0 or it == T):
            log(f"   ZOA iterasi {it:>3}/{T}: ITAE terbaik = {best_f:.5f}  [Kp={best_x[0]:.3f}, Ki={best_x[1]:.3f}, Kd={best_x[2]:.3f}]")
        if stall >= zcfg["stall_iterations"]:
            stop_reason = f"tidak ada perbaikan > {zcfg['stall_tolerance']} selama {zcfg['stall_iterations']} iterasi (iterasi {it})"
            break
    return {"best": best_x, "best_fitness": best_f, "history": np.array(hist), "evaluations": n_eval,
            "stop_reason": stop_reason, "final_population": X, "final_fitness": fit}


# --------------------------------------------------------------------------- indikator
def metrics(t: np.ndarray, df: np.ndarray, dpm: np.ndarray, sysp: dict, itae: float, iae: float, ise: float) -> dict:
    f0, band, t_d = sysp["f0"], sysp["band"], sysp["t_d"]
    f = f0 + df
    post = t >= t_d
    fpost = f[post]; dpost = df[post]
    outside = np.where(np.abs(dpost) > band)[0]
    if len(outside) == 0:
        ts = 0.0
    elif outside[-1] >= len(dpost) - 1:
        ts = float("nan")  # tidak masuk pita sampai akhir simulasi
    else:
        ts = float(t[post][outside[-1] + 1] - t_d)
    return {
        "f_maks_Hz": float(fpost.max()), "f_min_Hz": float(fpost.min()),
        "Deviasi_maks_Hz": float(np.abs(dpost).max()),
        "Overshoot_Hz": float(max(0.0, fpost.max() - f0)), "Undershoot_Hz": float(max(0.0, f0 - fpost.min())),
        "Settling_time_s": ts, f"Deviasi_akhir_Hz": float(dpost[-1]),
        "ITAE": float(itae), "IAE": float(iae), "ISE": float(ise),
        "dPm_maks_pu": float(dpm.max()), "dPm_min_pu": float(dpm.min()),
    }


def evaluate_controller(label: str, gains: np.ndarray, sysp: dict, dists: list[dict]) -> tuple[pd.DataFrame, dict]:
    out = simulate(gains, sysp, dists, record=True)
    rec = out["rec"]; t = rec["t"]; rows = []
    for j, d in enumerate(dists):
        m = metrics(t, rec["df"][0, j], rec["dpm"][0, j], sysp, out["ITAE"][0, j], out["IAE"][0, j], out["ISE"][0, j])
        need = d["dPL"] - d["dPw"]  # dPm tunak yang diperlukan agar frekuensi kembali ke nominal
        m = {"Pengendali": label, "Gangguan": d["nama"], "Besar_gangguan_kW": d["kW"],
             "Kebutuhan_dPm_tunak_kW": need * sysp["base_kw"],
             "Dalam_batas_output_SMR": bool(sysp["dpm_lo"] <= need <= sysp["dpm_hi"]), **m}
        rows.append(m)
    return pd.DataFrame(rows), {"t": t, "df": rec["df"][0], "dpm": rec["dpm"][0], "u": rec["u"][0]}


# --------------------------------------------------------------------------- jalankan
def run(cfg: dict, callback=None) -> dict:
    log("\n=== MODUL 3: KESTABILAN FREKUENSI (PID vs ZOA-PID) ===")
    op = C.load_json(cfg, "m2_operating_point")
    if op is None:
        raise FileNotFoundError("Titik operasi dari Modul 2 belum ada. Jalankan Modul 2 dulu (atau --modul all).")
    if op.get("signature") != C.input_signature(cfg, "m2"):
        raise ValueError("Titik operasi Modul 2 tersimpan dibuat dengan parameter berbeda. Jalankan Modul 2 lagi atau gunakan --modul all.")
    sysp = system_params(cfg, op)
    dists = disturbances(cfg, op, sysp["base_kw"])
    F = cfg["frequency"]
    pt = sysp["point"]
    log(f"   Basis daya = {sysp['base_kw']:.2f} kW | {pt['sumber']}: beban {pt['L0_kw']:.1f} kW, PLTB {pt['Pw0_kw']:.1f} kW, "
        f"SMR {pt['smr0_kw']:.1f} kW (rentang {sysp['smr_min_kw']:.0f}-{sysp['smr_max_kw']:.0f} kW, ASUMSI)")
    for d in dists:
        log(f"   {d['nama']}: {d['kW']:+.1f} kW ({d['dPL'] - d['dPw']:+.4f} pu efektif)")

    for d in dists:
        need = d["dPL"] - d["dPw"]
        if not (sysp["dpm_lo"] <= need <= sysp["dpm_hi"]):
            log(f"   PERINGATAN: {d['nama']} membutuhkan dPm {need * sysp['base_kw']:+.1f} kW di luar batas SMR "
                f"[{sysp['dpm_lo'] * sysp['base_kw']:+.1f}, {sysp['dpm_hi'] * sysp['base_kw']:+.1f}] kW; frekuensi tidak dapat kembali ke nominal.")
    pid0 = np.array([[F["pid_conventional"]["Kp"], F["pid_conventional"]["Ki"], F["pid_conventional"]["Kd"]]])
    log("   Menjalankan PID konvensional ...")
    df_pid, tr_pid = evaluate_controller("PID konvensional", pid0, sysp, dists)

    log(f"   Optimasi ZOA (populasi {cfg['zoa']['population']}, iterasi maks {cfg['zoa']['iterations']}) ...")
    n_runs = int(cfg["zoa"].get("n_independent_runs", 1))
    runs = []
    for k in range(n_runs):
        zc_k = dict(cfg["zoa"], seed=cfg["zoa"]["seed"] + k)
        log(f"   --- Run ZOA ke-{k + 1}/{n_runs} (seed {zc_k['seed']}) ---")
        cb = (lambda it, T, bf, bx, k=k: callback("zoa", k + 1, n_runs, it, T, bf, bx)) if callback else None
        runs.append(zoa_optimize(sysp, dists, zc_k, progress=True, callback=cb))
    z = min(runs, key=lambda r: r["best_fitness"])
    z["evaluations"] = int(sum(r["evaluations"] for r in runs))
    z["run_fitness"] = [float(r["best_fitness"]) for r in runs]
    log(f"   ZOA selesai: ITAE terbaik per run = {', '.join(f'{x:.5f}' for x in z['run_fitness'])}; "
        f"dipakai yang terbaik. Total evaluasi fungsi objektif = {z['evaluations']}")
    df_zoa, tr_zoa = evaluate_controller("ZOA-PID", z["best"], sysp, dists)

    # validasi ZOA: pencarian acak dengan jumlah evaluasi fungsi objektif yang sama (bukan salah satu dari 8 pengujian utama)
    zc = cfg["zoa"]; rng_rs = np.random.default_rng(zc["seed"] + 1000)
    lo = np.array([zc["bounds"][k][0] for k in ("Kp", "Ki", "Kd")]); hi = np.array([zc["bounds"][k][1] for k in ("Kp", "Ki", "Kd")])
    if callback:
        callback("validasi", 0, 0, 0, 0, 0.0, None)
    cand = lo + rng_rs.random((z["evaluations"], 3)) * (hi - lo)
    f_rs = np.concatenate([objective(cand[i:i + 500], sysp, dists) for i in range(0, len(cand), 500)])
    rs_best = float(f_rs.min()); rs_x = cand[int(np.argmin(f_rs))]
    log(f"   Validasi: pencarian acak ({len(cand)} evaluasi) ITAE terbaik = {rs_best:.5f} vs ZOA = {z['best_fitness']:.5f}")

    # PID tanpa kendali sekunder (hanya droop) sebagai pembanding tambahan
    df_none, tr_none = evaluate_controller("Hanya droop (Kp=Ki=Kd=0)", np.zeros((1, 3)), sysp, dists)

    comp = pd.concat([df_pid, df_zoa], ignore_index=True)
    extra = pd.concat([df_none], ignore_index=True)
    # ringkasan perbandingan (selisih relatif ZOA-PID terhadap PID)
    pivot_rows = []
    keys = ["Deviasi_maks_Hz", "Overshoot_Hz", "Undershoot_Hz", "Settling_time_s", "ITAE", "IAE", "ISE"]
    for d in dists:
        a = df_pid[df_pid.Gangguan == d["nama"]].iloc[0]; b = df_zoa[df_zoa.Gangguan == d["nama"]].iloc[0]
        row = {"Gangguan": d["nama"]}
        for k in keys:
            row[f"{k}_PID"] = a[k]; row[f"{k}_ZOA"] = b[k]
            row[f"{k}_selisih_persen"] = (100 * (b[k] - a[k]) / a[k]) if (np.isfinite(a[k]) and abs(a[k]) > 1e-12) else np.nan
        pivot_rows.append(row)
    df_delta = pd.DataFrame(pivot_rows)
    params = pd.DataFrame([
        {"Pengendali": "PID konvensional", "Kp": pid0[0, 0], "Ki": pid0[0, 1], "Kd": pid0[0, 2], "Sumber": "nilai awal manual (asumsi)"},
        {"Pengendali": "ZOA-PID", "Kp": z["best"][0], "Ki": z["best"][1], "Kd": z["best"][2],
         "Sumber": f"hasil optimasi ZOA, ITAE total = {z['best_fitness']:.5f}"},
        {"Pengendali": "Pencarian acak (validasi saja)", "Kp": rs_x[0], "Ki": rs_x[1], "Kd": rs_x[2],
         "Sumber": f"{len(cand)} evaluasi acak, ITAE total = {rs_best:.5f}"}])
    conv = pd.DataFrame({"Iterasi": np.arange(len(z["history"])), "ITAE_total_terbaik": z["history"]})

    C.save_table(cfg, comp.round(6), "m3_perbandingan_pid_zoa_pid")
    C.save_table(cfg, extra.round(6), "m3_pembanding_hanya_droop")
    C.save_table(cfg, df_delta.round(6), "m3_selisih_zoa_vs_pid")
    C.save_table(cfg, params.round(6), "m3_parameter_pid")
    C.save_table(cfg, conv.round(8), "m3_konvergensi_zoa")
    ts = pd.DataFrame({"t_s": tr_pid["t"]})
    for ctrl, tr in (("PID", tr_pid), ("ZOA", tr_zoa)):
        for j, sn in enumerate(SCEN_SHORT):
            ts[f"{ctrl}_{sn}_f_Hz"] = sysp["f0"] + tr["df"][j]; ts[f"{ctrl}_{sn}_dPm_pu"] = tr["dpm"][j]
    ts.iloc[::5].to_csv(C.output_dirs(cfg)["csv"] / "m3_lintasan_frekuensi.csv", index=False, float_format="%.6f")

    res = {"sysp": sysp, "dists": dists, "op": op, "pid0": pid0[0], "zoa": z, "comp": comp, "extra": extra, "delta": df_delta,
           "params": params, "conv": conv, "rs_best": rs_best, "tr_pid": tr_pid, "tr_zoa": tr_zoa, "tr_none": tr_none, "trajectories": ts}
    make_plots(cfg, res)
    log("   Modul 3 selesai (hasil perbandingan hanya dari simulasi di atas; tidak ada kesimpulan yang diasumsikan).")
    return res


# --------------------------------------------------------------------------- grafik
def make_plots(cfg: dict, res: dict) -> None:
    plt.rcParams.update({"font.size": 9.5, "axes.grid": True, "grid.alpha": 0.3, "axes.spines.top": False,
                         "axes.spines.right": False, "figure.constrained_layout.use": True})
    dirs = C.output_dirs(cfg)["grafik"]; dpi = cfg["plots"]["dpi"]
    sysp, dists = res["sysp"], res["dists"]; f0 = sysp["f0"]; t = res["tr_pid"]["t"]
    z = res["zoa"]; p = res["params"]

    fig, ax = plt.subplots(2, 2, figsize=(12, 8))
    for j, a in enumerate(ax.ravel()):
        a.plot(t, f0 + res["tr_none"]["df"][j], color="#bdbdbd", lw=1.1, label="Hanya droop")
        a.plot(t, f0 + res["tr_pid"]["df"][j], color="#e6550d", lw=1.6,
               label=f"PID (Kp={p.Kp[0]:.2f}, Ki={p.Ki[0]:.2f}, Kd={p.Kd[0]:.2f})")
        a.plot(t, f0 + res["tr_zoa"]["df"][j], color="#08519c", lw=1.6,
               label=f"ZOA-PID (Kp={p.Kp[1]:.2f}, Ki={p.Ki[1]:.2f}, Kd={p.Kd[1]:.2f})")
        a.axhline(f0, color="k", lw=0.7, ls="--")
        a.axhspan(f0 - sysp["band"], f0 + sysp["band"], color="green", alpha=0.08)
        a.axvline(sysp["t_d"], color="gray", lw=0.7, ls=":")
        a.set(title=f"{dists[j]['nama']} ({dists[j]['kW']:+.1f} kW pada t = {sysp['t_d']:.0f} s)", xlabel="Waktu (s)", ylabel="Frekuensi (Hz)")
        a.legend(fontsize=7.2)
    fig.suptitle("Respons frekuensi: PID konvensional vs ZOA-PID (model akademik; pita hijau = pita settling)", fontsize=10)
    fig.savefig(dirs / "m3_01_respons_frekuensi_4_gangguan.png", dpi=dpi); plt.close(fig)

    for j, sn in enumerate(SCEN_SHORT):
        fig, ax = plt.subplots(1, 2, figsize=(11.5, 4.2))
        ax[0].plot(t, f0 + res["tr_pid"]["df"][j], color="#e6550d", label="PID konvensional")
        ax[0].plot(t, f0 + res["tr_zoa"]["df"][j], color="#08519c", label="ZOA-PID")
        ax[0].axhline(f0, color="k", lw=0.7, ls="--"); ax[0].set(title=f"Frekuensi - {dists[j]['nama']}", xlabel="Waktu (s)", ylabel="Frekuensi (Hz)")
        ax[0].legend(fontsize=8)
        ax[1].plot(t, res["tr_pid"]["dpm"][j] * sysp["base_kw"], color="#e6550d", label="PID konvensional")
        ax[1].plot(t, res["tr_zoa"]["dpm"][j] * sysp["base_kw"], color="#08519c", label="ZOA-PID")
        ax[1].set(title="Perubahan daya SMR terhadap titik operasi", xlabel="Waktu (s)", ylabel="dPm (kW)"); ax[1].legend(fontsize=8)
        fig.savefig(dirs / f"m3_02_{sn}_frekuensi_dan_daya_SMR.png", dpi=dpi); plt.close(fig)

    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    ax.plot(res["conv"]["Iterasi"], res["conv"]["ITAE_total_terbaik"], marker="o", ms=3, color="#08519c")
    ax.set(title="Konvergensi ZOA (jumlah ITAE empat gangguan)", xlabel="Iterasi", ylabel="ITAE total terbaik")
    fig.savefig(dirs / "m3_03_konvergensi_ZOA.png", dpi=dpi); plt.close(fig)

    comp = res["comp"]
    fig, ax = plt.subplots(1, 3, figsize=(13, 4.2))
    for a, k, ttl in zip(ax, ["Deviasi_maks_Hz", "ITAE", "IAE"], ["Deviasi frekuensi maksimum (Hz)", "ITAE", "IAE"]):
        x = np.arange(4)
        a.bar(x - 0.2, comp[comp.Pengendali == "PID konvensional"][k].values, 0.4, color="#e6550d", label="PID konvensional")
        a.bar(x + 0.2, comp[comp.Pengendali == "ZOA-PID"][k].values, 0.4, color="#08519c", label="ZOA-PID")
        a.set_xticks(x); a.set_xticklabels(SCEN_SHORT); a.set(title=ttl); a.legend(fontsize=8)
    fig.savefig(dirs / "m3_04_perbandingan_indikator.png", dpi=dpi); plt.close(fig)


# --------------------------------------------------------------------------- simulator langkah-demi-langkah (mode interaktif)
class FreqLive:
    """Versi 'online' dari simulate(): persamaan, pembatas, dan anti-windup SAMA, tetapi maju satu langkah dt
    sehingga gangguan dapat diberikan kapan saja (mode demonstrasi pada antarmuka jendela).

    controllers: dict nama -> (Kp, Ki, Kd). Semua pengendali dijalankan berdampingan pada gangguan yang sama.
    """

    def __init__(self, sysp: dict, controllers: dict[str, tuple[float, float, float]]):
        self.sysp = sysp
        self.names = list(controllers)
        g = np.array([controllers[n] for n in self.names], float)
        self.Kp, self.Ki, self.Kd = g[:, 0], g[:, 1], g[:, 2]
        self.reset()

    def reset(self):
        n = len(self.names)
        self.t = 0.0
        self.df = np.zeros(n); self.dpm = np.zeros(n); self.integ = np.zeros(n); self.e_f = np.zeros(n)
        self.u = np.zeros(n)
        self.hist_t = [0.0]; self.hist_df = [self.df.copy()]; self.hist_dpm = [self.dpm.copy()]
        self.event_t0 = None
        self.itae = np.zeros(n); self.iae = np.zeros(n); self.maxdev = np.zeros(n); self.last_out = np.full(n, np.nan)
        self.maxpos = np.zeros(n); self.maxneg = np.zeros(n); self.peak_t = np.full(n, np.nan); self.peak_df = np.zeros(n)
        self.events = []

    def mark_event(self, label: str = ""):
        """Dipanggil saat gangguan baru diberikan: indikator 'sejak gangguan' dimulai ulang."""
        self.event_t0 = self.t
        self.events.append((self.t, label))
        self.itae[:] = 0; self.iae[:] = 0; self.maxdev[:] = 0; self.last_out[:] = np.nan
        self.maxpos[:] = 0; self.maxneg[:] = 0; self.peak_t[:] = np.nan; self.peak_df[:] = 0

    def step(self, dPL: float, dPw: float) -> None:
        sp = self.sysp; dt = sp["dt"]; f0 = sp["f0"]
        e = -self.df
        e_f_new = self.e_f + (dt / (sp["tau_d"] + dt)) * (e - self.e_f)
        de = (e_f_new - self.e_f) / dt; self.e_f = e_f_new
        u_unsat = self.Kp * e + self.Ki * self.integ + self.Kd * de
        u_pid = np.clip(u_unsat, sp["u_min"], sp["u_max"])
        windup = ((u_unsat > sp["u_max"]) & (e > 0)) | ((u_unsat < sp["u_min"]) & (e < 0))
        self.integ = self.integ + np.where(windup, 0.0, e) * dt
        u = u_pid - (self.df / f0) / sp["R"]
        self.u = u
        d_dpm = np.clip((sp["K"] * u - self.dpm) / sp["T"], -sp["ramp"], sp["ramp"])
        if self.event_t0 is not None:
            tt = self.t - self.event_t0; ae = np.abs(self.df)
            self.itae += tt * ae * dt; self.iae += ae * dt
            newpeak = ae > self.maxdev
            self.peak_t = np.where(newpeak, self.t, self.peak_t); self.peak_df = np.where(newpeak, self.df, self.peak_df)
            self.maxdev = np.maximum(self.maxdev, ae)
            self.maxpos = np.maximum(self.maxpos, self.df); self.maxneg = np.maximum(self.maxneg, -self.df)
            out = ae > sp["band"]
            self.last_out = np.where(out, self.t, self.last_out)
        d_df = (f0 / (2.0 * sp["H"])) * (self.dpm + dPw - dPL - sp["D"] * self.df / f0)
        self.df = self.df + d_df * dt
        self.dpm = np.clip(self.dpm + d_dpm * dt, sp["dpm_lo"], sp["dpm_hi"])
        self.t += dt
        self.hist_t.append(self.t); self.hist_df.append(self.df.copy()); self.hist_dpm.append(self.dpm.copy())

    def freq(self, name: str) -> float:
        return self.sysp["f0"] + float(self.df[self.names.index(name)])

    def settling_estimate(self, i: int) -> float | None:
        """Waktu sejak gangguan terakhir sampai deviasi tetap di dalam pita (None bila belum ada atau belum tenang)."""
        if self.event_t0 is None:
            return None
        if abs(self.df[i]) > self.sysp["band"]:
            return None
        lo = self.last_out[i]
        return 0.0 if np.isnan(lo) else float(lo + self.sysp["dt"] - self.event_t0)


def quick_eval(cfg: dict, op: dict, zoa_gains, pid_gains=None, point: dict | None = None) -> dict:
    """Delapan pengujian dengan gain ZOA yang SUDAH ada (tanpa optimasi ulang): cepat (~1 detik).

    Dipakai antarmuka jendela; struktur hasilnya sama dengan run() sehingga dapat digambar dengan fungsi yang sama.
    """
    sysp = system_params(cfg, op, point)
    dists = disturbances(cfg, op, sysp["base_kw"], sysp["Pw0_pu"] * sysp["base_kw"])
    F = cfg["frequency"]
    pid0 = np.array([pid_gains if pid_gains is not None else
                     [F["pid_conventional"]["Kp"], F["pid_conventional"]["Ki"], F["pid_conventional"]["Kd"]]], float)
    zg = np.array([zoa_gains], float)
    df_pid, tr_pid = evaluate_controller("PID konvensional", pid0, sysp, dists)
    df_zoa, tr_zoa = evaluate_controller("ZOA-PID", zg, sysp, dists)
    df_none, tr_none = evaluate_controller("Hanya droop (Kp=Ki=Kd=0)", np.zeros((1, 3)), sysp, dists)
    params = pd.DataFrame([
        {"Pengendali": "PID konvensional", "Kp": pid0[0, 0], "Ki": pid0[0, 1], "Kd": pid0[0, 2], "Sumber": "nilai awal manual (asumsi)"},
        {"Pengendali": "ZOA-PID", "Kp": zg[0, 0], "Ki": zg[0, 1], "Kd": zg[0, 2], "Sumber": "gain ZOA yang tersimpan/hasil optimasi sebelumnya"}])
    return {"sysp": sysp, "dists": dists, "op": op, "pid0": pid0[0], "zoa": None, "comp": pd.concat([df_pid, df_zoa], ignore_index=True),
            "extra": df_none, "params": params, "conv": None, "rs_best": None, "tr_pid": tr_pid, "tr_zoa": tr_zoa, "tr_none": tr_none}
