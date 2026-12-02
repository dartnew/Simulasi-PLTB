import { FopidMethod } from './fopid';

export interface SimConfig {
  data: {
    utc_offset_hours: number;
  };
  turbine: {
    name: string;
    units: number;
    rated_kw: number;
    rotor_diameter_m: number;
    cut_in_ms: number;
    rated_speed_ms: number;
    cut_out_ms: number;
    power_curve_label: string;
  };
  scenarios: Record<string, { hub_height_m: number; surface: string }>;
  main_scenario: string;
  run_all_28_combinations: boolean;
  load: {
    energy_daily_kwh: number;
    energy_annual_mwh: number;
    mean_kw: number;
    peak_kw: number;
    population_min: number;
    population_max: number;
    profile: {
      seed: number;
      base_fraction: number;
      morning_peak_hour: number;
      morning_peak_width_h: number;
      morning_peak_weight: number;
      evening_peak_hour: number;
      evening_peak_width_h: number;
      evening_peak_weight: number;
      midday_hour: number;
      midday_width_h: number;
      midday_weight: number;
      weekend_factor: number;
      day_noise_sigma: number;
      hour_noise_sigma: number;
      seasonal_amplitude: number;
    };
  };
  operation: {
    ramp_threshold_fraction_rated_per_h: number;
  };
  frequency: {
    f0_hz: number;
    s_base_kw: number;
    H_s: number;
    D_pu: number;
    smr: {
      K: number;
      T_s: number;
      min_kw: number;
      max_kw: number;
      op_kw: number;
      rated_kw: number;
      min_output_fraction: number;
      ramp_limit_pu_per_s: number;
    };
    droop_R_pu: number;
    dt_s: number;
    t_end_s: number;
    t_disturbance_s: number;
    disturbance_scale: number;
    disturbance_percentile: number;
    pid_limits: {
      u_max_pu: number;
      u_min_pu: number;
      deriv_filter_tau_s: number;
    };
    pid_conventional: {
      Kp: number;
      Ki: number;
      Kd: number;
    };
    fopid: {
      Kp: number;
      Ki: number;
      Kd: number;
      lambda: number;
      mu: number;
      method: FopidMethod;
      gl_memory: number;
      oustaloup_order: number;
      oustaloup_w_low: number;
      oustaloup_w_high: number;
    };
    settling_band_hz: number;
  };
  zoa: {
    population: number;
    iterations: number;
    seed: number;
    bounds: {
      Kp: [number, number];
      Ki: [number, number];
      Kd: [number, number];
    };
    n_independent_runs: number;
    stall_iterations: number;
    stall_tolerance: number;
  };
  plots: {
    zoom_start: string;
    zoom_days: number;
  };
}

export const MAIN_SCENARIO = 'S2';
export const START_DEFAULT = '2024-07-01';
export const DEFAULT_ZOA: [number, number, number] = [8.368815, 0.435484, 4.584569];

export const DEFAULT_CONFIG: SimConfig = {
  data: {
    utc_offset_hours: 8,
  },
  turbine: {
    name: 'EWT DW61',
    units: 1,
    rated_kw: 900.0,
    rotor_diameter_m: 60.9,
    cut_in_ms: 3.0,
    rated_speed_ms: 11.5,
    cut_out_ms: 25.0,
    power_curve_label: 'kurva daya pendekatan akademik (bukan kurva resmi EWT)',
  },
  scenarios: {
    S2: { hub_height_m: 69, surface: 'vegtype_7' },
  },
  main_scenario: 'S2',
  run_all_28_combinations: true,
  load: {
    energy_daily_kwh: 5415.0,
    energy_annual_mwh: 1976.0,
    mean_kw: 225.625,
    peak_kw: 1005.38,
    population_min: 8000,
    population_max: 10000,
    profile: {
      seed: 20260101,
      base_fraction: 0.3,
      morning_peak_hour: 6.5,
      morning_peak_width_h: 1.6,
      morning_peak_weight: 0.45,
      evening_peak_hour: 19.0,
      evening_peak_width_h: 1.8,
      evening_peak_weight: 1.0,
      midday_hour: 12.5,
      midday_width_h: 3.0,
      midday_weight: 0.25,
      weekend_factor: 1.03,
      day_noise_sigma: 0.06,
      hour_noise_sigma: 0.05,
      seasonal_amplitude: 0.03,
    },
  },
  operation: {
    ramp_threshold_fraction_rated_per_h: 0.5,
  },
  frequency: {
    f0_hz: 50.0,
    s_base_kw: 1005.38,
    H_s: 5.0,
    D_pu: 1.0,
    smr: {
      K: 1.0,
      T_s: 8.0,
      min_kw: 200.0,
      max_kw: 300.0,
      op_kw: 250.0,
      rated_kw: 1005.38,
      min_output_fraction: 0.05,
      ramp_limit_pu_per_s: 0.02,
    },
    droop_R_pu: 0.05,
    dt_s: 0.05,
    t_end_s: 120.0,
    t_disturbance_s: 5.0,
    disturbance_scale: 0.2,
    disturbance_percentile: 95,
    pid_limits: {
      u_max_pu: 0.5,
      u_min_pu: -0.5,
      deriv_filter_tau_s: 0.5,
    },
    pid_conventional: {
      Kp: 2.0,
      Ki: 0.5,
      Kd: 0.5,
    },
    fopid: {
      Kp: 8.5,
      Ki: 0.45,
      Kd: 4.6,
      lambda: 0.99,
      mu: 0.97,
      method: 'grunwald_letnikov',
      gl_memory: 2401,
      oustaloup_order: 5,
      oustaloup_w_low: 0.001,
      oustaloup_w_high: 100.0,
    },
    settling_band_hz: 0.05,
  },
  zoa: {
    population: 30,
    iterations: 80,
    seed: 7,
    bounds: {
      Kp: [0.0, 20.0],
      Ki: [0.0, 10.0],
      Kd: [0.0, 10.0],
    },
    n_independent_runs: 3,
    stall_iterations: 25,
    stall_tolerance: 1e-6,
  },
  plots: {
    zoom_start: START_DEFAULT,
    zoom_days: 7,
  },
};

export interface ParamSpec {
  section: string;
  label: string;
  path: string;
  unit: string;
  type: 'float' | 'int';
  range: [number, number];
  group: 'm12' | 'm3';
}

export const PARAMS: ParamSpec[] = [
  { section: 'Turbin (EWT DW61)', label: 'Daya nominal', path: 'turbine.rated_kw', unit: 'kW', type: 'float', range: [50, 20000], group: 'm12' },
  { section: 'Turbin (EWT DW61)', label: 'Cut-in', path: 'turbine.cut_in_ms', unit: 'm/s', type: 'float', range: [0.5, 10], group: 'm12' },
  { section: 'Turbin (EWT DW61)', label: 'Rated speed (asumsi)', path: 'turbine.rated_speed_ms', unit: 'm/s', type: 'float', range: [5, 30], group: 'm12' },
  { section: 'Turbin (EWT DW61)', label: 'Cut-out', path: 'turbine.cut_out_ms', unit: 'm/s', type: 'float', range: [10, 50], group: 'm12' },
  { section: 'Turbin (EWT DW61)', label: 'Diameter rotor', path: 'turbine.rotor_diameter_m', unit: 'm', type: 'float', range: [5, 200], group: 'm12' },
  { section: 'Beban (nilai jurnal)', label: 'Beban rata-rata', path: 'load.mean_kw', unit: 'kW', type: 'float', range: [1, 1e5], group: 'm12' },
  { section: 'Beban (nilai jurnal)', label: 'Beban puncak', path: 'load.peak_kw', unit: 'kW', type: 'float', range: [1, 1e5], group: 'm12' },
  { section: 'Beban (nilai jurnal)', label: 'Lantai profil (asumsi)', path: 'load.profile.base_fraction', unit: 'x rata2', type: 'float', range: [0.0, 0.9], group: 'm12' },
  { section: 'Beban (nilai jurnal)', label: 'Seed profil (asumsi)', path: 'load.profile.seed', unit: '', type: 'int', range: [0, 1e9], group: 'm12' },
  { section: 'SMR (asumsi akademik)', label: 'Daya minimum', path: 'frequency.smr.min_kw', unit: 'kW', type: 'float', range: [0, 5000], group: 'm3' },
  { section: 'SMR (asumsi akademik)', label: 'Daya maksimum', path: 'frequency.smr.max_kw', unit: 'kW', type: 'float', range: [1, 5000], group: 'm3' },
  { section: 'SMR (asumsi akademik)', label: 'Titik operasi standar', path: 'frequency.smr.op_kw', unit: 'kW', type: 'float', range: [0, 5000], group: 'm3' },
  { section: 'SMR (asumsi akademik)', label: 'Konstanta waktu T', path: 'frequency.smr.T_s', unit: 's', type: 'float', range: [0.5, 120], group: 'm3' },
  { section: 'SMR (asumsi akademik)', label: 'Batas ramp', path: 'frequency.smr.ramp_limit_pu_per_s', unit: 'pu/s', type: 'float', range: [0.001, 1], group: 'm3' },
  { section: 'Frekuensi (asumsi akademik)', label: 'Inersia H', path: 'frequency.H_s', unit: 's', type: 'float', range: [0.5, 30], group: 'm3' },
  { section: 'Frekuensi (asumsi akademik)', label: 'Redaman D', path: 'frequency.D_pu', unit: 'pu', type: 'float', range: [0.0, 10], group: 'm3' },
  { section: 'Frekuensi (asumsi akademik)', label: 'Droop R', path: 'frequency.droop_R_pu', unit: 'pu', type: 'float', range: [0.005, 1], group: 'm3' },
  { section: 'Frekuensi (asumsi akademik)', label: 'Skala gangguan', path: 'frequency.disturbance_scale', unit: 'x', type: 'float', range: [0.01, 3], group: 'm3' },
  { section: 'Frekuensi (asumsi akademik)', label: 'Pita settling', path: 'frequency.settling_band_hz', unit: 'Hz', type: 'float', range: [0.001, 1], group: 'm3' },
  { section: 'PID konvensional (awal)', label: 'Kp', path: 'frequency.pid_conventional.Kp', unit: 'pu/Hz', type: 'float', range: [0, 50], group: 'm3' },
  { section: 'PID konvensional (awal)', label: 'Ki', path: 'frequency.pid_conventional.Ki', unit: '', type: 'float', range: [0, 50], group: 'm3' },
  { section: 'PID konvensional (awal)', label: 'Kd', path: 'frequency.pid_conventional.Kd', unit: '', type: 'float', range: [0, 50], group: 'm3' },
  { section: 'Kontroler FOPID (PI^λ D^μ)', label: 'Kp (FOPID)', path: 'frequency.fopid.Kp', unit: 'pu/Hz', type: 'float', range: [0, 50], group: 'm3' },
  { section: 'Kontroler FOPID (PI^λ D^μ)', label: 'Ki (FOPID)', path: 'frequency.fopid.Ki', unit: '', type: 'float', range: [0, 50], group: 'm3' },
  { section: 'Kontroler FOPID (PI^λ D^μ)', label: 'Kd (FOPID)', path: 'frequency.fopid.Kd', unit: '', type: 'float', range: [0, 50], group: 'm3' },
  { section: 'Kontroler FOPID (PI^λ D^μ)', label: 'Orde integral λ', path: 'frequency.fopid.lambda', unit: '', type: 'float', range: [0.05, 1.95], group: 'm3' },
  { section: 'Kontroler FOPID (PI^λ D^μ)', label: 'Orde derivatif μ', path: 'frequency.fopid.mu', unit: '', type: 'float', range: [0.05, 1.95], group: 'm3' },
  { section: 'Optimasi ZOA', label: 'Populasi', path: 'zoa.population', unit: '', type: 'int', range: [4, 200], group: 'm3' },
  { section: 'Optimasi ZOA', label: 'Iterasi maksimum', path: 'zoa.iterations', unit: '', type: 'int', range: [2, 500], group: 'm3' },
  { section: 'Optimasi ZOA', label: 'Jumlah run', path: 'zoa.n_independent_runs', unit: '', type: 'int', range: [1, 10], group: 'm3' },
  { section: 'Optimasi ZOA', label: 'Seed', path: 'zoa.seed', unit: '', type: 'int', range: [0, 1e9], group: 'm3' },
];

export const SPEEDS: Array<{ label: string; value: number }> = [
  { label: '1 jam / detik', value: 1 },
  { label: '3 jam / detik', value: 3 },
  { label: '6 jam / detik', value: 6 },
  { label: '12 jam / detik', value: 12 },
  { label: '1 hari / detik', value: 24 },
  { label: '3 hari / detik', value: 72 },
  { label: '1 minggu / detik', value: 168 },
  { label: '1 bulan / detik', value: 720 },
];

export const LIVE_SPEEDS: Array<{ label: string; value: number }> = [
  { label: '0,5x', value: 0.5 },
  { label: '1x (waktu nyata)', value: 1.0 },
  { label: '2x', value: 2.0 },
  { label: '5x', value: 5.0 },
  { label: '10x', value: 10.0 },
  { label: '20x', value: 20.0 },
];

export function cloneConfig(cfg: SimConfig): SimConfig {
  return JSON.parse(JSON.stringify(cfg));
}

export function getPath(obj: unknown, path: string): number {
  let node: Record<string, unknown> = obj as Record<string, unknown>;
  for (const p of path.split('.')) {
    node = node[p] as Record<string, unknown>;
  }
  return Number(node);
}

export function setPath(obj: unknown, path: string, value: number): void {
  let node: Record<string, unknown> = obj as Record<string, unknown>;
  const parts = path.split('.');
  for (let i = 0; i < parts.length - 1; i++) {
    node = node[parts[i]] as Record<string, unknown>;
  }
  node[parts[parts.length - 1]] = value;
}

export function formatParam(v: number): string {
  if (!Number.isFinite(v)) return '0';
  return Number.isInteger(v) ? String(v) : Number(v.toPrecision(10)).toString();
}

export function validateAndBuildConfig(baseCfg: SimConfig, rawInputs: Record<string, string>): {
  cfg: SimConfig;
  groups: Set<'m12' | 'm3'>;
} {
  const cfg = cloneConfig(baseCfg);
  const groups = new Set<'m12' | 'm3'>();
  for (const spec of PARAMS) {
    const raw = (rawInputs[spec.path] ?? '').trim().replace(',', '.');
    const parsed = Number(raw);
    if (raw === '' || !Number.isFinite(parsed)) {
      throw new Error(`Nilai '${spec.label}' tidak valid: '${raw}'.`);
    }
    const val = spec.type === 'int' ? Math.trunc(parsed) : parsed;
    if (val < spec.range[0] || val > spec.range[1]) {
      throw new Error(`'${spec.label}' harus di antara ${spec.range[0]} dan ${spec.range[1]} (nilai: ${val}).`);
    }
    if (getPath(baseCfg, spec.path) !== val) {
      groups.add(spec.group);
    }
    setPath(cfg, spec.path, val);
  }
  const t = cfg.turbine;
  if (!(0 < t.cut_in_ms && t.cut_in_ms < t.rated_speed_ms && t.rated_speed_ms < t.cut_out_ms)) {
    throw new Error('Harus berlaku: cut-in < rated speed < cut-out.');
  }
  if (cfg.load.peak_kw <= cfg.load.mean_kw) {
    throw new Error('Beban puncak harus lebih besar daripada beban rata-rata.');
  }
  const s = cfg.frequency.smr;
  if (!(s.min_kw < s.op_kw && s.op_kw < s.max_kw)) {
    throw new Error('Harus berlaku: SMR minimum < titik operasi standar < SMR maksimum.');
  }
  cfg.frequency.s_base_kw = cfg.load.peak_kw;
  s.rated_kw = s.max_kw;
  return { cfg, groups };
}
