import { SimConfig } from './config';
import { powerCurvePoint } from './m1WindEnergy';
import { START_UTC_MS, TOTAL_HOURS } from './theme';

export interface PlaybackState {
  ts_utc_ms: number;
  ts_local_ms: number;
  v: number;
  p: number;
  load: number;
  mode: 'stop' | 'run' | 'rated' | 'cutout';
  rpm: number;
  visual_deg_per_s: number;
  smr: number;
  supply: number;
  dP: number;
  ramp: number;
  ramp_load: number;
  direct: number;
  surplus: number;
  deficit: number;
  hour_local: number;
  pos: number;
  frac_pos: number;
  e_pltb: number;
  e_load: number;
  e_used: number;
  e_smr: number;
  e_sur: number;
  e_def: number;
}

export interface WindowSeries {
  x: number[];
  v: number[];
  p: number[];
  load: number[];
  smr: number[];
  supply: number[];
  surplus: number[];
  deficit: number[];
  ramp_p: number[];
  ramp_l: number[];
}

export class Playback {
  static readonly RPM_MIN = 12.0;
  static readonly RPM_MAX = 24.0;

  v: Float32Array;
  L: Float32Array;
  p: Float32Array;
  smr_h: Float32Array;
  sur_h: Float32Array;
  def_h: Float32Array;
  used_h: Float32Array;

  cum: Record<'e_pltb' | 'e_load' | 'e_used' | 'e_smr' | 'e_sur' | 'e_def', Float64Array>;
  hourly: Record<'e_pltb' | 'e_load' | 'e_used' | 'e_smr' | 'e_sur' | 'e_def', Float32Array>;

  tb: SimConfig['turbine'];
  rated: number;
  R: number;
  tsr = 7.0;
  offset: number;
  smrMin: number;
  smrMax: number;
  n = TOTAL_HOURS;

  pos = 0;
  startPos = 0;
  speed = 24.0;
  playing = true;
  loop = true;
  angle = 0;

  private monthCache = new Map<number, Array<[number, number]>>();

  constructor(
    v: Float32Array,
    p: Float32Array,
    load: Float32Array,
    turbine: SimConfig['turbine'],
    utcOffset = 8.0,
    smrMin = 200.0,
    smrMax = 300.0
  ) {
    this.v = v;
    this.p = p;
    this.L = load;
    this.tb = turbine;
    this.rated = turbine.rated_kw * (turbine.units ?? 1);
    this.R = turbine.rotor_diameter_m / 2.0;
    this.offset = utcOffset;
    this.smrMin = smrMin;
    this.smrMax = smrMax;

    const n = TOTAL_HOURS;
    this.smr_h = new Float32Array(n);
    this.sur_h = new Float32Array(n);
    this.def_h = new Float32Array(n);
    this.used_h = new Float32Array(n);

    for (let i = 0; i < n; i++) {
      const pi = p[i];
      const li = load[i];
      const need = li - pi;
      const smr = need < smrMin ? smrMin : need > smrMax ? smrMax : need;
      const dP = pi + smr - li;
      this.smr_h[i] = smr;
      this.sur_h[i] = dP > 0 ? dP : 0;
      this.def_h[i] = dP < 0 ? -dP : 0;
      this.used_h[i] = pi < li ? pi : li;
    }

    const mkCum = (arr: Float32Array) => {
      const out = new Float64Array(n + 1);
      for (let i = 0; i < n; i++) out[i + 1] = out[i] + arr[i];
      return out;
    };

    this.cum = {
      e_pltb: mkCum(this.p),
      e_load: mkCum(this.L),
      e_used: mkCum(this.used_h),
      e_smr: mkCum(this.smr_h),
      e_sur: mkCum(this.sur_h),
      e_def: mkCum(this.def_h),
    };
    this.hourly = {
      e_pltb: this.p,
      e_load: this.L,
      e_used: this.used_h,
      e_smr: this.smr_h,
      e_sur: this.sur_h,
      e_def: this.def_h,
    };

    const ci = turbine.cut_in_ms;
    let firstActive = 0;
    for (let i = 0; i < n; i++) {
      if (v[i] >= ci) {
        firstActive = i;
        break;
      }
    }
    this.pos = firstActive;
    this.startPos = firstActive;
  }

  seekFraction(frac: number): void {
    const f = Math.min(Math.max(frac, 0), 1);
    this.pos = f * (this.n - 2);
    this.startPos = this.pos;
  }

  seekDate(isoDate: string): boolean {
    const parsed = Date.parse(isoDate.trim() + (isoDate.trim().length === 10 ? 'T00:00:00Z' : ''));
    if (!Number.isFinite(parsed)) return false;
    const hourIdx = Math.round((parsed - START_UTC_MS) / 3600_000);
    this.pos = Math.min(Math.max(hourIdx, 0), this.n - 2);
    this.startPos = this.pos;
    return true;
  }

  advance(dtReal: number): PlaybackState {
    const dtClamped = Math.max(0.005, Math.min(dtReal, 0.1));
    if (this.playing) {
      this.pos += this.speed * dtClamped;
      if (this.pos >= this.n - 2) {
        if (this.loop) {
          this.pos = 0;
          this.startPos = 0;
        } else {
          this.pos = this.n - 2;
          this.playing = false;
        }
      }
    }
    const st = this.state();
    let degS = st.visual_deg_per_s;
    if (!this.playing && (st.mode === 'run' || st.mode === 'rated')) {
      degS = Math.max(25.0, degS * 0.25);
    }
    this.angle = (this.angle + ((degS * Math.PI) / 180) * dtClamped) % (2 * Math.PI);
    return st;
  }

  state(): PlaybackState {
    const i = Math.min(Math.max(Math.floor(this.pos), 0), this.n - 2);
    const f = this.pos - i;
    const v = this.v[i] * (1 - f) + this.v[i + 1] * f;
    const load = this.L[i] * (1 - f) + this.L[i + 1] * f;
    const ci = this.tb.cut_in_ms;
    const rv = this.tb.rated_speed_ms;
    const co = this.tb.cut_out_ms;
    const p = powerCurvePoint(v, this.rated, ci, rv, co);

    let mode: PlaybackState['mode'] = 'stop';
    let rpm = 0;
    if (v < ci) {
      mode = 'stop';
      rpm = 0;
    } else if (v < rv) {
      mode = 'run';
      rpm = Math.min(Math.max(((this.tsr * v) / this.R) * (60 / (2 * Math.PI)), Playback.RPM_MIN), Playback.RPM_MAX);
    } else if (v < co) {
      mode = 'rated';
      rpm = Playback.RPM_MAX;
    } else {
      mode = 'cutout';
      rpm = 0;
    }

    const tsUtcMs = START_UTC_MS + (i + f) * 3600_000;
    const tsLocalMs = tsUtcMs + this.offset * 3600_000;
    const dLocal = new Date(tsLocalMs);
    const hourLocal = dLocal.getUTCHours() + dLocal.getUTCMinutes() / 60.0;

    const need = load - p;
    const smr = Math.min(Math.max(need, this.smrMin), this.smrMax);
    const supply = p + smr;
    const dP = supply - load;

    const s0 = Math.floor(this.startPos);
    const cumVal = (k: keyof Playback['cum']) => this.cum[k][i] + this.hourly[k][i] * f - this.cum[k][s0];

    const ramp = i > 0 ? this.p[i] - this.p[i - 1] : 0;
    const rampLoad = i > 0 ? this.L[i] - this.L[i - 1] : 0;
    const visualDegS = rpm > 0 ? rpm * 9.5 : 0;

    return {
      ts_utc_ms: tsUtcMs,
      ts_local_ms: tsLocalMs,
      v,
      p,
      load,
      mode,
      rpm,
      visual_deg_per_s: visualDegS,
      smr,
      supply,
      dP,
      ramp,
      ramp_load: rampLoad,
      direct: Math.min(p, load),
      surplus: Math.max(dP, 0),
      deficit: Math.max(-dP, 0),
      hour_local: hourLocal,
      pos: this.pos,
      frac_pos: this.pos / Math.max(this.n - 2, 1),
      e_pltb: cumVal('e_pltb'),
      e_load: cumVal('e_load'),
      e_used: cumVal('e_used'),
      e_smr: cumVal('e_smr'),
      e_sur: cumVal('e_sur'),
      e_def: cumVal('e_def'),
    };
  }

  window(hours: number, npts = 220): WindowSeries {
    const end = this.pos;
    const start = Math.max(0, end - hours);
    const x: number[] = [];
    const v: number[] = [];
    const p: number[] = [];
    const load: number[] = [];
    const smr: number[] = [];
    const supply: number[] = [];
    const surplus: number[] = [];
    const deficit: number[] = [];
    const ramp_p: number[] = [];
    const ramp_l: number[] = [];

    const ci = this.tb.cut_in_ms;
    const rv = this.tb.rated_speed_ms;
    const co = this.tb.cut_out_ms;

    for (let k = 0; k < npts; k++) {
      const xs = start + ((end - start) * k) / (npts - 1);
      const i = Math.min(Math.floor(xs), this.n - 2);
      const f = xs - i;
      const vi = this.v[i] * (1 - f) + this.v[i + 1] * f;
      const pi = powerCurvePoint(vi, this.rated, ci, rv, co);
      const li = this.L[i] * (1 - f) + this.L[i + 1] * f;
      const smri = Math.min(Math.max(li - pi, this.smrMin), this.smrMax);
      const supi = pi + smri;
      const dP = supi - li;
      const ih = Math.max(i, 1);

      x.push(xs - end);
      v.push(vi);
      p.push(pi);
      load.push(li);
      smr.push(smri);
      supply.push(supi);
      surplus.push(Math.max(dP, 0));
      deficit.push(-Math.max(-dP, 0));
      ramp_p.push(this.p[ih] - this.p[ih - 1]);
      ramp_l.push(this.L[ih] - this.L[ih - 1]);
    }
    return { x, v, p, load, smr, supply, surplus, deficit, ramp_p, ramp_l };
  }

  monthlyEnergy(year: number, key: keyof Playback['cum'] = 'e_pltb'): { vals: number[]; cur: number } {
    if (!this.monthCache.has(year)) {
      const bounds: Array<[number, number]> = [];
      for (let m = 0; m < 12; m++) {
        const stMs = Date.UTC(year, m, 1, 0, 0, 0);
        const enMs = Date.UTC(m === 11 ? year + 1 : year, (m + 1) % 12, 1, 0, 0, 0);
        const st = Math.max(0, Math.min(this.n - 1, Math.round((stMs - START_UTC_MS) / 3600_000)));
        const en = Math.max(0, Math.min(this.n - 1, Math.round((enMs - START_UTC_MS) / 3600_000)));
        bounds.push([st, en]);
      }
      this.monthCache.set(year, bounds);
    }

    const cum = this.cum[key];
    const hr = this.hourly[key];
    const E = (pos: number) => {
      const c = Math.min(Math.max(pos, 0), this.n - 1);
      const idx = Math.floor(c);
      return cum[idx] + (idx < this.n ? hr[idx] * (c - idx) : 0);
    };

    const vals: number[] = [];
    let cur = -1;
    const bounds = this.monthCache.get(year)!;
    for (let m = 0; m < 12; m++) {
      const [st, en] = bounds[m];
      if (this.pos <= st) {
        vals.push(0);
      } else {
        vals.push((E(Math.min(this.pos, en)) - E(st)) / 1000.0);
        if (this.pos < en) cur = m;
      }
    }
    return { vals, cur };
  }
}
