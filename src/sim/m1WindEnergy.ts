import { SimConfig } from './config';
import { getWindSeries, WindCheck } from './dataLoader';
import { HEIGHTS, MONTH_NAMES, START_UTC_MS, SURFACES, TOTAL_HOURS } from './theme';

export interface ScenarioData {
  name: string;
  hubHeightM: number;
  surface: string;
  v: Float32Array;
  p: Float32Array;
}

export interface ScenarioRow {
  Skenario: string;
  Tinggi_hub_m: number;
  Permukaan: string;
  Kecepatan_angin_rata2_m_s: number;
  Daya_rata2_kW: number;
  Daya_maks_kW: number;
  Energi_total_25th_MWh: number;
  Energi_tahunan_rata2_MWh: number;
  Capacity_factor_persen: number;
  Jam_di_bawah_cut_in_persen: number;
  Jam_daya_nominal_persen: number;
  Jam_cut_out_persen: number;
  Jam_total: number;
  Tahun_ekuivalen: number;
}

export interface Combo28Row {
  Permukaan: string;
  Tinggi_hub_m: number;
  Kecepatan_angin_rata2_m_s: number;
  Daya_rata2_kW: number;
  Energi_tahunan_rata2_MWh: number;
  Capacity_factor_persen: number;
  Jam_di_bawah_cut_in_persen: number;
  Jam_daya_nominal_persen: number;
}

export interface YearlyRow {
  Tahun_UTC: number;
  MWh: number;
  CF_persen: number;
}

export interface ClimMonthlyRow {
  Bulan: string;
  kWh_per_bulan: number;
  MWh_per_bulan: number;
  CF_persen: number;
}

export interface DistRow {
  label: string;
  percent: number;
}

export interface MonthlyPoint {
  year: number;
  month: number; // 0..11
  label: string;
  mwh: number;
}

export interface M1Result {
  scen: Record<string, ScenarioData>;
  ratedKw: number;
  dfScen: ScenarioRow[];
  df28: Combo28Row[];
  dfYearly: YearlyRow[];
  clim: ClimMonthlyRow[];
  monthlySeries: MonthlyPoint[];
  durationCurve: { pct: number[]; kw: number[] };
  dfDist: DistRow[];
  checks: WindCheck[];
}

export function powerCurvePoint(v: number, ratedKw: number, cutIn: number, ratedV: number, cutOut: number): number {
  if (v < cutIn || v >= cutOut) return 0;
  if (v >= ratedV) return ratedKw;
  const ci3 = cutIn * cutIn * cutIn;
  const rv3 = ratedV * ratedV * ratedV;
  const p = (ratedKw * (v * v * v - ci3)) / (rv3 - ci3);
  return Math.max(0, Math.min(ratedKw, p));
}

export function powerCurveArray(v: Float32Array, ratedKw: number, cutIn: number, ratedV: number, cutOut: number): Float32Array {
  if (!(0 < cutIn && cutIn < ratedV && ratedV < cutOut)) {
    throw new Error('Parameter turbin harus memenuhi 0 < cut_in < rated < cut_out.');
  }
  const n = v.length;
  const out = new Float32Array(n);
  const ci3 = cutIn * cutIn * cutIn;
  const rv3 = ratedV * ratedV * ratedV;
  const denom = rv3 - ci3;
  for (let i = 0; i < n; i++) {
    const vi = v[i];
    if (vi < cutIn || vi >= cutOut) {
      out[i] = 0;
    } else if (vi >= ratedV) {
      out[i] = ratedKw;
    } else {
      const p = (ratedKw * (vi * vi * vi - ci3)) / denom;
      out[i] = p < 0 ? 0 : p > ratedKw ? ratedKw : p;
    }
  }
  return out;
}

// Precompute UTC calendar lookup for all 219,144 hours once
interface CalendarLookup {
  yearIdx: Uint8Array; // 0..24 -> 2001..2025
  monthIdx: Uint8Array; // 0..11
  ymIdx: Uint16Array; // 0..299
  hoursPerYear: Float64Array;
  hoursPerMonth: Float64Array;
}

let cachedCal: CalendarLookup | null = null;
export function getCalendarLookup(): CalendarLookup {
  if (cachedCal) return cachedCal;
  const yearIdx = new Uint8Array(TOTAL_HOURS);
  const monthIdx = new Uint8Array(TOTAL_HOURS);
  const ymIdx = new Uint16Array(TOTAL_HOURS);
  const hoursPerYear = new Float64Array(25);
  const hoursPerMonth = new Float64Array(300);

  for (let i = 0; i < TOTAL_HOURS; i++) {
    const d = new Date(START_UTC_MS + i * 3600_000);
    const y = d.getUTCFullYear() - 2001;
    const m = d.getUTCMonth();
    const ym = y * 12 + m;
    yearIdx[i] = y;
    monthIdx[i] = m;
    ymIdx[i] = ym;
    hoursPerYear[y] += 1;
    hoursPerMonth[ym] += 1;
  }
  cachedCal = { yearIdx, monthIdx, ymIdx, hoursPerYear, hoursPerMonth };
  return cachedCal;
}

const DIST_LABELS = [
  '0 (mati)',
  '0-10%',
  '10-20%',
  '20-30%',
  '30-40%',
  '40-50%',
  '50-60%',
  '60-70%',
  '70-80%',
  '80-90%',
  '90-<100%',
  '100% (nominal)',
];

export function runM1(
  cfg: SimConfig,
  wscU16: Uint16Array,
  checks: WindCheck[],
  onLog?: (msg: string) => void
): M1Result {
  onLog?.('=== MODUL 1: PRODUKSI DAYA DAN ENERGI PLTB ===');
  const t = cfg.turbine;
  const rated = t.rated_kw * (t.units ?? 1);
  const cal = getCalendarLookup();

  const scen: Record<string, ScenarioData> = {};
  const dfScen: ScenarioRow[] = [];

  for (const [name, sc] of Object.entries(cfg.scenarios)) {
    const v = getWindSeries(wscU16, sc.surface, sc.hub_height_m);
    const p = powerCurveArray(v, rated, t.cut_in_ms, t.rated_speed_ms, t.cut_out_ms);
    scen[name] = { name, hubHeightM: sc.hub_height_m, surface: sc.surface, v, p };

    let sumV = 0;
    let sumP = 0;
    let maxP = 0;
    let cntBelowCutIn = 0;
    let cntRated = 0;
    let cntCutOut = 0;
    for (let i = 0; i < TOTAL_HOURS; i++) {
      const vi = v[i];
      const pi = p[i];
      sumV += vi;
      sumP += pi;
      if (pi > maxP) maxP = pi;
      if (vi < t.cut_in_ms) cntBelowCutIn++;
      if (pi >= rated - 1e-6) cntRated++;
      if (vi >= t.cut_out_ms) cntCutOut++;
    }
    const nYears = TOTAL_HOURS / 8766.0;
    const cf = (100.0 * sumP) / (rated * TOTAL_HOURS);
    onLog?.(
      `   ${name}: ${sc.hub_height_m} m / ${sc.surface}  v_rata2=${(sumV / TOTAL_HOURS).toFixed(4)} m/s  P_rata2=${(
        sumP / TOTAL_HOURS
      ).toFixed(1)} kW  CF=${cf.toFixed(2)}%`
    );
    dfScen.push({
      Skenario: name,
      Tinggi_hub_m: sc.hub_height_m,
      Permukaan: sc.surface,
      Kecepatan_angin_rata2_m_s: sumV / TOTAL_HOURS,
      Daya_rata2_kW: sumP / TOTAL_HOURS,
      Daya_maks_kW: maxP,
      Energi_total_25th_MWh: sumP / 1000.0,
      Energi_tahunan_rata2_MWh: sumP / 1000.0 / nYears,
      Capacity_factor_persen: cf,
      Jam_di_bawah_cut_in_persen: (100.0 * cntBelowCutIn) / TOTAL_HOURS,
      Jam_daya_nominal_persen: (100.0 * cntRated) / TOTAL_HOURS,
      Jam_cut_out_persen: (100.0 * cntCutOut) / TOTAL_HOURS,
      Jam_total: TOTAL_HOURS,
      Tahun_ekuivalen: nYears,
    });
  }

  const mainName = cfg.main_scenario;
  const mainP = scen[mainName].p;

  // Yearly & monthly aggregation for main scenario
  const yearlyKwh = new Float64Array(25);
  const monthlyKwh = new Float64Array(300);
  const binCounts = new Int32Array(12);

  for (let i = 0; i < TOTAL_HOURS; i++) {
    const pi = mainP[i];
    yearlyKwh[cal.yearIdx[i]] += pi;
    monthlyKwh[cal.ymIdx[i]] += pi;

    const frac = pi / rated;
    if (frac <= 1e-9) binCounts[0]++;
    else if (frac < 0.1) binCounts[1]++;
    else if (frac < 0.2) binCounts[2]++;
    else if (frac < 0.3) binCounts[3]++;
    else if (frac < 0.4) binCounts[4]++;
    else if (frac < 0.5) binCounts[5]++;
    else if (frac < 0.6) binCounts[6]++;
    else if (frac < 0.7) binCounts[7]++;
    else if (frac < 0.8) binCounts[8]++;
    else if (frac < 0.9) binCounts[9]++;
    else if (frac < 1.0 - 1e-9) binCounts[10]++;
    else binCounts[11]++;
  }

  const dfYearly: YearlyRow[] = [];
  for (let y = 0; y < 25; y++) {
    dfYearly.push({
      Tahun_UTC: 2001 + y,
      MWh: yearlyKwh[y] / 1000.0,
      CF_persen: (100.0 * yearlyKwh[y]) / (rated * cal.hoursPerYear[y]),
    });
  }

  const monthlySeries: MonthlyPoint[] = [];
  const climSumKwh = new Float64Array(12);
  const climSumCf = new Float64Array(12);
  for (let ym = 0; ym < 300; ym++) {
    const y = Math.floor(ym / 12);
    const m = ym % 12;
    const kwh = monthlyKwh[ym];
    monthlySeries.push({
      year: 2001 + y,
      month: m,
      label: `${2001 + y}-${String(m + 1).padStart(2, '0')}`,
      mwh: kwh / 1000.0,
    });
    climSumKwh[m] += kwh;
    climSumCf[m] += (100.0 * kwh) / (rated * cal.hoursPerMonth[ym]);
  }

  const clim: ClimMonthlyRow[] = MONTH_NAMES.map((name, m) => ({
    Bulan: name,
    kWh_per_bulan: climSumKwh[m] / 25.0,
    MWh_per_bulan: climSumKwh[m] / 25.0 / 1000.0,
    CF_persen: climSumCf[m] / 25.0,
  }));

  const dfDist: DistRow[] = DIST_LABELS.map((label, i) => ({
    label,
    percent: (100.0 * binCounts[i]) / TOTAL_HOURS,
  }));

  // Duration curve sampled at ~300 points for crisp rendering
  const sorted = Float32Array.from(mainP).sort((a, b) => b - a);
  const nCurve = 300;
  const pct: number[] = [];
  const kw: number[] = [];
  for (let k = 0; k < nCurve; k++) {
    const idx = Math.min(TOTAL_HOURS - 1, Math.round((k / (nCurve - 1)) * (TOTAL_HOURS - 1)));
    pct.push((100.0 * idx) / TOTAL_HOURS);
    kw.push(sorted[idx]);
  }

  // 28 combinations
  const df28: Combo28Row[] = [];
  if (cfg.run_all_28_combinations) {
    const ci3 = t.cut_in_ms ** 3;
    const denom = t.rated_speed_ms ** 3 - ci3;
    const nYears = TOTAL_HOURS / 8766.0;
    for (let sIdx = 0; sIdx < SURFACES.length; sIdx++) {
      for (let hIdx = 0; hIdx < HEIGHTS.length; hIdx++) {
        const col = sIdx * HEIGHTS.length + hIdx;
        let sumV = 0;
        let sumP = 0;
        let cntCutIn = 0;
        let cntRated = 0;
        for (let i = 0; i < TOTAL_HOURS; i++) {
          const vi = wscU16[i * 28 + col] * 0.01;
          sumV += vi;
          if (vi < t.cut_in_ms) {
            cntCutIn++;
          } else if (vi >= t.cut_out_ms) {
            // 0
          } else if (vi >= t.rated_speed_ms) {
            sumP += rated;
            cntRated++;
          } else {
            const p = (rated * (vi * vi * vi - ci3)) / denom;
            sumP += p;
          }
        }
        df28.push({
          Permukaan: SURFACES[sIdx],
          Tinggi_hub_m: HEIGHTS[hIdx],
          Kecepatan_angin_rata2_m_s: sumV / TOTAL_HOURS,
          Daya_rata2_kW: sumP / TOTAL_HOURS,
          Energi_tahunan_rata2_MWh: sumP / 1000.0 / nYears,
          Capacity_factor_persen: (100.0 * sumP) / (rated * TOTAL_HOURS),
          Jam_di_bawah_cut_in_persen: (100.0 * cntCutIn) / TOTAL_HOURS,
          Jam_daya_nominal_persen: (100.0 * cntRated) / TOTAL_HOURS,
        });
      }
    }
    const cfs = df28.map((r) => r.Capacity_factor_persen);
    onLog?.(`   Analisis sensitivitas 28 kombinasi selesai (CF ${Math.min(...cfs).toFixed(2)}-${Math.max(...cfs).toFixed(2)}%).`);
  }

  onLog?.('   Modul 1 selesai. Energi yang dilaporkan: BRUTO (tanpa rugi-rugi).');

  return {
    scen,
    ratedKw: rated,
    dfScen,
    df28,
    dfYearly,
    clim,
    monthlySeries,
    durationCurve: { pct, kw },
    dfDist,
    checks,
  };
}
