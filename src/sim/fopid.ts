export type FopidMethod = 'grunwald_letnikov' | 'oustaloup';

export interface FopidParams {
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
  u_min: number;
  u_max: number;
  tau_d: number;
  dt: number;
}

export function glWeights(alpha: number, length: number): Float64Array {
  const m = Math.max(1, Math.trunc(length));
  const w = new Float64Array(m);
  w[0] = 1.0;
  for (let k = 1; k < m; k++) {
    w[k] = w[k - 1] * (1.0 - (alpha + 1.0) / k);
  }
  return w;
}

function oustaloupZpSections(
  gamma: number,
  order: number,
  wLow: number,
  wHigh: number
): { gain: number; wz: Float64Array; wp: Float64Array } {
  const n = Math.max(1, Math.trunc(order));
  const count = 2 * n + 1;
  const wz = new Float64Array(count);
  const wp = new Float64Array(count);
  const ratio = wHigh / wLow;
  for (let idx = 0; idx < count; idx++) {
    const k = idx - n;
    wz[idx] = wLow * Math.pow(ratio, (k + n + 0.5 * (1.0 - gamma)) / count);
    wp[idx] = wLow * Math.pow(ratio, (k + n + 0.5 * (1.0 + gamma)) / count);
  }
  return {
    gain: Math.pow(wHigh, gamma),
    wz,
    wp,
  };
}

class TustinCascade {
  private gain: number;
  private b0: Float64Array;
  private b1: Float64Array;
  private a1: Float64Array;
  private xPrev: Float64Array;
  private yPrev: Float64Array;

  constructor(gain: number, wz: Float64Array, wp: Float64Array, dt: number) {
    this.gain = gain;
    const n = wz.length;
    this.b0 = new Float64Array(n);
    this.b1 = new Float64Array(n);
    this.a1 = new Float64Array(n);
    this.xPrev = new Float64Array(n);
    this.yPrev = new Float64Array(n);
    const c = 2.0 / dt;
    for (let i = 0; i < n; i++) {
      const den = c + wp[i];
      this.b0[i] = (c + wz[i]) / den;
      this.b1[i] = (-c + wz[i]) / den;
      this.a1[i] = (-c + wp[i]) / den;
    }
  }

  reset(): void {
    this.xPrev.fill(0);
    this.yPrev.fill(0);
  }

  step(x: number): number {
    let val = x * this.gain;
    for (let i = 0; i < this.b0.length; i++) {
      const y = this.b0[i] * val + this.b1[i] * this.xPrev[i] - this.a1[i] * this.yPrev[i];
      this.xPrev[i] = val;
      this.yPrev[i] = y;
      val = y;
    }
    return val;
  }
}

export class FopidController {
  readonly p: FopidParams;
  private dt: number;
  private alphaF: number;
  private ef = 0;

  // Grunwald-Letnikov states
  private memI: number;
  private memD: number;
  private wI: Float64Array;
  private wD: Float64Array;
  private scaleI: number;
  private scaleD: number;
  private eHist: number[] = [];
  private efHist: number[] = [];

  // Oustaloup states
  private intState = 0;
  private fracIntFilter: TustinCascade | null = null;
  private fracDiffFilter: TustinCascade | null = null;
  private diffExtraOrder = false;
  private prevDfIn = 0;

  constructor(params: FopidParams) {
    if (!(params.lambda > 0 && params.lambda < 2)) {
      throw new Error(`Orde integral lambda harus di (0, 2), diterima ${params.lambda}.`);
    }
    if (!(params.mu > 0 && params.mu < 2)) {
      throw new Error(`Orde derivatif mu harus di (0, 2), diterima ${params.mu}.`);
    }
    this.p = { ...params };
    this.dt = params.dt;
    this.alphaF = this.dt / (params.tau_d + this.dt);

    this.memI = Math.max(64, Math.trunc(params.gl_memory));
    this.memD = Math.min(250, this.memI);
    this.wI = glWeights(-params.lambda, this.memI);
    this.wD = glWeights(params.mu, this.memD);
    this.scaleI = Math.pow(this.dt, params.lambda);
    this.scaleD = Math.pow(this.dt, -params.mu);

    if (params.method === 'oustaloup') {
      const gammaI = 1.0 - params.lambda;
      if (Math.abs(gammaI) > 1e-6) {
        const sI = oustaloupZpSections(gammaI, params.oustaloup_order, params.oustaloup_w_low, params.oustaloup_w_high);
        this.fracIntFilter = new TustinCascade(sI.gain, sI.wz, sI.wp, this.dt);
      }
      let gammaD = params.mu;
      if (params.mu > 1.0) {
        gammaD = params.mu - 1.0;
        this.diffExtraOrder = true;
      }
      if (Math.abs(gammaD) > 1e-6) {
        const sD = oustaloupZpSections(gammaD, params.oustaloup_order, params.oustaloup_w_low, params.oustaloup_w_high);
        this.fracDiffFilter = new TustinCascade(sD.gain, sD.wz, sD.wp, this.dt);
      }
    }
  }

  reset(): void {
    this.ef = 0;
    this.eHist = [];
    this.efHist = [];
    this.intState = 0;
    this.prevDfIn = 0;
    this.fracIntFilter?.reset();
    this.fracDiffFilter?.reset();
  }

  step(error: number): number {
    const e = error;
    this.ef = this.ef + this.alphaF * (e - this.ef);

    if (this.p.method === 'oustaloup') {
      let dBase = this.ef;
      if (this.diffExtraOrder) {
        dBase = (this.ef - this.prevDfIn) / this.dt;
        this.prevDfIn = this.ef;
      }
      const dTerm = this.fracDiffFilter ? this.fracDiffFilter.step(dBase) : dBase;
      const eFrac = this.fracIntFilter ? this.fracIntFilter.step(e) : e;
      const iCand = this.intState + eFrac * this.dt;
      const uUnsat = this.p.Kp * e + this.p.Ki * iCand + this.p.Kd * dTerm;
      const uSat = Math.max(this.p.u_min, Math.min(this.p.u_max, uUnsat));
      const windup = (uUnsat > this.p.u_max && e > 0) || (uUnsat < this.p.u_min && e < 0);
      if (!windup) this.intState = iCand;
      return uSat;
    }

    // Grunwald-Letnikov waktu diskrit
    this.efHist.push(this.ef);
    if (this.efHist.length > this.memD) this.efHist.shift();
    let dSum = 0;
    const nEf = this.efHist.length;
    for (let m = 0; m < nEf; m++) {
      dSum += this.wD[m] * this.efHist[nEf - 1 - m];
    }
    const dTerm = this.scaleD * dSum;

    // Integral fraksional dengan anti-windup kondisional
    let iSum = this.wI[0] * e;
    const nE = this.eHist.length;
    const maxK = Math.min(nE, this.memI - 1);
    for (let m = 1; m <= maxK; m++) {
      iSum += this.wI[m] * this.eHist[nE - m];
    }
    const iTerm = this.scaleI * iSum;

    const uUnsat = this.p.Kp * e + this.p.Ki * iTerm + this.p.Kd * dTerm;
    const uSat = Math.max(this.p.u_min, Math.min(this.p.u_max, uUnsat));
    const windup = (uUnsat > this.p.u_max && e > 0) || (uUnsat < this.p.u_min && e < 0);
    this.eHist.push(windup ? 0 : e);
    if (this.eHist.length > this.memI) this.eHist.shift();
    return uSat;
  }
}
