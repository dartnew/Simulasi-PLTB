import { DEFAULT_CONFIG, SimConfig } from './config';
import { getCalendarLookup, M1Result } from './m1WindEnergy';
import { fmt, MONTH_NAMES, START_UTC_MS, TOTAL_HOURS } from './theme';

export const LOAD_CASES = [
  'Beban rata-rata (konstan)',
  'Beban puncak (konstan)',
  'Profil beban per jam (sintetis)',
] as const;

export interface HybridSummary {
  jam_total: number;
  jam_terlayani_penuh_persen: number;
  jam_defisit_persen: number;
  jam_surplus_persen: number;
  energi_beban_MWh_per_tahun: number;
  energi_PLTB_MWh_per_tahun: number;
  energi_SMR_MWh_per_tahun: number;
  energi_defisit_MWh_per_tahun: number;
  energi_surplus_MWh_per_tahun: number;
  beban_terlayani_persen: number;
  smr_di_batas_bawah_persen: number;
  smr_di_batas_atas_persen: number;
  defisit_maks_kW: number;
  surplus_maks_kW: number;
  jam_beban_tinggi_terlayani_persen: number;
}

export interface OperatingPoint {
  skenario_utama: string;
  kasus_beban: string;
  beban_rata2_kW: number;
  beban_puncak_kW: number;
  pltb_rata2_kW: number;
  pltb_langsung_rata2_kW: number;
  pltb_langsung_pada_jam_beban_rata2: number;
  smr_titik_operasi_kW: number;
  persentil: number;
  pltb_ramp_naik_pXX_kW_per_jam: number;
  pltb_ramp_turun_pXX_kW_per_jam: number;
  beban_ramp_naik_pXX_kW_per_jam: number;
  beban_ramp_turun_pXX_kW_per_jam: number;
}

export interface M2Result {
  main: string;
  rated: number;
  pMain: Float32Array;
  profile: Float32Array;
  rampP: Float32Array;
  rampL: Float32Array;
  dfCases: Array<Record<string, string | number>>;
  dfRamp: Array<Record<string, string | number>>;
  dfEval: Array<Record<string, string | number>>;
  diurnal: Array<{ Jam_lokal_WITA: number; Beban_rata2_kW: number; Beban_P95_kW: number; PLTB_rata2_kW: number }>;
  monthlyClim: Array<{ Bulan: string; Energi_PLTB_MWh_per_bulan: number; Energi_beban_MWh_per_bulan: number; Energi_langsung_MWh_per_bulan: number; Surplus_MWh_per_bulan: number; Defisit_MWh_per_bulan: number }>;
  notes: Array<{ No: number; Topik: string; Catatan: string }>;
  op: OperatingPoint;
  hybSummary: HybridSummary;
  rampHist: { centers: number[]; density: number[] };
}

function mulberry32(seed: number) {
  let a = seed >>> 0;
  return function () {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function randn(rng: () => number): number {
  let u = 0;
  let v = 0;
  while (u === 0) u = rng();
  while (v === 0) v = rng();
  return Math.sqrt(-2.0 * Math.log(u)) * Math.cos(2.0 * Math.PI * v);
}

function circGauss(h: number, mu: number, sigma: number): number {
  let d = Math.abs(h - mu);
  d = Math.min(d, 24.0 - d);
  return Math.exp(-0.5 * (d / sigma) ** 2);
}

export function buildLoadProfile(cfg: SimConfig, defaultProfile: Float32Array): Float32Array {
  const L = cfg.load;
  const P = cfg.load.profile;
  const defL = DEFAULT_CONFIG.load;
  if (
    Math.abs(L.mean_kw - defL.mean_kw) < 1e-9 &&
    Math.abs(L.peak_kw - defL.peak_kw) < 1e-9 &&
    Math.abs(P.base_fraction - defL.profile.base_fraction) < 1e-9 &&
    P.seed === defL.profile.seed
  ) {
    return defaultProfile;
  }

  const offsetMs = cfg.data.utc_offset_hours * 3600_000;
  const rng = mulberry32(P.seed);
  const shape = new Float64Array(24);
  for (let h = 0; h < 24; h++) {
    shape[h] =
      P.morning_peak_weight * circGauss(h, P.morning_peak_hour, P.morning_peak_width_h) +
      P.evening_peak_weight * circGauss(h, P.evening_peak_hour, P.evening_peak_width_h) +
      P.midday_weight * circGauss(h, P.midday_hour, P.midday_width_h) +
      0.15;
  }

  const maxDays = 9140;
  const dayNoise = new Float64Array(maxDays);
  for (let d = 0; d < maxDays; d++) {
    dayNoise[d] = Math.exp(P.day_noise_sigma * randn(rng));
  }

  const raw = new Float64Array(TOTAL_HOURS);
  const startLocalDay = Math.floor((START_UTC_MS + offsetMs) / 86400_000);
  for (let i = 0; i < TOTAL_HOURS; i++) {
    const localMs = START_UTC_MS + i * 3600_000 + offsetMs;
    const dObj = new Date(localMs);
    const h = dObj.getUTCHours();
    const dayIdx = Math.floor(localMs / 86400_000) - startLocalDay;
    const dow = (dObj.getUTCDay() + 6) % 7; // Mon=0..Sun=6
    const weekend = dow >= 5 ? P.weekend_factor : 1.0;
    const startOfYear = Date.UTC(dObj.getUTCFullYear(), 0, 1);
    const doy = Math.floor((localMs - startOfYear) / 86400_000) + 1;
    const seasonal = 1.0 + P.seasonal_amplitude * Math.sin((2 * Math.PI * (doy - 80)) / 365.25);
    const hNoise = Math.exp(P.hour_noise_sigma * randn(rng));
    raw[i] = shape[h] * dayNoise[dayIdx] * weekend * seasonal * hNoise;
  }

  const f = P.base_fraction;
  const targetRatio = L.peak_kw / L.mean_kw;

  const evalMax = (gamma: number) => {
    let sum = 0;
    let mx = 0;
    const tmp = new Float64Array(TOTAL_HOURS);
    for (let i = 0; i < TOTAL_HOURS; i++) {
      const y = Math.pow(raw[i], gamma);
      tmp[i] = y;
      sum += y;
    }
    const invMean = TOTAL_HOURS / sum;
    for (let i = 0; i < TOTAL_HOURS; i++) {
      const val = f + (1 - f) * tmp[i] * invMean;
      if (val > mx) mx = val;
    }
    return mx;
  };

  let lo = 0.2;
  let hi = 12.0;
  for (let it = 0; it < 60; it++) {
    const mid = 0.5 * (lo + hi);
    if (evalMax(mid) < targetRatio) lo = mid;
    else hi = mid;
  }
  const gamma = 0.5 * (lo + hi);

  const prof = new Float64Array(TOTAL_HOURS);
  let sum = 0;
  for (let i = 0; i < TOTAL_HOURS; i++) {
    prof[i] = Math.pow(raw[i], gamma);
    sum += prof[i];
  }
  let mean = sum / TOTAL_HOURS;
  for (let i = 0; i < TOTAL_HOURS; i++) {
    prof[i] = (f + (1 - f) * (prof[i] / mean)) * L.mean_kw;
  }

  const floor = f * L.mean_kw;
  for (let iter = 0; iter < 30; iter++) {
    let mx = 0;
    for (let i = 0; i < TOTAL_HOURS; i++) if (prof[i] > mx) mx = prof[i];
    const scale = (L.peak_kw - floor) / (mx - floor);
    let s2 = 0;
    for (let i = 0; i < TOTAL_HOURS; i++) {
      prof[i] = floor + (prof[i] - floor) * scale;
      s2 += prof[i];
    }
    const m2 = s2 / TOTAL_HOURS;
    const mScale = L.mean_kw / m2;
    for (let i = 0; i < TOTAL_HOURS; i++) prof[i] *= mScale;
    if (Math.abs(mx - L.peak_kw) < 1e-4) break;
  }

  const out = new Float32Array(TOTAL_HOURS);
  for (let i = 0; i < TOTAL_HOURS; i++) out[i] = prof[i];
  return out;
}

function percentile(arr: Float64Array | number[], p: number): number {
  if (arr.length === 0) return 0;
  const s = Array.from(arr).sort((a, b) => a - b);
  const idx = (p / 100) * (s.length - 1);
  const lo = Math.floor(idx);
  const hi = Math.ceil(idx);
  if (lo === hi) return s[lo];
  return s[lo] + (s[hi] - s[lo]) * (idx - lo);
}

function episodes(mask: Uint8Array): { count: number; meanDur: number; maxDur: number } {
  let count = 0;
  let sumDur = 0;
  let maxDur = 0;
  let cur = 0;
  for (let i = 0; i < mask.length; i++) {
    if (mask[i]) {
      cur++;
    } else if (cur > 0) {
      count++;
      sumDur += cur;
      if (cur > maxDur) maxDur = cur;
      cur = 0;
    }
  }
  if (cur > 0) {
    count++;
    sumDur += cur;
    if (cur > maxDur) maxDur = cur;
  }
  return { count, meanDur: count > 0 ? sumDur / count : 0, maxDur };
}

export function hybridSummary(pPltb: Float32Array, load: Float32Array, smrMin: number, smrMax: number): HybridSummary {
  const n = load.length;
  const yrs = n / 8766.0;
  let eLoad = 0;
  let ePltb = 0;
  let eSmr = 0;
  let eSur = 0;
  let eDef = 0;
  let cntFull = 0;
  let cntDef = 0;
  let cntSur = 0;
  let cntSmrMin = 0;
  let cntSmrMax = 0;
  let maxDef = 0;
  let maxSur = 0;

  const loadSample: number[] = [];
  const step = Math.max(1, Math.floor(n / 20000));

  for (let i = 0; i < n; i++) {
    const p = pPltb[i];
    const L = load[i];
    const need = L - p;
    const smr = need < smrMin ? smrMin : need > smrMax ? smrMax : need;
    const dP = p + smr - L;
    const sur = dP > 0 ? dP : 0;
    const def = dP < 0 ? -dP : 0;

    eLoad += L;
    ePltb += p;
    eSmr += smr;
    eSur += sur;
    eDef += def;

    if (def <= 1e-6) cntFull++;
    if (def > 1e-6) cntDef++;
    if (sur > 1e-6) cntSur++;
    if (Math.abs(smr - smrMin) < 1e-4) cntSmrMin++;
    if (Math.abs(smr - smrMax) < 1e-4) cntSmrMax++;
    if (def > maxDef) maxDef = def;
    if (sur > maxSur) maxSur = sur;
    if (i % step === 0) loadSample.push(L);
  }

  const thr = percentile(loadSample, 95);
  let hiCnt = 0;
  let hiFull = 0;
  for (let i = 0; i < n; i++) {
    if (load[i] >= thr) {
      hiCnt++;
      const need = load[i] - pPltb[i];
      const smr = need < smrMin ? smrMin : need > smrMax ? smrMax : need;
      if (load[i] - (pPltb[i] + smr) <= 1e-6) hiFull++;
    }
  }

  return {
    jam_total: n,
    jam_terlayani_penuh_persen: (100 * cntFull) / n,
    jam_defisit_persen: (100 * cntDef) / n,
    jam_surplus_persen: (100 * cntSur) / n,
    energi_beban_MWh_per_tahun: eLoad / 1000 / yrs,
    energi_PLTB_MWh_per_tahun: ePltb / 1000 / yrs,
    energi_SMR_MWh_per_tahun: eSmr / 1000 / yrs,
    energi_defisit_MWh_per_tahun: eDef / 1000 / yrs,
    energi_surplus_MWh_per_tahun: eSur / 1000 / yrs,
    beban_terlayani_persen: 100 * (1 - eDef / eLoad),
    smr_di_batas_bawah_persen: (100 * cntSmrMin) / n,
    smr_di_batas_atas_persen: (100 * cntSmrMax) / n,
    defisit_maks_kW: maxDef,
    surplus_maks_kW: maxSur,
    jam_beban_tinggi_terlayani_persen: hiCnt > 0 ? (100 * hiFull) / hiCnt : 100,
  };
}

export function runM2(
  cfg: SimConfig,
  m1: M1Result,
  defaultProfile: Float32Array,
  onLog?: (msg: string) => void
): M2Result {
  onLog?.('=== MODUL 2: OPERASI PLTB TERHADAP BEBAN ===');
  const main = cfg.main_scenario;
  const pMain = m1.scen[main].p;
  const rated = m1.ratedKw;
  const L = cfg.load;
  const profile = buildLoadProfile(cfg, defaultProfile);
  const yrs = TOTAL_HOURS / 8766.0;

  let sumProf = 0;
  let maxProf = 0;
  let minProf = Infinity;
  for (let i = 0; i < TOTAL_HOURS; i++) {
    const v = profile[i];
    sumProf += v;
    if (v > maxProf) maxProf = v;
    if (v < minProf) minProf = v;
  }
  const meanProf = sumProf / TOTAL_HOURS;
  onLog?.(
    `   Profil beban SINTETIS: rata2=${meanProf.toFixed(3)} kW, maks=${maxProf.toFixed(2)} kW, min=${minProf.toFixed(
      1
    )} kW, energi harian=${(meanProf * 24).toFixed(1)} kWh/hari`
  );

  // 3 load cases
  const dfCases: Array<Record<string, string | number>> = [];
  const maskSur = new Uint8Array(TOTAL_HOURS);
  const maskDef = new Uint8Array(TOTAL_HOURS);

  for (const caseName of LOAD_CASES) {
    let sumP = 0;
    let sumL = 0;
    let sumUsed = 0;
    let sumSur = 0;
    let sumDef = 0;
    let maxSur = 0;
    let maxDef = 0;
    let cntSur = 0;
    let cntDef = 0;
    for (let i = 0; i < TOTAL_HOURS; i++) {
      const pi = pMain[i];
      const li = caseName === LOAD_CASES[0] ? L.mean_kw : caseName === LOAD_CASES[1] ? L.peak_kw : profile[i];
      const dP = pi - li;
      const sur = dP > 0 ? dP : 0;
      const def = dP < 0 ? -dP : 0;
      sumP += pi;
      sumL += li;
      sumUsed += pi < li ? pi : li;
      sumSur += sur;
      sumDef += def;
      if (sur > maxSur) maxSur = sur;
      if (def > maxDef) maxDef = def;
      maskSur[i] = dP > 0 ? 1 : 0;
      maskDef[i] = dP < 0 ? 1 : 0;
      if (dP > 0) cntSur++;
      if (dP < 0) cntDef++;
    }
    const es = episodes(maskSur);
    const ed = episodes(maskDef);
    dfCases.push({
      Skenario: main,
      Kasus_beban: caseName,
      Energi_PLTB_MWh_per_tahun: sumP / 1000 / yrs,
      Energi_beban_MWh_per_tahun: sumL / 1000 / yrs,
      Rasio_energi_PLTB_terhadap_beban_persen: (100 * sumP) / sumL,
      Kontribusi_langsung_PLTB_persen: (100 * sumUsed) / sumL,
      Energi_surplus_MWh_per_tahun: sumSur / 1000 / yrs,
      Energi_defisit_MWh_per_tahun: sumDef / 1000 / yrs,
      Jam_surplus_persen: (100 * cntSur) / TOTAL_HOURS,
      Jam_defisit_persen: (100 * cntDef) / TOTAL_HOURS,
      Episode_surplus_per_tahun: es.count / yrs,
      Durasi_rata2_surplus_jam: es.meanDur,
      Durasi_maks_surplus_jam: es.maxDur,
      Episode_defisit_per_tahun: ed.count / yrs,
      Durasi_rata2_defisit_jam: ed.meanDur,
      Durasi_maks_defisit_jam: ed.maxDur,
      Surplus_maks_kW: maxSur,
      Defisit_maks_kW: maxDef,
    });
  }

  // Ramp rates
  const rampP = new Float32Array(TOTAL_HOURS);
  const rampL = new Float32Array(TOTAL_HOURS);
  rampP[0] = 0;
  rampL[0] = 0;
  for (let i = 1; i < TOTAL_HOURS; i++) {
    rampP[i] = pMain[i] - pMain[i - 1];
    rampL[i] = profile[i] - profile[i - 1];
  }

  const thr = cfg.operation.ramp_threshold_fraction_rated_per_h * rated;
  const rampStats = (obj: string, arr: Float32Array) => {
    let mx = -Infinity;
    let mn = Infinity;
    let sumAbs = 0;
    let sumR = 0;
    let sumR2 = 0;
    let cntThr = 0;
    const absSample: number[] = [];
    const n = TOTAL_HOURS - 1;
    const step = Math.max(1, Math.floor(n / 30000));
    for (let i = 1; i < TOTAL_HOURS; i++) {
      const r = arr[i];
      const a = Math.abs(r);
      if (r > mx) mx = r;
      if (r < mn) mn = r;
      sumAbs += a;
      sumR += r;
      sumR2 += r * r;
      if (a > thr) cntThr++;
      if (i % step === 0) absSample.push(a);
    }
    const meanR = sumR / n;
    const std = Math.sqrt(Math.max(0, sumR2 / n - meanR * meanR));
    const maxAbs = Math.max(Math.abs(mx), Math.abs(mn));
    return {
      Objek: obj,
      Ramp_naik_maks_kW_per_jam: mx,
      Ramp_turun_maks_kW_per_jam: mn,
      Rata2_abs_kW_per_jam: sumAbs / n,
      P95_abs_kW_per_jam: percentile(absSample, 95),
      Std_kW_per_jam: std,
      Maks_abs_persen_nominal_per_jam: (100 * maxAbs) / rated,
      [`Jam_ramp_abs_lebih_dari_${Math.round(cfg.operation.ramp_threshold_fraction_rated_per_h * 100)}persen`]: (100 * cntThr) / n,
    };
  };

  const dfRamp = [rampStats(`PLTB ${main}`, rampP), rampStats('Beban sintetis', rampL)];

  // Ramp histogram (80 bins in [-rated, rated])
  const nBins = 80;
  const binCounts = new Int32Array(nBins);
  const bw = (2 * rated) / nBins;
  for (let i = 1; i < TOTAL_HOURS; i++) {
    const b = Math.floor((rampP[i] + rated) / bw);
    if (b >= 0 && b < nBins) binCounts[b]++;
  }
  const centers: number[] = [];
  const density: number[] = [];
  for (let b = 0; b < nBins; b++) {
    centers.push(-rated + (b + 0.5) * bw);
    density.push(binCounts[b] / ((TOTAL_HOURS - 1) * bw));
  }

  // Evaluate 1 turbine
  let cntMean = 0;
  let cntPeak = 0;
  let sumP = 0;
  const pSample: number[] = [];
  const pStep = Math.max(1, Math.floor(TOTAL_HOURS / 30000));
  for (let i = 0; i < TOTAL_HOURS; i++) {
    const pi = pMain[i];
    sumP += pi;
    if (pi >= L.mean_kw) cntMean++;
    if (pi >= L.peak_kw) cntPeak++;
    if (i % pStep === 0) pSample.push(pi);
  }
  const dfEval = [
    {
      Skenario: main,
      Daya_nominal_kW: rated,
      'Nominal/Beban_rata2': rated / L.mean_kw,
      'Nominal/Beban_puncak': rated / L.peak_kw,
      Kekurangan_pada_nominal_vs_puncak_kW: Math.max(0, L.peak_kw - rated),
      'Jam_P>=beban_rata2_persen': (100 * cntMean) / TOTAL_HOURS,
      'Jam_P>=beban_puncak_persen': (100 * cntPeak) / TOTAL_HOURS,
      Daya_rata2_PLTB_kW: sumP / TOTAL_HOURS,
      'Daya_rata2_PLTB/Beban_rata2_persen': (100 * (sumP / TOTAL_HOURS)) / L.mean_kw,
      Kapasitas_efektif_P95_kW: percentile(pSample, 95),
    },
  ];

  // Monthly climatology
  const cal = getCalendarLookup();
  const mP = new Float64Array(12);
  const mL = new Float64Array(12);
  const mDirect = new Float64Array(12);
  const mSur = new Float64Array(12);
  const mDef = new Float64Array(12);

  // Diurnal 24h WITA
  const dLoadSum = new Float64Array(24);
  const dPltbSum = new Float64Array(24);
  const dCnt = new Int32Array(24);
  const dLoadSamples: number[][] = Array.from({ length: 24 }, () => []);

  const offsetH = cfg.data.utc_offset_hours;
  for (let i = 0; i < TOTAL_HOURS; i++) {
    const m = cal.monthIdx[i];
    const pi = pMain[i];
    const li = profile[i];
    const direct = pi < li ? pi : li;
    mP[m] += pi;
    mL[m] += li;
    mDirect[m] += direct;
    if (pi > li) mSur[m] += pi - li;
    else mDef[m] += li - pi;

    const localH = (i + offsetH) % 24;
    dLoadSum[localH] += li;
    dPltbSum[localH] += pi;
    dCnt[localH]++;
    if (i % 12 === 0) dLoadSamples[localH].push(li);
  }

  const monthlyClim = MONTH_NAMES.map((name, m) => ({
    Bulan: name,
    Energi_PLTB_MWh_per_bulan: mP[m] / 25 / 1000,
    Energi_beban_MWh_per_bulan: mL[m] / 25 / 1000,
    Energi_langsung_MWh_per_bulan: mDirect[m] / 25 / 1000,
    Surplus_MWh_per_bulan: mSur[m] / 25 / 1000,
    Defisit_MWh_per_bulan: mDef[m] / 25 / 1000,
  }));

  const diurnal = Array.from({ length: 24 }, (_, h) => ({
    Jam_lokal_WITA: h,
    Beban_rata2_kW: dLoadSum[h] / dCnt[h],
    Beban_P95_kW: percentile(dLoadSamples[h], 95),
    PLTB_rata2_kW: dPltbSum[h] / dCnt[h],
  }));

  // Operating point for M3
  const pct = cfg.frequency.disturbance_percentile;
  const rpUp: number[] = [];
  const rpDn: number[] = [];
  const rlUp: number[] = [];
  const rlDn: number[] = [];
  let sumDirectAll = 0;
  let sumDirectNearMean = 0;
  let cntNearMean = 0;

  for (let i = 0; i < TOTAL_HOURS; i++) {
    const pi = pMain[i];
    const li = profile[i];
    const d = pi < li ? pi : li;
    sumDirectAll += d;
    if (li > 0.8 * meanProf && li < 1.2 * meanProf) {
      sumDirectNearMean += d;
      cntNearMean++;
    }
    if (i > 0) {
      const rp = rampP[i];
      if (rp > 0) rpUp.push(rp);
      else if (rp < 0) rpDn.push(-rp);
      const rl = rampL[i];
      if (rl > 0) rlUp.push(rl);
      else if (rl < 0) rlDn.push(-rl);
    }
  }

  const op: OperatingPoint = {
    skenario_utama: main,
    kasus_beban: LOAD_CASES[2],
    beban_rata2_kW: meanProf,
    beban_puncak_kW: maxProf,
    pltb_rata2_kW: sumP / TOTAL_HOURS,
    pltb_langsung_rata2_kW: sumDirectAll / TOTAL_HOURS,
    pltb_langsung_pada_jam_beban_rata2: cntNearMean > 0 ? sumDirectNearMean / cntNearMean : sumDirectAll / TOTAL_HOURS,
    smr_titik_operasi_kW: meanProf - sumDirectAll / TOTAL_HOURS,
    persentil: pct,
    pltb_ramp_naik_pXX_kW_per_jam: percentile(rpUp, pct),
    pltb_ramp_turun_pXX_kW_per_jam: percentile(rpDn, pct),
    beban_ramp_naik_pXX_kW_per_jam: percentile(rlUp, pct),
    beban_ramp_turun_pXX_kW_per_jam: percentile(rlDn, pct),
  };

  onLog?.(
    `   Titik operasi untuk Modul 3: beban=${op.beban_rata2_kW.toFixed(1)} kW, PLTB langsung=${op.pltb_langsung_rata2_kW.toFixed(
      1
    )} kW, SMR=${op.smr_titik_operasi_kW.toFixed(1)} kW; ramp P${pct} PLTB naik/turun = ${op.pltb_ramp_naik_pXX_kW_per_jam.toFixed(
      0
    )}/${op.pltb_ramp_turun_pXX_kW_per_jam.toFixed(0)} kW/jam`
  );

  const e365 = (L.energy_daily_kwh * 365) / 1000;
  const notes = [
    {
      No: 1,
      Topik: 'Energi tahunan vs harian',
      Catatan: `5.415 kWh/hari x 365 = ${fmt(e365, 3)} MWh/tahun; nilai jurnal ${fmt(L.energy_annual_mwh, 0)} MWh/tahun (selisih ${fmt(
        Math.abs(e365 - L.energy_annual_mwh),
        3
      )} MWh = ${fmt((100 * Math.abs(e365 - L.energy_annual_mwh)) / L.energy_annual_mwh, 3)}%). Konsisten (pembulatan). Nilai jurnal tidak diubah.`,
    },
    {
      No: 2,
      Topik: 'Beban rata-rata',
      Catatan: `5.415 kWh/hari / 24 jam = ${fmt(L.energy_daily_kwh / 24, 3)} kW, sama dengan beban rata-rata jurnal ${fmt(
        L.mean_kw,
        3
      )} kW.`,
    },
    {
      No: 3,
      Topik: 'Faktor beban',
      Catatan: `Beban rata-rata/puncak = ${fmt((L.mean_kw / L.peak_kw) * 100, 2)}% (puncak ${fmt(
        L.peak_kw / L.mean_kw,
        2
      )}x rata-rata). Rasio ini sangat 'runcing'; profil sintetis dipaksa mengikutinya sehingga puncak harian tertinggi jarang terjadi.`,
    },
    {
      No: 4,
      Topik: 'Kapasitas turbin vs beban puncak',
      Catatan: `Satu turbin ${fmt(rated, 0)} kW tidak dapat memenuhi beban puncak ${fmt(
        L.peak_kw,
        2
      )} kW sendirian; kekurangan pada daya nominal penuh = ${fmt(L.peak_kw - rated, 2)} kW.`,
    },
    {
      No: 5,
      Topik: 'Tahun kabisat',
      Catatan: `Rata-rata beban pada profil sintetis menghasilkan ${fmt((meanProf * 8766) / 1000, 1)} MWh/tahun (8.766 jam/tahun rata-rata); tahun kabisat (8.784 jam) sedikit lebih besar daripada 1.976 MWh. Ini efek kalender, bukan koreksi.`,
    },
    {
      No: 6,
      Topik: 'Populasi',
      Catatan: `Populasi ${L.population_min.toLocaleString('id-ID')}-${L.population_max.toLocaleString('id-ID')} jiwa -> ${fmt(
        L.energy_daily_kwh / L.population_max,
        2
      )}-${fmt(L.energy_daily_kwh / L.population_min, 2)} kWh/orang/hari. Dicantumkan apa adanya; tidak dipakai dalam perhitungan.`,
    },
    {
      No: 7,
      Topik: 'Profil beban SINTETIS',
      Catatan:
        'Data beban per jam aktual belum tersedia. Profil per jam dibangun (parameter di config.json) agar rata-rata dan maksimum persis sama dengan jurnal. BUKAN data pengukuran.',
    },
    {
      No: 8,
      Topik: 'Basis energi',
      Catatan: 'Energi PLTB adalah energi BRUTO (rugi-rugi belum dimodelkan). BESS tidak dihitung pada program ini.',
    },
  ];

  const smr = cfg.frequency.smr;
  const hybSummary = hybridSummary(pMain, profile, smr.min_kw, smr.max_kw);
  onLog?.('   Modul 2 selesai.');

  return {
    main,
    rated,
    pMain,
    profile,
    rampP,
    rampL,
    dfCases,
    dfRamp,
    dfEval,
    diurnal,
    monthlyClim,
    notes,
    op,
    hybSummary,
    rampHist: { centers, density },
  };
}
