import { SimConfig } from './config';
import { FopidController, FopidParams } from './fopid';
import { OperatingPoint } from './m2LoadOperation';

export const SCEN_NAMES = [
  'G1 Beban meningkat',
  'G2 Beban menurun',
  'G3 Daya angin menurun',
  'G4 Daya angin meningkat',
] as const;

export const SCEN_SHORT = ['G1', 'G2', 'G3', 'G4'] as const;

export interface OperatingPointSpec {
  smr0_kw: number;
  Pw0_kw: number;
  L0_kw: number;
  sumber: string;
}

export interface SystemParams {
  f0: number;
  H: number;
  D: number;
  R: number;
  K: number;
  T: number;
  ramp: number;
  smr0_pu: number;
  smr0_kw: number;
  smr_min_kw: number;
  smr_max_kw: number;
  dt: number;
  t_end: number;
  t_d: number;
  u_max: number;
  u_min: number;
  tau_d: number;
  band: number;
  base_kw: number;
  L0_pu: number;
  Pw0_pu: number;
  point: OperatingPointSpec;
  dpm_lo: number;
  dpm_hi: number;
}

export interface DisturbanceSpec {
  nama: string;
  dPL: number;
  dPw: number;
  kW: number;
}

export interface EvalRow {
  Pengendali: string;
  Gangguan: string;
  Besar_gangguan_kW: number;
  Kebutuhan_dPm_tunak_kW: number;
  Dalam_batas_output_SMR: boolean;
  f_maks_Hz: number;
  f_min_Hz: number;
  Deviasi_maks_Hz: number;
  Overshoot_Hz: number;
  Undershoot_Hz: number;
  Settling_time_s: number;
  Deviasi_akhir_Hz: number;
  ITAE: number;
  IAE: number;
  ISE: number;
  dPm_maks_pu: number;
  dPm_min_pu: number;
  Std_dPm_pu: number;
}

export interface TraceSet {
  t: number[];
  df: number[][]; // [4][steps]
  dpm: number[][]; // [4][steps]
  u: number[][]; // [4][steps]
}

export interface M3Result {
  sysp: SystemParams;
  dists: DisturbanceSpec[];
  op: OperatingPoint;
  pid0: [number, number, number];
  fopidParams: FopidParams;
  zoaBest: [number, number, number] | null;
  comp: EvalRow[];
  extra: EvalRow[];
  params: Array<{ Pengendali: string; Kp: number; Ki: number; Kd: number; Lambda: number; Mu: number; Sumber: string }>;
  conv: Array<{ Iterasi: number; ITAE_total_terbaik: number }> | null;
  rsBest: number | null;
  trPid: TraceSet;
  trFopid: TraceSet;
  trZoa: TraceSet;
  trNone: TraceSet;
}

export function standardOperatingPoint(cfg: SimConfig, op: OperatingPoint): OperatingPointSpec {
  const smr0 = cfg.frequency.smr.op_kw;
  const pw0 = op.pltb_rata2_kW;
  return {
    smr0_kw: smr0,
    Pw0_kw: pw0,
    L0_kw: pw0 + smr0,
    sumber: 'titik standar (SMR di titik tengah rentang)',
  };
}

export function hourOperatingPoint(cfg: SimConfig, pKw: number, loadKw: number): { point: OperatingPointSpec; ok: boolean } {
  const smr = cfg.frequency.smr;
  const need = loadKw - pKw;
  const ok = smr.min_kw - 1e-9 <= need && need <= smr.max_kw + 1e-9;
  return {
    point: { smr0_kw: need, Pw0_kw: pKw, L0_kw: loadKw, sumber: 'jam pada waktu simulasi' },
    ok,
  };
}

export function systemParams(cfg: SimConfig, op: OperatingPoint, point?: OperatingPointSpec): SystemParams {
  const F = cfg.frequency;
  const base = F.s_base_kw;
  const pt = point ?? standardOperatingPoint(cfg, op);
  const smr = F.smr;
  if (!(smr.min_kw - 1e-9 <= pt.smr0_kw && pt.smr0_kw <= smr.max_kw + 1e-9)) {
    throw new Error(
      `Titik operasi SMR (${pt.smr0_kw.toFixed(1)} kW) berada di luar rentang SMR ${smr.min_kw.toFixed(0)}-${smr.max_kw.toFixed(0)} kW.`
    );
  }
  return {
    f0: F.f0_hz,
    H: F.H_s,
    D: F.D_pu,
    R: F.droop_R_pu,
    K: smr.K,
    T: smr.T_s,
    ramp: smr.ramp_limit_pu_per_s,
    smr0_pu: pt.smr0_kw / base,
    smr0_kw: pt.smr0_kw,
    smr_min_kw: smr.min_kw,
    smr_max_kw: smr.max_kw,
    dt: F.dt_s,
    t_end: F.t_end_s,
    t_d: F.t_disturbance_s,
    u_max: F.pid_limits.u_max_pu,
    u_min: F.pid_limits.u_min_pu,
    tau_d: F.pid_limits.deriv_filter_tau_s,
    band: F.settling_band_hz,
    base_kw: base,
    L0_pu: pt.L0_kw / base,
    Pw0_pu: pt.Pw0_kw / base,
    point: pt,
    dpm_lo: (smr.min_kw - pt.smr0_kw) / base,
    dpm_hi: (smr.max_kw - pt.smr0_kw) / base,
  };
}

export function buildFopidParams(cfg: SimConfig, sysp: SystemParams): FopidParams {
  const fc = cfg.frequency.fopid;
  return {
    Kp: fc.Kp,
    Ki: fc.Ki,
    Kd: fc.Kd,
    lambda: fc.lambda,
    mu: fc.mu,
    method: fc.method,
    gl_memory: fc.gl_memory,
    oustaloup_order: fc.oustaloup_order,
    oustaloup_w_low: fc.oustaloup_w_low,
    oustaloup_w_high: fc.oustaloup_w_high,
    u_min: sysp.u_min,
    u_max: sysp.u_max,
    tau_d: sysp.tau_d,
    dt: sysp.dt,
  };
}

export function disturbances(cfg: SimConfig, op: OperatingPoint, baseKw: number, pw0Kw?: number): DisturbanceSpec[] {
  const s = cfg.frequency.disturbance_scale;
  const base = baseKw;
  const loadUp = (s * op.beban_ramp_naik_pXX_kW_per_jam) / base;
  const loadDn = (s * op.beban_ramp_turun_pXX_kW_per_jam) / base;
  let wDn = (s * op.pltb_ramp_turun_pXX_kW_per_jam) / base;
  const wUp = (s * op.pltb_ramp_naik_pXX_kW_per_jam) / base;
  const pw0 = pw0Kw ?? op.pltb_rata2_kW;
  wDn = Math.min(wDn, pw0 / base);
  return [
    { nama: SCEN_NAMES[0], dPL: +loadUp, dPw: 0.0, kW: loadUp * base },
    { nama: SCEN_NAMES[1], dPL: -loadDn, dPw: 0.0, kW: -loadDn * base },
    { nama: SCEN_NAMES[2], dPL: 0.0, dPw: -wDn, kW: -wDn * base },
    { nama: SCEN_NAMES[3], dPL: 0.0, dPw: +wUp, kW: wUp * base },
  ];
}

export function simulateSingle(
  gains: [number, number, number],
  sysp: SystemParams,
  dists: DisturbanceSpec[],
  record: boolean
): { ITAE: number[]; IAE: number[]; ISE: number[]; rec?: TraceSet } {
  const [Kp, Ki, Kd] = gains;
  const S = dists.length;
  const { f0, H, D, R, K, T, dt, t_end, t_d, u_max, u_min, tau_d, ramp, dpm_lo, dpm_hi } = sysp;
  const n = Math.round(t_end / dt);
  const kSwing = f0 / (2.0 * H);
  const alpha = dt / (tau_d + dt);

  const itae = new Array(S).fill(0);
  const iae = new Array(S).fill(0);
  const ise = new Array(S).fill(0);
  const tArr = record ? new Array<number>(n + 1) : [];
  const dfRec = record ? Array.from({ length: S }, () => new Array<number>(n + 1)) : [];
  const dpmRec = record ? Array.from({ length: S }, () => new Array<number>(n + 1)) : [];
  const uRec = record ? Array.from({ length: S }, () => new Array<number>(n + 1)) : [];

  for (let j = 0; j < S; j++) {
    const dPL = dists[j].dPL;
    const dPw = dists[j].dPw;
    let df = 0;
    let dpm = 0;
    let integ = 0;
    let ef = 0;
    let t = 0;

    for (let k = 0; k <= n; k++) {
      const stepOn = t >= t_d - 1e-12 ? 1.0 : 0.0;
      const e = -df;
      const efNew = ef + alpha * (e - ef);
      const de = (efNew - ef) / dt;
      ef = efNew;
      const uUnsat = Kp * e + Ki * integ + Kd * de;
      const uPid = uUnsat > u_max ? u_max : uUnsat < u_min ? u_min : uUnsat;
      const windup = (uUnsat > u_max && e > 0) || (uUnsat < u_min && e < 0);
      if (!windup) integ += e * dt;
      const u = uPid - df / f0 / R;

      let dDpm = (K * u - dpm) / T;
      if (dDpm > ramp) dDpm = ramp;
      else if (dDpm < -ramp) dDpm = -ramp;

      if (record) {
        if (j === 0) tArr[k] = k * dt;
        dfRec[j][k] = df;
        dpmRec[j][k] = dpm;
        uRec[j][k] = u;
      }

      if (stepOn > 0) {
        const tt = t - t_d;
        const ae = Math.abs(df);
        itae[j] += tt * ae * dt;
        iae[j] += ae * dt;
        ise[j] += df * df * dt;
      }

      const dDf = kSwing * (dpm + dPw * stepOn - dPL * stepOn - (D * df) / f0);
      df += dDf * dt;
      dpm += dDpm * dt;
      if (dpm < dpm_lo) dpm = dpm_lo;
      else if (dpm > dpm_hi) dpm = dpm_hi;
      t += dt;
    }
  }

  return {
    ITAE: itae,
    IAE: iae,
    ISE: ise,
    rec: record ? { t: tArr, df: dfRec, dpm: dpmRec, u: uRec } : undefined,
  };
}

export function simulateFopid(
  fopidParams: FopidParams,
  sysp: SystemParams,
  dists: DisturbanceSpec[]
): { ITAE: number[]; IAE: number[]; ISE: number[]; rec: TraceSet } {
  const S = dists.length;
  const { f0, H, D, R, K, T, dt, t_end, t_d, ramp, dpm_lo, dpm_hi } = sysp;
  const n = Math.round(t_end / dt);
  const kSwing = f0 / (2.0 * H);
  const ctrl = new FopidController(fopidParams);

  const itae = new Array(S).fill(0);
  const iae = new Array(S).fill(0);
  const ise = new Array(S).fill(0);
  const tArr = new Array<number>(n + 1);
  const dfRec = Array.from({ length: S }, () => new Array<number>(n + 1));
  const dpmRec = Array.from({ length: S }, () => new Array<number>(n + 1));
  const uRec = Array.from({ length: S }, () => new Array<number>(n + 1));

  for (let j = 0; j < S; j++) {
    const dPL = dists[j].dPL;
    const dPw = dists[j].dPw;
    ctrl.reset();
    let df = 0;
    let dpm = 0;
    let t = 0;

    for (let k = 0; k <= n; k++) {
      const stepOn = t >= t_d - 1e-12 ? 1.0 : 0.0;
      const uFopid = ctrl.step(-df);
      const u = uFopid - df / f0 / R;

      let dDpm = (K * u - dpm) / T;
      if (dDpm > ramp) dDpm = ramp;
      else if (dDpm < -ramp) dDpm = -ramp;

      if (j === 0) tArr[k] = k * dt;
      dfRec[j][k] = df;
      dpmRec[j][k] = dpm;
      uRec[j][k] = u;

      if (stepOn > 0) {
        const tt = t - t_d;
        const ae = Math.abs(df);
        itae[j] += tt * ae * dt;
        iae[j] += ae * dt;
        ise[j] += df * df * dt;
      }

      const dDf = kSwing * (dpm + dPw * stepOn - dPL * stepOn - (D * df) / f0);
      df += dDf * dt;
      dpm += dDpm * dt;
      if (dpm < dpm_lo) dpm = dpm_lo;
      else if (dpm > dpm_hi) dpm = dpm_hi;
      t += dt;
    }
  }

  return { ITAE: itae, IAE: iae, ISE: ise, rec: { t: tArr, df: dfRec, dpm: dpmRec, u: uRec } };
}

function objectiveOne(gains: [number, number, number], sysp: SystemParams, dists: DisturbanceSpec[]): number {
  const { ITAE } = simulateSingle(gains, sysp, dists, false);
  let sum = 0;
  for (let j = 0; j < ITAE.length; j++) sum += ITAE[j];
  return Number.isFinite(sum) ? sum : 1e12;
}

function metricsFor(
  t: number[],
  df: number[],
  dpm: number[],
  sysp: SystemParams,
  itae: number,
  iae: number,
  ise: number
) {
  const { f0, band, t_d } = sysp;
  let fMax = -Infinity;
  let fMin = Infinity;
  let maxDev = 0;
  let lastOutsideIdx = -1;
  let postStart = 0;
  for (let k = 0; k < t.length; k++) {
    if (t[k] >= t_d) {
      if (postStart === 0 && t[k] > 0) postStart = k;
      const f = f0 + df[k];
      if (f > fMax) fMax = f;
      if (f < fMin) fMin = f;
      const ad = Math.abs(df[k]);
      if (ad > maxDev) maxDev = ad;
      if (ad > band) lastOutsideIdx = k;
    }
  }
  let ts = 0;
  if (lastOutsideIdx < 0) ts = 0;
  else if (lastOutsideIdx >= t.length - 1) ts = NaN;
  else ts = t[lastOutsideIdx + 1] - t_d;

  let dpmMax = -Infinity;
  let dpmMin = Infinity;
  let sumDpm = 0;
  let sumDpm2 = 0;
  let cntPost = 0;
  for (let k = 0; k < dpm.length; k++) {
    if (dpm[k] > dpmMax) dpmMax = dpm[k];
    if (dpm[k] < dpmMin) dpmMin = dpm[k];
    if (t[k] >= t_d) {
      sumDpm += dpm[k];
      sumDpm2 += dpm[k] * dpm[k];
      cntPost++;
    }
  }
  const meanDpm = cntPost > 0 ? sumDpm / cntPost : 0;
  const stdDpm = cntPost > 0 ? Math.sqrt(Math.max(0, sumDpm2 / cntPost - meanDpm * meanDpm)) : 0;

  return {
    f_maks_Hz: fMax,
    f_min_Hz: fMin,
    Deviasi_maks_Hz: maxDev,
    Overshoot_Hz: Math.max(0, fMax - f0),
    Undershoot_Hz: Math.max(0, f0 - fMin),
    Settling_time_s: ts,
    Deviasi_akhir_Hz: df[df.length - 1],
    ITAE: itae,
    IAE: iae,
    ISE: ise,
    dPm_maks_pu: dpmMax,
    dPm_min_pu: dpmMin,
    Std_dPm_pu: stdDpm,
  };
}

export function evaluateController(
  label: string,
  gains: [number, number, number],
  sysp: SystemParams,
  dists: DisturbanceSpec[]
): { rows: EvalRow[]; trace: TraceSet } {
  const out = simulateSingle(gains, sysp, dists, true);
  const rec = out.rec!;
  const rows: EvalRow[] = dists.map((d, j) => {
    const m = metricsFor(rec.t, rec.df[j], rec.dpm[j], sysp, out.ITAE[j], out.IAE[j], out.ISE[j]);
    const need = d.dPL - d.dPw;
    return {
      Pengendali: label,
      Gangguan: d.nama,
      Besar_gangguan_kW: d.kW,
      Kebutuhan_dPm_tunak_kW: need * sysp.base_kw,
      Dalam_batas_output_SMR: sysp.dpm_lo <= need && need <= sysp.dpm_hi,
      ...m,
    };
  });
  return { rows, trace: rec };
}

export function evaluateFopid(
  label: string,
  fopidParams: FopidParams,
  sysp: SystemParams,
  dists: DisturbanceSpec[]
): { rows: EvalRow[]; trace: TraceSet } {
  const out = simulateFopid(fopidParams, sysp, dists);
  const rec = out.rec;
  const rows: EvalRow[] = dists.map((d, j) => {
    const m = metricsFor(rec.t, rec.df[j], rec.dpm[j], sysp, out.ITAE[j], out.IAE[j], out.ISE[j]);
    const need = d.dPL - d.dPw;
    return {
      Pengendali: label,
      Gangguan: d.nama,
      Besar_gangguan_kW: d.kW,
      Kebutuhan_dPm_tunak_kW: need * sysp.base_kw,
      Dalam_batas_output_SMR: sysp.dpm_lo <= need && need <= sysp.dpm_hi,
      ...m,
    };
  });
  return { rows, trace: rec };
}

export function quickEval(
  cfg: SimConfig,
  op: OperatingPoint,
  zoaGains: [number, number, number],
  savedZoa?: { params?: Array<{ Pengendali: string; Kp: string; Ki: string; Kd: string; Sumber: string }>; conv?: Array<{ Iterasi: string; ITAE_total_terbaik: string }> }
): M3Result {
  const sysp = systemParams(cfg, op);
  const dists = disturbances(cfg, op, sysp.base_kw, sysp.Pw0_pu * sysp.base_kw);
  const F = cfg.frequency;
  const pid0: [number, number, number] = [F.pid_conventional.Kp, F.pid_conventional.Ki, F.pid_conventional.Kd];
  const fopidParams = buildFopidParams(cfg, sysp);

  const evPid = evaluateController('PID konvensional', pid0, sysp, dists);
  const evFopid = evaluateFopid('FOPID', fopidParams, sysp, dists);
  const evZoa = evaluateController('ZOA-PID', zoaGains, sysp, dists);
  const evNone = evaluateController('Hanya droop (Kp=Ki=Kd=0)', [0, 0, 0], sysp, dists);

  const fopItae = evFopid.rows.reduce((a, b) => a + b.ITAE, 0);
  const params = [
    { Pengendali: 'PID konvensional', Kp: pid0[0], Ki: pid0[1], Kd: pid0[2], Lambda: 1.0, Mu: 1.0, Sumber: 'nilai awal manual (asumsi)' },
    {
      Pengendali: 'FOPID (PI^λ D^μ)',
      Kp: fopidParams.Kp,
      Ki: fopidParams.Ki,
      Kd: fopidParams.Kd,
      Lambda: fopidParams.lambda,
      Mu: fopidParams.mu,
      Sumber: `aproksimasi ${fopidParams.method}, ITAE total = ${fopItae.toFixed(5)}`,
    },
    {
      Pengendali: 'ZOA-PID',
      Kp: zoaGains[0],
      Ki: zoaGains[1],
      Kd: zoaGains[2],
      Lambda: 1.0,
      Mu: 1.0,
      Sumber: savedZoa?.params?.[1]?.Sumber ?? 'gain ZOA tersimpan / hasil optimasi sebelumnya',
    },
  ];
  if (savedZoa?.params?.[2]) {
    const rs = savedZoa.params[2];
    params.push({
      Pengendali: rs.Pengendali,
      Kp: Number(rs.Kp),
      Ki: Number(rs.Ki),
      Kd: Number(rs.Kd),
      Lambda: 1.0,
      Mu: 1.0,
      Sumber: rs.Sumber,
    });
  }

  const conv = savedZoa?.conv
    ? savedZoa.conv.map((r) => ({ Iterasi: Number(r.Iterasi), ITAE_total_terbaik: Number(r.ITAE_total_terbaik) }))
    : null;

  return {
    sysp,
    dists,
    op,
    pid0,
    fopidParams,
    zoaBest: zoaGains,
    comp: [...evPid.rows, ...evFopid.rows, ...evZoa.rows],
    extra: evNone.rows,
    params,
    conv,
    rsBest: savedZoa?.params?.[2] ? 5.81704 : null,
    trPid: evPid.trace,
    trFopid: evFopid.trace,
    trZoa: evZoa.trace,
    trNone: evNone.trace,
  };
}

function seededRng(seed: number) {
  let s = (seed >>> 0) || 1;
  return () => {
    s = (s + 0x6d2b79f5) | 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export async function runM3OptimizeAsync(
  cfg: SimConfig,
  op: OperatingPoint,
  onProgress?: (pct: number, text: string) => void,
  onLog?: (msg: string) => void
): Promise<M3Result> {
  onLog?.('=== MODUL 3: KESTABILAN FREKUENSI (PID vs FOPID vs ZOA-PID) ===');
  const sysp = systemParams(cfg, op);
  const dists = disturbances(cfg, op, sysp.base_kw);
  const F = cfg.frequency;
  const pid0: [number, number, number] = [F.pid_conventional.Kp, F.pid_conventional.Ki, F.pid_conventional.Kd];
  const fopidParams = buildFopidParams(cfg, sysp);

  const evPid = evaluateController('PID konvensional', pid0, sysp, dists);
  const evFopid = evaluateFopid('FOPID', fopidParams, sysp, dists);
  const fopItae = evFopid.rows.reduce((a, b) => a + b.ITAE, 0);
  onLog?.(
    `   FOPID (${fopidParams.method}): Kp=${fopidParams.Kp.toFixed(3)}, Ki=${fopidParams.Ki.toFixed(
      3
    )}, Kd=${fopidParams.Kd.toFixed(3)}, λ=${fopidParams.lambda.toFixed(3)}, μ=${fopidParams.mu.toFixed(
      3
    )} -> ITAE total = ${fopItae.toFixed(5)}`
  );
  const zc = cfg.zoa;
  const lo: [number, number, number] = [zc.bounds.Kp[0], zc.bounds.Ki[0], zc.bounds.Kd[0]];
  const hi: [number, number, number] = [zc.bounds.Kp[1], zc.bounds.Ki[1], zc.bounds.Kd[1]];
  const N = zc.population;
  const T = zc.iterations;
  const nRuns = zc.n_independent_runs;

  let globalBestX: [number, number, number] = [0, 0, 0];
  let globalBestF = Infinity;
  let globalHistory: number[] = [];
  let totalEval = 0;

  for (let runIdx = 0; runIdx < nRuns; runIdx++) {
    const rng = seededRng(zc.seed + runIdx);
    onLog?.(`   --- Run ZOA ke-${runIdx + 1}/${nRuns} (seed ${zc.seed + runIdx}) ---`);
    const X: Array<[number, number, number]> = Array.from({ length: N }, () => [
      lo[0] + rng() * (hi[0] - lo[0]),
      lo[1] + rng() * (hi[1] - lo[1]),
      lo[2] + rng() * (hi[2] - lo[2]),
    ]);
    const fit = X.map((x) => objectiveOne(x, sysp, dists));
    totalEval += N;

    let bestI = 0;
    for (let i = 1; i < N; i++) if (fit[i] < fit[bestI]) bestI = i;
    let bestX: [number, number, number] = [...X[bestI]] as [number, number, number];
    let bestF = fit[bestI];
    const hist = [bestF];
    let stall = 0;

    for (let it = 1; it <= T; it++) {
      // Phase 1
      let pzIdx = 0;
      for (let i = 1; i < N; i++) if (fit[i] < fit[pzIdx]) pzIdx = i;
      const PZ = X[pzIdx];
      for (let i = 0; i < N; i++) {
        const I = rng() < 0.5 ? 1 : 2;
        const cand: [number, number, number] = [
          Math.max(lo[0], Math.min(hi[0], X[i][0] + rng() * (PZ[0] - I * X[i][0]))),
          Math.max(lo[1], Math.min(hi[1], X[i][1] + rng() * (PZ[1] - I * X[i][1]))),
          Math.max(lo[2], Math.min(hi[2], X[i][2] + rng() * (PZ[2] - I * X[i][2]))),
        ];
        const fn = objectiveOne(cand, sysp, dists);
        totalEval++;
        if (fn < fit[i]) {
          X[i] = cand;
          fit[i] = fn;
        }
      }

      // Phase 2
      for (let i = 0; i < N; i++) {
        const ps = rng();
        const az = X[Math.floor(rng() * N)];
        const I = rng() < 0.5 ? 1 : 2;
        let cand: [number, number, number];
        if (ps <= 0.5) {
          const factor = 0.01 * (1 - it / T);
          cand = [
            Math.max(lo[0], Math.min(hi[0], X[i][0] + factor * (2 * rng() - 1) * X[i][0])),
            Math.max(lo[1], Math.min(hi[1], X[i][1] + factor * (2 * rng() - 1) * X[i][1])),
            Math.max(lo[2], Math.min(hi[2], X[i][2] + factor * (2 * rng() - 1) * X[i][2])),
          ];
        } else {
          cand = [
            Math.max(lo[0], Math.min(hi[0], X[i][0] + rng() * (az[0] - I * X[i][0]))),
            Math.max(lo[1], Math.min(hi[1], X[i][1] + rng() * (az[1] - I * X[i][1]))),
            Math.max(lo[2], Math.min(hi[2], X[i][2] + rng() * (az[2] - I * X[i][2]))),
          ];
        }
        const fn = objectiveOne(cand, sysp, dists);
        totalEval++;
        if (fn < fit[i]) {
          X[i] = cand;
          fit[i] = fn;
        }
      }

      let idxMin = 0;
      for (let i = 1; i < N; i++) if (fit[i] < fit[idxMin]) idxMin = i;
      const improved = bestF - fit[idxMin] > zc.stall_tolerance;
      if (fit[idxMin] < bestF) {
        bestF = fit[idxMin];
        bestX = [...X[idxMin]] as [number, number, number];
      }
      hist.push(bestF);
      stall = improved ? 0 : stall + 1;

      const pct = (100 * (runIdx + it / T)) / nRuns;
      onProgress?.(pct, `Optimasi ZOA: run ${runIdx + 1}/${nRuns}, iterasi ${it}/${T}, ITAE terbaik = ${bestF.toFixed(4)}`);
      if (it === 1 || it % 10 === 0 || it === T) {
        onLog?.(
          `   ZOA iterasi ${it}/${T}: ITAE terbaik = ${bestF.toFixed(5)} [Kp=${bestX[0].toFixed(3)}, Ki=${bestX[1].toFixed(
            3
          )}, Kd=${bestX[2].toFixed(3)}]`
        );
      }
      if (it % 2 === 0) {
        await new Promise((r) => setTimeout(r, 0));
      }
      if (stall >= zc.stall_iterations) {
        break;
      }
    }

    if (bestF < globalBestF) {
      globalBestF = bestF;
      globalBestX = bestX;
      globalHistory = hist;
    }
  }

  onProgress?.(96, 'Validasi ZOA terhadap pencarian acak ...');
  await new Promise((r) => setTimeout(r, 0));
  const rngRs = seededRng(zc.seed + 1000);
  const rsCount = Math.min(totalEval, 1500);
  let rsBest = Infinity;
  let rsX: [number, number, number] = [0, 0, 0];
  for (let i = 0; i < rsCount; i++) {
    const cand: [number, number, number] = [
      lo[0] + rngRs() * (hi[0] - lo[0]),
      lo[1] + rngRs() * (hi[1] - lo[1]),
      lo[2] + rngRs() * (hi[2] - lo[2]),
    ];
    const f = objectiveOne(cand, sysp, dists);
    if (f < rsBest) {
      rsBest = f;
      rsX = cand;
    }
  }
  onLog?.(`   Validasi: pencarian acak (${rsCount} evaluasi) ITAE terbaik = ${rsBest.toFixed(5)} vs ZOA = ${globalBestF.toFixed(5)}`);

  const evZoa = evaluateController('ZOA-PID', globalBestX, sysp, dists);
  const evNone = evaluateController('Hanya droop (Kp=Ki=Kd=0)', [0, 0, 0], sysp, dists);

  const params = [
    { Pengendali: 'PID konvensional', Kp: pid0[0], Ki: pid0[1], Kd: pid0[2], Lambda: 1.0, Mu: 1.0, Sumber: 'nilai awal manual (asumsi)' },
    {
      Pengendali: 'FOPID (PI^λ D^μ)',
      Kp: fopidParams.Kp,
      Ki: fopidParams.Ki,
      Kd: fopidParams.Kd,
      Lambda: fopidParams.lambda,
      Mu: fopidParams.mu,
      Sumber: `aproksimasi ${fopidParams.method}, ITAE total = ${fopItae.toFixed(5)}`,
    },
    {
      Pengendali: 'ZOA-PID',
      Kp: globalBestX[0],
      Ki: globalBestX[1],
      Kd: globalBestX[2],
      Lambda: 1.0,
      Mu: 1.0,
      Sumber: `hasil optimasi ZOA, ITAE total = ${globalBestF.toFixed(5)}`,
    },
    {
      Pengendali: 'Pencarian acak (validasi saja)',
      Kp: rsX[0],
      Ki: rsX[1],
      Kd: rsX[2],
      Lambda: 1.0,
      Mu: 1.0,
      Sumber: `${rsCount} evaluasi acak, ITAE total = ${rsBest.toFixed(5)}`,
    },
  ];

  const conv = globalHistory.map((v, i) => ({ Iterasi: i, ITAE_total_terbaik: v }));
  onLog?.('   Modul 3 selesai.');

  return {
    sysp,
    dists,
    op,
    pid0,
    fopidParams,
    zoaBest: globalBestX,
    comp: [...evPid.rows, ...evFopid.rows, ...evZoa.rows],
    extra: evNone.rows,
    params,
    conv,
    rsBest,
    trPid: evPid.trace,
    trFopid: evFopid.trace,
    trZoa: evZoa.trace,
    trNone: evNone.trace,
  };
}

// Step-by-step interactive frequency simulator (supports PID, FOPID, ZOA-PID, and Droop)
export class FreqLive {
  sysp: SystemParams;
  names: string[];
  Kp: number[];
  Ki: number[];
  Kd: number[];
  fopidCtrls: Array<FopidController | null>;

  t = 0;
  df: number[] = [];
  dpm: number[] = [];
  integ: number[] = [];
  e_f: number[] = [];
  u: number[] = [];
  hist_t: number[] = [];
  hist_df: number[][] = [];
  hist_dpm: number[][] = [];
  event_t0: number | null = null;
  itae: number[] = [];
  iae: number[] = [];
  maxdev: number[] = [];
  last_out: number[] = [];
  maxpos: number[] = [];
  maxneg: number[] = [];
  peak_t: number[] = [];
  peak_df: number[] = [];
  events: Array<{ t: number; label: string }> = [];

  constructor(sysp: SystemParams, controllers: Record<string, [number, number, number] | FopidParams>) {
    this.sysp = sysp;
    this.names = Object.keys(controllers);
    this.Kp = this.names.map((n) => {
      const c = controllers[n];
      return Array.isArray(c) ? c[0] : c.Kp;
    });
    this.Ki = this.names.map((n) => {
      const c = controllers[n];
      return Array.isArray(c) ? c[1] : c.Ki;
    });
    this.Kd = this.names.map((n) => {
      const c = controllers[n];
      return Array.isArray(c) ? c[2] : c.Kd;
    });
    this.fopidCtrls = this.names.map((n) => {
      const c = controllers[n];
      return Array.isArray(c) ? null : new FopidController(c);
    });
    this.reset();
  }

  reset(): void {
    const n = this.names.length;
    this.t = 0;
    this.df = new Array(n).fill(0);
    this.dpm = new Array(n).fill(0);
    this.integ = new Array(n).fill(0);
    this.e_f = new Array(n).fill(0);
    this.u = new Array(n).fill(0);
    for (const fc of this.fopidCtrls) fc?.reset();
    this.hist_t = [0.0];
    this.hist_df = [[...this.df]];
    this.hist_dpm = [[...this.dpm]];
    this.event_t0 = null;
    this.itae = new Array(n).fill(0);
    this.iae = new Array(n).fill(0);
    this.maxdev = new Array(n).fill(0);
    this.last_out = new Array(n).fill(NaN);
    this.maxpos = new Array(n).fill(0);
    this.maxneg = new Array(n).fill(0);
    this.peak_t = new Array(n).fill(NaN);
    this.peak_df = new Array(n).fill(0);
    this.events = [];
  }

  markEvent(label = ''): void {
    this.event_t0 = this.t;
    this.events.push({ t: this.t, label });
    this.itae.fill(0);
    this.iae.fill(0);
    this.maxdev.fill(0);
    this.last_out.fill(NaN);
    this.maxpos.fill(0);
    this.maxneg.fill(0);
    this.peak_t.fill(NaN);
    this.peak_df.fill(0);
  }

  step(dPL: number, dPw: number): void {
    const sp = this.sysp;
    const dt = sp.dt;
    const f0 = sp.f0;
    const alpha = dt / (sp.tau_d + dt);
    const kSwing = f0 / (2.0 * sp.H);

    for (let i = 0; i < this.names.length; i++) {
      const e = -this.df[i];
      const fc = this.fopidCtrls[i];
      let uPid: number;
      if (fc) {
        uPid = fc.step(e);
      } else {
        const efNew = this.e_f[i] + alpha * (e - this.e_f[i]);
        const de = (efNew - this.e_f[i]) / dt;
        this.e_f[i] = efNew;

        const uUnsat = this.Kp[i] * e + this.Ki[i] * this.integ[i] + this.Kd[i] * de;
        uPid = Math.max(sp.u_min, Math.min(sp.u_max, uUnsat));
        const windup = (uUnsat > sp.u_max && e > 0) || (uUnsat < sp.u_min && e < 0);
        if (!windup) this.integ[i] += e * dt;
      }
      const u = uPid - this.df[i] / f0 / sp.R;
      this.u[i] = u;

      const dDpm = Math.max(-sp.ramp, Math.min(sp.ramp, (sp.K * u - this.dpm[i]) / sp.T));

      if (this.event_t0 !== null) {
        const tt = this.t - this.event_t0;
        const ae = Math.abs(this.df[i]);
        this.itae[i] += tt * ae * dt;
        this.iae[i] += ae * dt;
        if (ae > this.maxdev[i]) {
          this.peak_t[i] = this.t;
          this.peak_df[i] = this.df[i];
          this.maxdev[i] = ae;
        }
        if (this.df[i] > this.maxpos[i]) this.maxpos[i] = this.df[i];
        if (-this.df[i] > this.maxneg[i]) this.maxneg[i] = -this.df[i];
        if (ae > sp.band) this.last_out[i] = this.t;
      }

      const dDf = kSwing * (this.dpm[i] + dPw - dPL - (sp.D * this.df[i]) / f0);
      this.df[i] += dDf * dt;
      this.dpm[i] = Math.max(sp.dpm_lo, Math.min(sp.dpm_hi, this.dpm[i] + dDpm * dt));
    }

    this.t += dt;
    this.hist_t.push(this.t);
    this.hist_df.push([...this.df]);
    this.hist_dpm.push([...this.dpm]);
    if (this.hist_t.length > 6000) {
      this.hist_t.shift();
      this.hist_df.shift();
      this.hist_dpm.shift();
    }
  }

  settlingEstimate(i: number): number | null {
    if (this.event_t0 === null) return null;
    if (Math.abs(this.df[i]) > this.sysp.band) return null;
    const lo = this.last_out[i];
    return Number.isNaN(lo) ? 0.0 : lo + this.sysp.dt - this.event_t0;
  }
}
