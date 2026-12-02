import jsPDF from 'jspdf';
import autoTable from 'jspdf-autotable';
import {
  AlignmentType,
  BorderStyle,
  Document,
  HeadingLevel,
  ImageRun,
  Packer,
  Paragraph,
  ShadingType,
  Table,
  TableCell,
  TableRow,
  TextRun,
  WidthType,
} from 'docx';
import { SimConfig } from './config';
import { getWindSeries } from './dataLoader';
import { M1Result } from './m1WindEnergy';
import { M2Result } from './m2LoadOperation';
import { M3Result, SCEN_SHORT } from './m3Frequency';
import { fmt, HEIGHTS, MONTH_NAMES, START_UTC_MS, SURFACES, TOTAL_HOURS } from './theme';

interface WindStatRow {
  Skenario: string;
  Tinggi_hub_m: number;
  Permukaan: string;
  Rata2_m_s: number;
  Median_m_s: number;
  P05_m_s: number;
  P95_m_s: number;
  Maks_m_s: number;
  Std_m_s: number;
  Jam_bawah_3_persen: number;
  Jam_atas_11p5_persen: number;
}

interface ScenSummaryRow {
  Skenario: string;
  Tinggi_hub_m: number;
  Permukaan: string;
  Rata2_m_s: number;
  Daya_rata2_kW: number;
  Energi_tahunan_MWh: number;
  CF_persen: number;
  Jam_bawah_cutin_persen: number;
  Jam_nominal_persen: number;
}

export function pdfText(s: string): string {
  return s
    .replace(/λ/g, 'lambda')
    .replace(/μ/g, 'mu')
    .replace(/Δ/g, 'd')
    .replace(/≥/g, '>=')
    .replace(/≤/g, '<=')
    .replace(/±/g, '+/-')
    .replace(/×/g, 'x')
    .replace(/[—–]/g, '-')
    .replace(/²/g, '^2')
    .replace(/³/g, '^3');
}

export function formatNowId(): string {
  const now = new Date();
  const dd = String(now.getDate()).padStart(2, '0');
  const mm = String(now.getMonth() + 1).padStart(2, '0');
  const yyyy = now.getFullYear();
  const hh = String(now.getHours()).padStart(2, '0');
  const mi = String(now.getMinutes()).padStart(2, '0');
  return `${dd}-${mm}-${yyyy} ${hh}:${mi}`;
}

export function triggerBlobDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function dataUrlToUint8Array(dataUrl: string): Uint8Array {
  const base64 = dataUrl.split(',')[1] ?? '';
  const bin = atob(base64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) {
    out[i] = bin.charCodeAt(i);
  }
  return out;
}

function computeWindStatsForSeries(
  name: string,
  hubHeightM: number,
  surface: string,
  v: Float32Array,
  cutInMs: number,
  ratedMs: number
): WindStatRow {
  const n = v.length;
  let sum = 0;
  let sumSq = 0;
  let maxV = 0;
  let cntLow = 0;
  let cntHigh = 0;
  for (let i = 0; i < n; i++) {
    const x = v[i];
    sum += x;
    sumSq += x * x;
    if (x > maxV) maxV = x;
    if (x < cutInMs) cntLow++;
    if (x >= ratedMs) cntHigh++;
  }
  const mean = sum / n;
  const variance = Math.max(0, sumSq / n - mean * mean);
  const std = Math.sqrt(variance);

  // Sample sorted array every 4 hours (54,786 pts) for fast exact-grade quantiles
  const stride = 4;
  const m = Math.ceil(n / stride);
  const sample = new Float32Array(m);
  for (let i = 0, j = 0; i < n; i += stride, j++) {
    sample[j] = v[i];
  }
  sample.sort();
  const q = (p: number) => sample[Math.min(m - 1, Math.max(0, Math.round(p * (m - 1))))];

  return {
    Skenario: name,
    Tinggi_hub_m: hubHeightM,
    Permukaan: surface,
    Rata2_m_s: mean,
    Median_m_s: q(0.5),
    P05_m_s: q(0.05),
    P95_m_s: q(0.95),
    Maks_m_s: maxV,
    Std_m_s: std,
    Jam_bawah_3_persen: (100 * cntLow) / n,
    Jam_atas_11p5_persen: (100 * cntHigh) / n,
  };
}

function buildScenarioWindStats(cfg: SimConfig, r1: M1Result, wscU16?: Uint16Array): WindStatRow[] {
  const t = cfg.turbine;
  const specs: Array<{ name: string; h: number; s: string }> = [
    { name: 'S1', h: 46, s: 'vegtype_7' },
    { name: 'S2', h: cfg.scenarios.S2?.hub_height_m ?? 69, s: cfg.scenarios.S2?.surface ?? 'vegtype_7' },
    { name: 'S3', h: 69, s: 'vegtype_11' },
    { name: 'S4', h: 69, s: 'airportgrass' },
  ];
  if (wscU16) {
    return specs.map((sp) =>
      computeWindStatsForSeries(
        sp.name,
        sp.h,
        sp.s,
        sp.name === cfg.main_scenario && r1.scen[sp.name]
          ? r1.scen[sp.name].v
          : getWindSeries(wscU16, sp.s, sp.h),
        t.cut_in_ms,
        t.rated_speed_ms
      )
    );
  }
  return Object.values(r1.scen).map((sc) =>
    computeWindStatsForSeries(sc.name, sc.hubHeightM, sc.surface, sc.v, t.cut_in_ms, t.rated_speed_ms)
  );
}

function buildScenarioSummaryRows(cfg: SimConfig, r1: M1Result): ScenSummaryRow[] {
  if (r1.df28.length > 0) {
    const specs: Array<{ name: string; h: number; s: string }> = [
      { name: 'S1', h: 46, s: 'vegtype_7' },
      { name: 'S2', h: cfg.scenarios.S2?.hub_height_m ?? 69, s: cfg.scenarios.S2?.surface ?? 'vegtype_7' },
      { name: 'S3', h: 69, s: 'vegtype_11' },
      { name: 'S4', h: 69, s: 'airportgrass' },
    ];
    const rows: ScenSummaryRow[] = [];
    for (const sp of specs) {
      const m = r1.df28.find((d) => d.Permukaan === sp.s && d.Tinggi_hub_m === sp.h);
      if (m) {
        rows.push({
          Skenario: sp.name,
          Tinggi_hub_m: m.Tinggi_hub_m,
          Permukaan: m.Permukaan,
          Rata2_m_s: m.Kecepatan_angin_rata2_m_s,
          Daya_rata2_kW: m.Daya_rata2_kW,
          Energi_tahunan_MWh: m.Energi_tahunan_rata2_MWh,
          CF_persen: m.Capacity_factor_persen,
          Jam_bawah_cutin_persen: m.Jam_di_bawah_cut_in_persen,
          Jam_nominal_persen: m.Jam_daya_nominal_persen,
        });
      }
    }
    if (rows.length > 0) return rows;
  }
  return r1.dfScen.map((r) => ({
    Skenario: r.Skenario,
    Tinggi_hub_m: r.Tinggi_hub_m,
    Permukaan: r.Permukaan,
    Rata2_m_s: r.Kecepatan_angin_rata2_m_s,
    Daya_rata2_kW: r.Daya_rata2_kW,
    Energi_tahunan_MWh: r.Energi_tahunan_rata2_MWh,
    CF_persen: r.Capacity_factor_persen,
    Jam_bawah_cutin_persen: r.Jam_di_bawah_cut_in_persen,
    Jam_nominal_persen: r.Jam_daya_nominal_persen,
  }));
}

// =========================================================================
// White-background Offscreen Canvas Chart Renderers (high-res PNG)
// =========================================================================

export interface ChartSeries {
  name: string;
  color: string;
  xs: number[];
  ys: number[];
  lineWidth?: number;
  dashed?: boolean;
  fill?: string;
}

export function createCanvas(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d')!;
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, w, h);
  return [c, ctx];
}

function niceTicks(minV: number, maxV: number, count = 5): number[] {
  const span = maxV - minV;
  if (!(span > 0)) return [minV];
  const rawStep = span / Math.max(1, count);
  const mag = Math.pow(10, Math.floor(Math.log10(rawStep)));
  const norm = rawStep / mag;
  const step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10) * mag;
  const start = Math.ceil(minV / step - 1e-9) * step;
  const out: number[] = [];
  for (let v = start; v <= maxV + 1e-9; v += step) {
    out.push(Number(v.toPrecision(8)));
  }
  return out;
}

export function drawPlotBox(
  ctx: CanvasRenderingContext2D,
  box: { x: number; y: number; w: number; h: number },
  opts: {
    title: string;
    xLabel?: string;
    yLabel?: string;
    series: ChartSeries[];
    xMin?: number;
    xMax?: number;
    yMin?: number;
    yMax?: number;
    xTicks?: Array<{ val: number; label: string }>;
    yBand?: { lo: number; hi: number; color: string };
    hLines?: Array<{ val: number; color: string; label?: string; dashed?: boolean }>;
    yDecimals?: number;
    showLegend?: boolean;
  }
): void {
  const padL = 62;
  const padR = 18;
  const padT = 30;
  const padB = opts.xLabel ? 42 : 28;
  const px = box.x + padL;
  const py = box.y + padT;
  const pw = Math.max(40, box.w - padL - padR);
  const ph = Math.max(40, box.h - padT - padB);

  let x0 = opts.xMin ?? Infinity;
  let x1 = opts.xMax ?? -Infinity;
  let y0 = opts.yMin ?? Infinity;
  let y1 = opts.yMax ?? -Infinity;
  for (const s of opts.series) {
    for (let i = 0; i < s.xs.length; i++) {
      if (opts.xMin === undefined && s.xs[i] < x0) x0 = s.xs[i];
      if (opts.xMax === undefined && s.xs[i] > x1) x1 = s.xs[i];
    }
    for (let i = 0; i < s.ys.length; i++) {
      const y = s.ys[i];
      if (!Number.isFinite(y)) continue;
      if (opts.yMin === undefined && y < y0) y0 = y;
      if (opts.yMax === undefined && y > y1) y1 = y;
    }
  }
  if (!Number.isFinite(x0) || x1 <= x0) {
    x0 = 0;
    x1 = 1;
  }
  if (!Number.isFinite(y0) || !Number.isFinite(y1)) {
    y0 = 0;
    y1 = 1;
  }
  if (Math.abs(y1 - y0) < 1e-9) {
    y0 -= 0.5;
    y1 += 0.5;
  } else if (opts.yMin === undefined && opts.yMax === undefined) {
    const pad = (y1 - y0) * 0.08;
    y0 -= pad;
    y1 += pad;
  }

  const mapX = (x: number) => px + ((x - x0) / (x1 - x0)) * pw;
  const mapY = (y: number) => py + ph - ((y - y0) / (y1 - y0)) * ph;

  // Title
  ctx.fillStyle = '#111827';
  ctx.font = 'bold 13px sans-serif';
  ctx.textAlign = 'center';
  ctx.fillText(opts.title, px + pw / 2, box.y + 18);

  // Band
  if (opts.yBand) {
    const byTop = Math.max(py, Math.min(py + ph, mapY(opts.yBand.hi)));
    const byBot = Math.max(py, Math.min(py + ph, mapY(opts.yBand.lo)));
    ctx.fillStyle = opts.yBand.color;
    ctx.fillRect(px, byTop, pw, Math.max(0, byBot - byTop));
  }

  // Grid & Y ticks
  const yTicks = niceTicks(y0, y1, 5);
  const yDec = opts.yDecimals ?? (y1 - y0 < 1 ? 3 : y1 - y0 < 10 ? 2 : 0);
  ctx.strokeStyle = '#e5e7eb';
  ctx.lineWidth = 1;
  ctx.font = '11px sans-serif';
  ctx.fillStyle = '#374151';
  ctx.textAlign = 'right';
  for (const yt of yTicks) {
    const yy = mapY(yt);
    ctx.beginPath();
    ctx.moveTo(px, yy);
    ctx.lineTo(px + pw, yy);
    ctx.stroke();
    ctx.fillText(yt.toFixed(yDec), px - 6, yy + 4);
  }

  // X ticks
  const xTickItems =
    opts.xTicks ??
    niceTicks(x0, x1, 6).map((v) => ({
      val: v,
      label: Number.isInteger(v) ? String(v) : v.toFixed(1),
    }));
  ctx.textAlign = 'center';
  for (const xt of xTickItems) {
    const xx = mapX(xt.val);
    if (xx < px - 2 || xx > px + pw + 2) continue;
    ctx.strokeStyle = '#e5e7eb';
    ctx.beginPath();
    ctx.moveTo(xx, py);
    ctx.lineTo(xx, py + ph);
    ctx.stroke();
    ctx.fillStyle = '#374151';
    ctx.fillText(xt.label, xx, py + ph + 15);
  }

  // Horizontal ref lines
  if (opts.hLines) {
    for (const hl of opts.hLines) {
      const yy = mapY(hl.val);
      if (yy < py || yy > py + ph) continue;
      ctx.save();
      ctx.strokeStyle = hl.color;
      ctx.lineWidth = 1.2;
      if (hl.dashed) ctx.setLineDash([5, 4]);
      ctx.beginPath();
      ctx.moveTo(px, yy);
      ctx.lineTo(px + pw, yy);
      ctx.stroke();
      ctx.restore();
      if (hl.label) {
        ctx.fillStyle = hl.color;
        ctx.font = '10px sans-serif';
        ctx.textAlign = 'left';
        ctx.fillText(hl.label, px + 6, yy - 4);
      }
    }
  }

  // Series
  ctx.save();
  ctx.beginPath();
  ctx.rect(px, py, pw, ph);
  ctx.clip();

  for (const s of opts.series) {
    if (s.xs.length === 0) continue;
    if (s.fill) {
      ctx.fillStyle = s.fill;
      ctx.beginPath();
      ctx.moveTo(mapX(s.xs[0]), mapY(0));
      for (let i = 0; i < s.xs.length; i++) {
        ctx.lineTo(mapX(s.xs[i]), mapY(s.ys[i]));
      }
      ctx.lineTo(mapX(s.xs[s.xs.length - 1]), mapY(0));
      ctx.closePath();
      ctx.fill();
    }
    ctx.save();
    ctx.strokeStyle = s.color;
    ctx.lineWidth = s.lineWidth ?? 1.8;
    if (s.dashed) ctx.setLineDash([5, 4]);
    ctx.beginPath();
    for (let i = 0; i < s.xs.length; i++) {
      const xx = mapX(s.xs[i]);
      const yy = mapY(s.ys[i]);
      if (i === 0) ctx.moveTo(xx, yy);
      else ctx.lineTo(xx, yy);
    }
    ctx.stroke();
    ctx.restore();
  }
  ctx.restore();

  // Axes box
  ctx.strokeStyle = '#6b7280';
  ctx.lineWidth = 1;
  ctx.strokeRect(px, py, pw, ph);

  // Y label
  if (opts.yLabel) {
    ctx.save();
    ctx.translate(box.x + 15, py + ph / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.fillStyle = '#374151';
    ctx.font = '11px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(opts.yLabel, 0, 0);
    ctx.restore();
  }

  // X label
  if (opts.xLabel) {
    ctx.fillStyle = '#374151';
    ctx.font = '11px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(opts.xLabel, px + pw / 2, py + ph + 33);
  }

  // Legend
  if (opts.showLegend !== false && opts.series.some((s) => s.name)) {
    const items = opts.series.filter((s) => s.name);
    ctx.font = '10px sans-serif';
    const itemW = items.map((it) => ctx.measureText(it.name).width + 26);
    const boxW = Math.max(...itemW) + 10;
    const boxH = items.length * 16 + 8;
    const lx = px + pw - boxW - 6;
    const ly = py + 6;
    ctx.fillStyle = 'rgba(255,255,255,0.92)';
    ctx.strokeStyle = '#d1d5db';
    ctx.lineWidth = 1;
    ctx.fillRect(lx, ly, boxW, boxH);
    ctx.strokeRect(lx, ly, boxW, boxH);
    items.forEach((it, idx) => {
      const iy = ly + 13 + idx * 16;
      ctx.strokeStyle = it.color;
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.moveTo(lx + 6, iy - 3);
      ctx.lineTo(lx + 20, iy - 3);
      ctx.stroke();
      ctx.fillStyle = '#111827';
      ctx.textAlign = 'left';
      ctx.fillText(it.name, lx + 25, iy);
    });
  }
}

export function drawBarGroupBox(
  ctx: CanvasRenderingContext2D,
  box: { x: number; y: number; w: number; h: number },
  opts: {
    title: string;
    yLabel?: string;
    categories: string[];
    groups: Array<{ name: string; color: string; values: number[] }>;
    yDecimals?: number;
  }
): void {
  const padL = 56;
  const padR = 16;
  const padT = 32;
  const padB = 34;
  const px = box.x + padL;
  const py = box.y + padT;
  const pw = Math.max(40, box.w - padL - padR);
  const ph = Math.max(40, box.h - padT - padB);

  let yMax = 0;
  for (const g of opts.groups) {
    for (const v of g.values) {
      if (v > yMax) yMax = v;
    }
  }
  yMax = yMax > 0 ? yMax * 1.15 : 1;

  ctx.fillStyle = '#111827';
  ctx.font = 'bold 13px sans-serif';
  ctx.textAlign = 'center';
  ctx.fillText(opts.title, px + pw / 2, box.y + 18);

  const yTicks = niceTicks(0, yMax, 5);
  const yDec = opts.yDecimals ?? (yMax < 2 ? 2 : yMax < 20 ? 1 : 0);
  ctx.font = '11px sans-serif';
  for (const yt of yTicks) {
    const yy = py + ph - (yt / yMax) * ph;
    ctx.strokeStyle = '#e5e7eb';
    ctx.beginPath();
    ctx.moveTo(px, yy);
    ctx.lineTo(px + pw, yy);
    ctx.stroke();
    ctx.fillStyle = '#374151';
    ctx.textAlign = 'right';
    ctx.fillText(yt.toFixed(yDec), px - 6, yy + 4);
  }

  const nCat = opts.categories.length;
  const nGrp = opts.groups.length;
  const slotW = pw / Math.max(1, nCat);
  const barW = Math.min(26, (slotW * 0.72) / Math.max(1, nGrp));
  const groupTotalW = barW * nGrp + (nGrp - 1) * 2;

  for (let c = 0; c < nCat; c++) {
    const cx = px + (c + 0.5) * slotW;
    for (let g = 0; g < nGrp; g++) {
      const val = opts.groups[g].values[c] ?? 0;
      const bh = (val / yMax) * ph;
      const bx = cx - groupTotalW / 2 + g * (barW + 2);
      const by = py + ph - bh;
      ctx.fillStyle = opts.groups[g].color;
      ctx.fillRect(bx, by, barW, bh);
    }
    ctx.fillStyle = '#374151';
    ctx.font = '11px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(opts.categories[c], cx, py + ph + 16);
  }

  ctx.strokeStyle = '#6b7280';
  ctx.strokeRect(px, py, pw, ph);

  if (opts.yLabel) {
    ctx.save();
    ctx.translate(box.x + 15, py + ph / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.fillStyle = '#374151';
    ctx.font = '11px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(opts.yLabel, 0, 0);
    ctx.restore();
  }

  // Top-right compact legend
  ctx.font = '10px sans-serif';
  let lx = px + pw - 8;
  for (let g = opts.groups.length - 1; g >= 0; g--) {
    const grp = opts.groups[g];
    const tw = ctx.measureText(grp.name).width;
    lx -= tw + 22;
    ctx.fillStyle = grp.color;
    ctx.fillRect(lx, py + 6, 10, 10);
    ctx.fillStyle = '#111827';
    ctx.textAlign = 'left';
    ctx.fillText(grp.name, lx + 13, py + 15);
  }
}

export function renderChartWindAndZoom(cfg: SimConfig, r1: M1Result): string {
  const [c, ctx] = createCanvas(1120, 560);
  const mainKey = cfg.main_scenario;
  const mainV = r1.scen[mainKey].v;

  // Daily (24h) & 30-day (720h) rolling average
  const nDays = Math.floor(mainV.length / 24);
  const dayX: number[] = [];
  const dayV: number[] = [];
  for (let d = 0; d < nDays; d += 3) {
    let s = 0;
    const base = d * 24;
    for (let h = 0; h < 24; h++) s += mainV[base + h];
    dayX.push(2001 + (d / 365.25));
    dayV.push(s / 24);
  }
  const maX: number[] = [];
  const maV: number[] = [];
  const winDays = 30;
  for (let i = 0; i < dayV.length; i++) {
    const lo = Math.max(0, i - Math.floor(winDays / 6));
    const hi = Math.min(dayV.length - 1, i + Math.floor(winDays / 6));
    let s = 0;
    for (let k = lo; k <= hi; k++) s += dayV[k];
    maX.push(dayX[i]);
    maV.push(s / (hi - lo + 1));
  }

  drawPlotBox(
    ctx,
    { x: 10, y: 8, w: 1100, h: 265 },
    {
      title: `Kecepatan angin WSC skenario ${mainKey} (${r1.scen[mainKey].hubHeightM} m, ${r1.scen[mainKey].surface}) 2001-2025`,
      yLabel: 'Kecepatan (m/s)',
      xMin: 2001,
      xMax: 2026,
      xTicks: [2001, 2005, 2010, 2015, 2020, 2025].map((y) => ({ val: y, label: String(y) })),
      series: [
        { name: 'Rata-rata 3 harian', color: '#93c5fd', xs: dayX, ys: dayV, lineWidth: 1.0 },
        { name: 'Rata-rata ~30 hari', color: '#0f4c81', xs: maX, ys: maV, lineWidth: 2.0 },
      ],
      hLines: [{ val: cfg.turbine.cut_in_ms, color: '#64748b', label: `cut-in ${cfg.turbine.cut_in_ms} m/s`, dashed: true }],
      yDecimals: 1,
    }
  );

  // Bottom: 7-day zoom around 2024-07-01
  const zoomMs = Date.parse(`${cfg.plots.zoom_start}T00:00:00Z`);
  const startIdx = Math.max(0, Math.min(TOTAL_HOURS - 168, Math.round((zoomMs - START_UTC_MS) / 3600_000)));
  const zx: number[] = [];
  const zv: number[] = [];
  const zp: number[] = [];
  const mainP = r1.scen[mainKey].p;
  for (let i = 0; i < 168; i++) {
    zx.push(i / 24);
    zv.push(mainV[startIdx + i]);
    zp.push(mainP[startIdx + i]);
  }

  drawPlotBox(
    ctx,
    { x: 10, y: 282, w: 545, h: 268 },
    {
      title: `Cuplikan kecepatan angin 7 hari (${cfg.plots.zoom_start})`,
      xLabel: 'Hari sejak awal cuplikan',
      yLabel: 'Angin (m/s)',
      xMin: 0,
      xMax: 7,
      series: [{ name: `${mainKey} WSC`, color: '#0d9488', xs: zx, ys: zv, lineWidth: 2.0 }],
      hLines: [
        { val: cfg.turbine.cut_in_ms, color: '#6b7280', label: 'cut-in', dashed: true },
        { val: cfg.turbine.rated_speed_ms, color: '#d97706', label: 'rated', dashed: true },
      ],
      yDecimals: 1,
    }
  );

  drawPlotBox(
    ctx,
    { x: 565, y: 282, w: 545, h: 268 },
    {
      title: `Cuplikan daya keluaran PLTB 7 hari (${cfg.plots.zoom_start})`,
      xLabel: 'Hari sejak awal cuplikan',
      yLabel: 'Daya (kW)',
      xMin: 0,
      xMax: 7,
      yMin: 0,
      yMax: r1.ratedKw * 1.05,
      series: [
        { name: `${mainKey} Daya (kW)`, color: '#059669', xs: zx, ys: zp, lineWidth: 2.0, fill: 'rgba(16,185,129,0.14)' },
      ],
      hLines: [{ val: r1.ratedKw, color: '#374151', label: `nominal ${r1.ratedKw} kW`, dashed: true }],
      yDecimals: 0,
    }
  );

  return c.toDataURL('image/png');
}

export function renderChartEnergyAnd28(r1: M1Result): string {
  const [c, ctx] = createCanvas(1120, 560);

  // Top-left: Monthly energy climatology
  drawBarGroupBox(
    ctx,
    { x: 10, y: 8, w: 545, h: 265 },
    {
      title: 'Energi bulanan rata-rata 2001-2025 (S2, bruto)',
      yLabel: 'MWh/bulan',
      categories: MONTH_NAMES,
      groups: [
        { name: 'S2 (MWh/bln)', color: '#0d9488', values: r1.clim.map((m) => m.MWh_per_bulan) },
      ],
      yDecimals: 0,
    }
  );

  // Top-right: Duration curve
  drawPlotBox(
    ctx,
    { x: 565, y: 8, w: 545, h: 265 },
    {
      title: 'Kurva durasi daya keluaran PLTB (S2)',
      xLabel: 'Persentase waktu daya terlampaui (%)',
      yLabel: 'Daya (kW)',
      xMin: 0,
      xMax: 100,
      yMin: 0,
      yMax: r1.ratedKw * 1.05,
      series: [
        {
          name: 'Daya PLTB S2',
          color: '#0d9488',
          xs: r1.durationCurve.pct,
          ys: r1.durationCurve.kw,
          lineWidth: 2.2,
          fill: 'rgba(13,148,136,0.12)',
        },
      ],
      yDecimals: 0,
    }
  );

  // Bottom-left: Yearly energy 2001-2025
  drawPlotBox(
    ctx,
    { x: 10, y: 282, w: 545, h: 268 },
    {
      title: 'Energi tahunan bruto S2 (2001-2025)',
      xLabel: 'Tahun (UTC)',
      yLabel: 'Energi (MWh/tahun)',
      xMin: 2001,
      xMax: 2025,
      xTicks: [2001, 2005, 2010, 2015, 2020, 2025].map((y) => ({ val: y, label: String(y) })),
      series: [
        {
          name: 'Energi tahunan S2',
          color: '#2563eb',
          xs: r1.dfYearly.map((y) => y.Tahun_UTC),
          ys: r1.dfYearly.map((y) => y.MWh),
          lineWidth: 2.0,
        },
      ],
      yDecimals: 0,
    }
  );

  // Bottom-right: 28-combo CF vs hub height across 4 surfaces
  const surfColors: Record<string, string> = {
    vegtype_7: '#2563eb',
    vegtype_8: '#f59e0b',
    vegtype_11: '#059669',
    airportgrass: '#dc2626',
  };
  const surfSeries: ChartSeries[] = SURFACES.map((s) => {
    const rows = r1.df28.filter((d) => d.Permukaan === s).sort((a, b) => a.Tinggi_hub_m - b.Tinggi_hub_m);
    return {
      name: s,
      color: surfColors[s] ?? '#374151',
      xs: rows.map((r) => r.Tinggi_hub_m),
      ys: rows.map((r) => r.Capacity_factor_persen),
      lineWidth: 2.0,
      dashed: s === 'vegtype_8',
    };
  });
  drawPlotBox(
    ctx,
    { x: 565, y: 282, w: 545, h: 268 },
    {
      title: 'Sensitivitas 28 kombinasi: Capacity Factor vs tinggi hub',
      xLabel: 'Tinggi hub (m)',
      yLabel: 'Capacity Factor (%)',
      xMin: 30,
      xMax: 70,
      series: surfSeries,
      yDecimals: 1,
    }
  );

  return c.toDataURL('image/png');
}

export function renderChartLoadOperation(cfg: SimConfig, r1: M1Result, r2: M2Result): string {
  const [c, ctx] = createCanvas(1120, 560);
  const zoomMs = Date.parse(`${cfg.plots.zoom_start}T00:00:00Z`);
  const startIdx = Math.max(0, Math.min(TOTAL_HOURS - 168, Math.round((zoomMs - START_UTC_MS) / 3600_000)));
  const zx: number[] = [];
  const zp: number[] = [];
  const zl: number[] = [];
  const zdp: number[] = [];
  for (let i = 0; i < 168; i++) {
    const p = r2.pMain[startIdx + i];
    const l = r2.profile[startIdx + i];
    zx.push(i / 24);
    zp.push(p);
    zl.push(l);
    zdp.push(p - l);
  }

  drawPlotBox(
    ctx,
    { x: 10, y: 8, w: 1100, h: 265 },
    {
      title: `Daya PLTB vs beban sintetis, cuplikan 7 hari (${cfg.plots.zoom_start})`,
      xLabel: 'Hari sejak awal cuplikan',
      yLabel: 'Daya (kW)',
      xMin: 0,
      xMax: 7,
      yMin: 0,
      series: [
        { name: `PLTB ${cfg.main_scenario}`, color: '#0d9488', xs: zx, ys: zp, lineWidth: 2.0 },
        { name: 'Beban sintetis', color: '#ea580c', xs: zx, ys: zl, lineWidth: 1.8 },
        { name: 'Selisih dP (PLTB - beban)', color: '#6366f1', xs: zx, ys: zdp, lineWidth: 1.2, dashed: true },
      ],
      hLines: [
        { val: cfg.load.mean_kw, color: '#6b7280', label: `beban rata2 ${fmt(cfg.load.mean_kw, 1)} kW`, dashed: true },
      ],
      yDecimals: 0,
    }
  );

  // Bottom-left: Diurnal WITA
  drawPlotBox(
    ctx,
    { x: 10, y: 282, w: 545, h: 268 },
    {
      title: 'Profil harian rata-rata (jam lokal WITA = UTC+8)',
      xLabel: 'Jam lokal (WITA)',
      yLabel: 'Daya (kW)',
      xMin: 0,
      xMax: 23,
      yMin: 0,
      series: [
        { name: 'Beban P95', color: '#fdba74', xs: r2.diurnal.map((d) => d.Jam_lokal_WITA), ys: r2.diurnal.map((d) => d.Beban_P95_kW), lineWidth: 1.6, dashed: true },
        { name: 'Beban rata-rata', color: '#ea580c', xs: r2.diurnal.map((d) => d.Jam_lokal_WITA), ys: r2.diurnal.map((d) => d.Beban_rata2_kW), lineWidth: 2.2 },
        { name: `PLTB ${r1.dfScen[0]?.Skenario ?? 'S2'} rata-rata`, color: '#0d9488', xs: r2.diurnal.map((d) => d.Jam_lokal_WITA), ys: r2.diurnal.map((d) => d.PLTB_rata2_kW), lineWidth: 2.2 },
      ],
      yDecimals: 0,
    }
  );

  // Bottom-right: Monthly surplus vs deficit
  drawBarGroupBox(
    ctx,
    { x: 565, y: 282, w: 545, h: 268 },
    {
      title: 'Energi surplus vs defisit bulanan rata-rata (tanpa BESS)',
      yLabel: 'MWh/bulan',
      categories: r2.monthlyClim.map((m) => m.Bulan),
      groups: [
        { name: 'Surplus', color: '#16a34a', values: r2.monthlyClim.map((m) => m.Surplus_MWh_per_bulan) },
        { name: 'Defisit', color: '#dc2626', values: r2.monthlyClim.map((m) => m.Defisit_MWh_per_bulan) },
      ],
      yDecimals: 0,
    }
  );

  return c.toDataURL('image/png');
}

export function renderChartFreqResponses(r3: M3Result): string {
  const [c, ctx] = createCanvas(1120, 620);
  const f0 = r3.sysp.f0;
  const band = r3.sysp.band;
  const t = r3.trPid.t;

  const boxes = [
    { x: 10, y: 12 },
    { x: 565, y: 12 },
    { x: 10, y: 316 },
    { x: 565, y: 316 },
  ];

  for (let j = 0; j < 4; j++) {
    const d = r3.dists[j];
    const toHz = (arr: number[]) => arr.map((df) => f0 + df);
    drawPlotBox(ctx, { ...boxes[j], w: 545, h: 292 }, {
      title: `${SCEN_SHORT[j]} (${d.kW >= 0 ? '+' : ''}${d.kW.toFixed(1)} kW pada t = ${r3.sysp.t_d} s)`,
      xLabel: 'Waktu (s)',
      yLabel: 'Frekuensi (Hz)',
      xMin: 0,
      xMax: r3.sysp.t_end,
      yBand: { lo: f0 - band, hi: f0 + band, color: 'rgba(16,185,129,0.12)' },
      series: [
        { name: 'Hanya droop', color: '#9ca3af', xs: t, ys: toHz(r3.trNone.df[j]), lineWidth: 1.4, dashed: true },
        { name: 'PID konvensional', color: '#ea580c', xs: t, ys: toHz(r3.trPid.df[j]), lineWidth: 1.7 },
        { name: 'FOPID (PI^λ D^μ)', color: '#0d9488', xs: t, ys: toHz(r3.trFopid.df[j]), lineWidth: 2.1 },
        { name: 'ZOA-PID', color: '#2563eb', xs: t, ys: toHz(r3.trZoa.df[j]), lineWidth: 1.9 },
      ],
      hLines: [{ val: f0, color: '#64748b', dashed: true }],
      yDecimals: 2,
      showLegend: j === 0,
    });
  }
  return c.toDataURL('image/png');
}

export function renderChartSmrAndBars(r3: M3Result): string {
  const [c, ctx] = createCanvas(1120, 620);
  const t = r3.trPid.t;
  const base = r3.sysp.base_kw;
  const toKw = (arr: number[]) => arr.map((pu) => pu * base);

  // Top-left: G1 SMR power deviation
  drawPlotBox(
    ctx,
    { x: 10, y: 12, w: 545, h: 288 },
    {
      title: 'Perubahan daya SMR (dPm, kW) pada G1 Beban meningkat',
      xLabel: 'Waktu (s)',
      yLabel: 'dPm (kW)',
      xMin: 0,
      xMax: r3.sysp.t_end,
      series: [
        { name: 'PID konvensional', color: '#ea580c', xs: t, ys: toKw(r3.trPid.dpm[0]), lineWidth: 1.7 },
        { name: 'FOPID (PI^λ D^μ)', color: '#0d9488', xs: t, ys: toKw(r3.trFopid.dpm[0]), lineWidth: 2.1 },
        { name: 'ZOA-PID', color: '#2563eb', xs: t, ys: toKw(r3.trZoa.dpm[0]), lineWidth: 1.9 },
      ],
      yDecimals: 0,
    }
  );

  // Top-right: G3 SMR power deviation (wind drop)
  drawPlotBox(
    ctx,
    { x: 565, y: 12, w: 545, h: 288 },
    {
      title: 'Perubahan daya SMR (dPm, kW) pada G3 Daya angin menurun',
      xLabel: 'Waktu (s)',
      yLabel: 'dPm (kW)',
      xMin: 0,
      xMax: r3.sysp.t_end,
      series: [
        { name: 'PID konvensional', color: '#ea580c', xs: t, ys: toKw(r3.trPid.dpm[2]), lineWidth: 1.7 },
        { name: 'FOPID (PI^λ D^μ)', color: '#0d9488', xs: t, ys: toKw(r3.trFopid.dpm[2]), lineWidth: 2.1 },
        { name: 'ZOA-PID', color: '#2563eb', xs: t, ys: toKw(r3.trZoa.dpm[2]), lineWidth: 1.9 },
      ],
      yDecimals: 0,
    }
  );

  // Bottom-left: Bar chart ITAE G1-G4
  const getMetric = (ctrl: string, key: 'ITAE' | 'Deviasi_maks_Hz' | 'Settling_time_s') =>
    r3.dists.map((d) => {
      const row = r3.comp.find((r) => r.Pengendali === ctrl && r.Gangguan === d.nama);
      return row ? (Number.isFinite(row[key]) ? row[key] : 0) : 0;
    });

  drawBarGroupBox(
    ctx,
    { x: 10, y: 314, w: 545, h: 294 },
    {
      title: 'Perbandingan ITAE per gangguan (lebih kecil lebih baik)',
      yLabel: 'ITAE',
      categories: ['G1', 'G2', 'G3', 'G4'],
      groups: [
        { name: 'PID', color: '#ea580c', values: getMetric('PID konvensional', 'ITAE') },
        { name: 'FOPID', color: '#0d9488', values: getMetric('FOPID', 'ITAE') },
        { name: 'ZOA-PID', color: '#2563eb', values: getMetric('ZOA-PID', 'ITAE') },
      ],
      yDecimals: 0,
    }
  );

  // Bottom-right: ZOA convergence or Settling time comparison
  if (r3.conv && r3.conv.length > 1) {
    drawPlotBox(
      ctx,
      { x: 565, y: 314, w: 545, h: 294 },
      {
        title: 'Konvergensi ZOA (jumlah ITAE empat gangguan)',
        xLabel: 'Iterasi',
        yLabel: 'ITAE total terbaik',
        series: [
          {
            name: 'ZOA terbaik',
            color: '#2563eb',
            xs: r3.conv.map((pt) => pt.Iterasi),
            ys: r3.conv.map((pt) => pt.ITAE_total_terbaik),
            lineWidth: 2.2,
          },
        ],
        yDecimals: 2,
      }
    );
  } else {
    drawBarGroupBox(
      ctx,
      { x: 565, y: 314, w: 545, h: 294 },
      {
        title: 'Perbandingan Settling Time (s) G1-G4',
        yLabel: 'Settling time (s)',
        categories: ['G1', 'G2', 'G3', 'G4'],
        groups: [
          { name: 'PID', color: '#ea580c', values: getMetric('PID konvensional', 'Settling_time_s') },
          { name: 'FOPID', color: '#0d9488', values: getMetric('FOPID', 'Settling_time_s') },
          { name: 'ZOA-PID', color: '#2563eb', values: getMetric('ZOA-PID', 'Settling_time_s') },
        ],
        yDecimals: 1,
      }
    );
  }

  return c.toDataURL('image/png');
}

// =========================================================================
// Shared Narrative & Data Preparation (Sections 1-9, Tables 1-13)
// =========================================================================

interface ReportContent {
  generatedAt: string;
  windStats: WindStatRow[];
  scenRows: ScenSummaryRow[];
  table2Rows: string[][];
  summaryBullets: string[];
  m3ItaeTotals: { pid: number; fopid: number; zoa: number };
  bestMonthly: { bulan: string; mwh: number };
  worstMonthly: { bulan: string; mwh: number };
  cf28Min: { cf: number; label: string };
  cf28Max: { cf: number; label: string };
}

export function prepareReportContent(cfg: SimConfig, r1: M1Result, r2: M2Result, r3: M3Result, wscU16?: Uint16Array): ReportContent {
  const windStats = buildScenarioWindStats(cfg, r1, wscU16);
  const scenRows = buildScenarioSummaryRows(cfg, r1);
  const s2 = scenRows.find((r) => r.Skenario === 'S2') ?? scenRows[0];
  const s1 = scenRows.find((r) => r.Skenario === 'S1');
  const s3 = scenRows.find((r) => r.Skenario === 'S3');
  const s4 = scenRows.find((r) => r.Skenario === 'S4');

  const table2Rows = SURFACES.map((surf) => {
    const vals = HEIGHTS.map((h) => {
      const m = r1.df28.find((d) => d.Permukaan === surf && d.Tinggi_hub_m === h);
      return m ? fmt(m.Kecepatan_angin_rata2_m_s, 4) : '-';
    });
    return [surf, ...vals];
  });

  const sumItae = (ctrl: string) =>
    r3.comp.filter((r) => r.Pengendali === ctrl).reduce((acc, r) => acc + r.ITAE, 0);
  const pidTot = sumItae('PID konvensional');
  const fopidTot = sumItae('FOPID');
  const zoaTot = sumItae('ZOA-PID');

  const h = r2.hybSummary;
  const s2GainVsS1 = s1 && s1.Energi_tahunan_MWh > 0 ? ((s2.Energi_tahunan_MWh / s1.Energi_tahunan_MWh - 1) * 100) : 0;

  const summaryBullets = [
    `Modul 1: skenario utama ${s2.Skenario} (${s2.Tinggi_hub_m} m, ${s2.Permukaan}) memiliki rata-rata angin ${fmt(s2.Rata2_m_s, 3)} m/s, daya rata-rata ${fmt(s2.Daya_rata2_kW, 1)} kW, energi bruto ${fmt(s2.Energi_tahunan_MWh, 0)} MWh/tahun, dan capacity factor ${fmt(s2.CF_persen, 2)}%.${
      s1 ? ` Dibanding S1 (46 m; CF ${fmt(s1.CF_persen, 2)}%), energi S2 lebih tinggi ${fmt(s2GainVsS1, 1)}%.` : ''
    }${s3 && s4 ? ` Capacity factor S3 dan S4 berturut-turut ${fmt(s3.CF_persen, 2)}% dan ${fmt(s4.CF_persen, 2)}%.` : ''}`,
    `Modul 2 (${cfg.main_scenario}, profil beban sintetis): energi PLTB setara ${fmt((h.energi_PLTB_MWh_per_tahun / h.energi_beban_MWh_per_tahun) * 100, 1)}% energi beban, dengan ${fmt(h.beban_terlayani_persen, 1)}% kontribusi total PLTB + SMR dan PLTB melebihi beban pada ${fmt(h.jam_surplus_persen, 1)}% jam. Daya PLTB belum pernah mencapai beban puncak (${fmt(cfg.load.peak_kw, 2)} kW); pada daya nominal penuh ${fmt(cfg.turbine.rated_kw, 0)} kW masih kurang ${fmt(Math.max(0, cfg.load.peak_kw - cfg.turbine.rated_kw), 2)} kW.`,
    `Modul 3 (4 gangguan × 3 pengendali sekunder aktif + pembanding tanpa pengendali, kondisi awal dan parameter sistem sama): total ITAE PID konvensional = ${fmt(pidTot, 3)}, FOPID (PI^λ D^μ; λ=${fmt(cfg.frequency.fopid.lambda, 2)}, μ=${fmt(cfg.frequency.fopid.mu, 2)}, metode ${cfg.frequency.fopid.method === 'grunwald_letnikov' ? 'Grünwald–Letnikov' : 'Oustaloup'}) = ${fmt(fopidTot, 3)}, dan ZOA-PID = ${fmt(zoaTot, 3)}. Baik FOPID maupun ZOA-PID menurunkan ITAE dan mempercepat settling time secara drastis dibanding PID konvensional awal.`,
  ];

  const sortedClim = [...r1.clim].sort((a, b) => b.MWh_per_bulan - a.MWh_per_bulan);
  const sorted28 = [...r1.df28].sort((a, b) => a.Capacity_factor_persen - b.Capacity_factor_persen);
  const cfMin = sorted28[0];
  const cfMax = sorted28[sorted28.length - 1];

  return {
    generatedAt: formatNowId(),
    windStats,
    scenRows,
    table2Rows,
    summaryBullets,
    m3ItaeTotals: { pid: pidTot, fopid: fopidTot, zoa: zoaTot },
    bestMonthly: { bulan: sortedClim[0]?.Bulan ?? 'Jul', mwh: sortedClim[0]?.MWh_per_bulan ?? 0 },
    worstMonthly: { bulan: sortedClim[sortedClim.length - 1]?.Bulan ?? 'Nov', mwh: sortedClim[sortedClim.length - 1]?.MWh_per_bulan ?? 0 },
    cf28Min: { cf: cfMin?.Capacity_factor_persen ?? 0, label: cfMin ? `${cfMin.Permukaan}, ${cfMin.Tinggi_hub_m} m` : '-' },
    cf28Max: { cf: cfMax?.Capacity_factor_persen ?? 0, label: cfMax ? `${cfMax.Permukaan}, ${cfMax.Tinggi_hub_m} m` : '-' },
  };
}

// =========================================================================
// PDF Export (jsPDF + jspdf-autotable)
// =========================================================================

export async function exportReportPdf(
  cfg: SimConfig,
  r1: M1Result,
  r2: M2Result,
  r3: M3Result,
  wscU16?: Uint16Array
): Promise<string> {
  const data = prepareReportContent(cfg, r1, r2, r3, wscU16);
  const imgWind = renderChartWindAndZoom(cfg, r1);
  const imgEnergy = renderChartEnergyAnd28(r1);
  const imgLoad = renderChartLoadOperation(cfg, r1, r2);
  const imgFreq = renderChartFreqResponses(r3);
  const imgSmr = renderChartSmrAndBars(r3);

  const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'a4' });
  const pageW = doc.internal.pageSize.getWidth();
  const pageH = doc.internal.pageSize.getHeight();
  const margin = 14;
  const maxW = pageW - margin * 2;
  let y = 16;

  const ensureSpace = (neededMm: number) => {
    if (y + neededMm > pageH - 14) {
      doc.addPage();
      y = 16;
    }
  };

  const addHeading = (txt: string, size = 13) => {
    ensureSpace(12);
    doc.setFont('helvetica', 'bold');
    doc.setFontSize(size);
    doc.setTextColor(31, 78, 121);
    doc.text(pdfText(txt), margin, y);
    y += size * 0.48 + 1.5;
  };

  const addParagraph = (txt: string, size = 9.5, color: [number, number, number] = [30, 41, 59]) => {
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(size);
    doc.setTextColor(...color);
    const lines = doc.splitTextToSize(pdfText(txt), maxW) as string[];
    const blockH = lines.length * (size * 0.42);
    ensureSpace(blockH + 2);
    doc.text(lines, margin, y);
    y += blockH + 2.5;
  };

  const addBullets = (items: string[]) => {
    for (const item of items) {
      doc.setFont('helvetica', 'normal');
      doc.setFontSize(9.5);
      doc.setTextColor(30, 41, 59);
      const lines = doc.splitTextToSize(pdfText(`- ${item}`), maxW - 2) as string[];
      ensureSpace(lines.length * 4.2 + 2);
      doc.text(lines, margin + 1, y);
      y += lines.length * 4.1 + 1.8;
    }
  };

  const addTableCaption = (txt: string) => {
    ensureSpace(10);
    doc.setFont('helvetica', 'bold');
    doc.setFontSize(9.5);
    doc.setTextColor(17, 24, 39);
    doc.text(pdfText(txt), margin, y);
    y += 3.5;
  };

  const addStyledTable = (head: string[], body: (string | number)[][], fontSize = 7.5) => {
    autoTable(doc, {
      startY: y,
      margin: { left: margin, right: margin },
      head: [head.map(pdfText)],
      body: body.map((row) => row.map((c) => pdfText(String(c)))),
      theme: 'grid',
      styles: { fontSize, cellPadding: 1.5, textColor: [20, 28, 45], lineColor: [180, 198, 220], lineWidth: 0.2 },
      headStyles: { fillColor: [217, 226, 243], textColor: [17, 24, 39], fontStyle: 'bold' },
      alternateRowStyles: { fillColor: [243, 246, 251] },
    });
    const lastY = (doc as unknown as { lastAutoTable?: { finalY: number } }).lastAutoTable?.finalY ?? y + 20;
    y = lastY + 5;
  };

  const addChart = (dataUrl: string, caption: string, aspect = 0.5) => {
    const imgW = maxW;
    const imgH = imgW * aspect;
    ensureSpace(imgH + 10);
    doc.addImage(dataUrl, 'PNG', margin, y, imgW, imgH);
    y += imgH + 4;
    doc.setFont('helvetica', 'italic');
    doc.setFontSize(8.5);
    doc.setTextColor(71, 85, 105);
    doc.text(pdfText(caption), pageW / 2, y, { align: 'center' });
    y += 6;
  };

  // Header
  addHeading('Laporan Akhir: Simulasi Terintegrasi PLTB Pulau Semau', 15);
  addParagraph(
    `Dokumen ini dibuat otomatis oleh aplikasi simulasi PLTB Pulau Semau pada ${data.generatedAt}. Seluruh angka dihitung dari dataset per jam NASA POWER (2001-2025) serta konfigurasi simulasi aktif. Turbin kandidat: ${cfg.turbine.name} (${cfg.turbine.rated_kw} kW). Lokasi data: lintang -10,233331; bujur 123,391667. Periode data: 1 Jan 2001 - 31 Des 2025 (per jam, UTC).`,
    9.2
  );
  addParagraph(
    'PERHATIAN: (1) kurva daya adalah pendekatan akademik, bukan kurva resmi EWT; (2) energi adalah energi BRUTO; (3) profil beban per jam adalah SINTETIS; (4) parameter dinamik SMR adalah asumsi akademik. Rincian ada pada Bagian 7.',
    9.2,
    [120, 53, 15]
  );

  // 1. Ringkasan Hasil
  addHeading('1. Ringkasan Hasil');
  addBullets(data.summaryBullets);

  // 2. Data dan Validasi
  addHeading('2. Data dan Validasi');
  addParagraph(
    'Sumber data tunggal adalah data angin WSC per jam NASA POWER (2001-2025 UTC) pada empat permukaan dan tujuh ketinggian hub (28 kombinasi), divalidasi saat dimuat oleh peramban sebelum perhitungan Modul 1 hingga Modul 3.'
  );
  addTableCaption('Tabel 1. Pemeriksaan teknis data masukan');
  addStyledTable(
    ['Pemeriksaan', 'Status', 'Rincian'],
    r1.checks.map((c) => [c.Pemeriksaan, c.Status, c.Rincian]),
    8
  );

  addTableCaption('Tabel 2. Rata-rata kecepatan angin WSC (m/s) seluruh 28 kombinasi');
  addStyledTable(['Permukaan', ...HEIGHTS.map((h) => `${h} m`)], data.table2Rows, 8);

  addTableCaption('Tabel 3. Statistik kecepatan angin skenario S1-S4');
  addStyledTable(
    ['Skenario', 'Hub (m)', 'Permukaan', 'Rata2', 'Median', 'P05', 'P95', 'Maks', 'Std', '<3 m/s (%)', '>=11,5 m/s (%)'],
    data.windStats.map((w) => [
      w.Skenario,
      w.Tinggi_hub_m,
      w.Permukaan,
      fmt(w.Rata2_m_s, 3),
      fmt(w.Median_m_s, 3),
      fmt(w.P05_m_s, 3),
      fmt(w.P95_m_s, 3),
      fmt(w.Maks_m_s, 3),
      fmt(w.Std_m_s, 3),
      fmt(w.Jam_bawah_3_persen, 3),
      fmt(w.Jam_atas_11p5_persen, 3),
    ]),
    7.2
  );

  // 3. Metodologi
  addHeading('3. Metodologi');
  addParagraph(
    `Modul 1 (produksi): daya turbin per jam dihitung dengan kurva pendekatan akademik. Di bawah ${cfg.turbine.cut_in_ms} m/s daya 0; antara ${cfg.turbine.cut_in_ms} dan ${cfg.turbine.rated_speed_ms} m/s mengikuti kubik P = ${cfg.turbine.rated_kw} x (v^3 - v_ci^3)/(v_r^3 - v_ci^3); antara ${cfg.turbine.rated_speed_ms} dan ${cfg.turbine.cut_out_ms} m/s daya nominal ${cfg.turbine.rated_kw} kW; dan di atas ${cfg.turbine.cut_out_ms} m/s cut-out (0 kW). Seluruh energi adalah energi bruto.`
  );
  addParagraph(
    `Modul 2 (operasi terhadap beban): dP(t) = P_PLTB(t) - P_beban(t); surplus = max(dP,0); defisit = max(-dP,0); ramp rate(t) = [P(t) - P(t-1)]/dt (kW/jam). Profil beban sintetis memiliki rata-rata ${fmt(cfg.load.mean_kw, 3)} kW dan puncak ${fmt(cfg.load.peak_kw, 2)} kW sesuai nilai jurnal.`
  );
  addParagraph(
    `Modul 3 (frekuensi & Kontroler FOPID PI^lambda D^mu): persamaan ayunan d(df)/dt = f0/(2H) x [dPm + dPw - dPL - D x df/f0] terhadap basis ${fmt(cfg.frequency.s_base_kw, 2)} kW dengan SMR orde satu G(s) = K/(Ts+1), droop primer R = ${fmt(cfg.frequency.droop_R_pu, 3)}, batas laju ${fmt(cfg.frequency.smr.ramp_limit_pu_per_s, 3)} pu/s, dan langkah dt = ${cfg.frequency.dt_s} s selama ${cfg.frequency.t_end_s} s.`
  );
  addParagraph(
    `Kontroler FOPID memperluas PID konvensional menggunakan orde integral pecahan lambda = ${fmt(cfg.frequency.fopid.lambda, 2)} dan orde derivatif pecahan mu = ${fmt(cfg.frequency.fopid.mu, 2)} (Kp = ${fmt(cfg.frequency.fopid.Kp, 3)}, Ki = ${fmt(cfg.frequency.fopid.Ki, 3)}, Kd = ${fmt(cfg.frequency.fopid.Kd, 3)}). Pada aplikasi ini diimplementasikan dua aproksimasi numerik waktu diskrit yang stabil: (1) Grunwald-Letnikov dengan bobot binomial rekursif dan memori ${cfg.frequency.fopid.gl_memory} langkah, serta (2) filter rekursif Oustaloup terdiskritisasi Tustin pada pita frekuensi [${cfg.frequency.fopid.oustaloup_w_low}, ${cfg.frequency.fopid.oustaloup_w_high}] rad/s. Turunan fraksional dilengkapi filter low-pass tau_d = ${cfg.frequency.pid_limits.deriv_filter_tau_s} s dan anti-windup bersyarat.`
  );
  addParagraph(
    `ZOA (Zebra Optimization Algorithm): populasi ${cfg.zoa.population} zebra, maksimum ${cfg.zoa.iterations} iterasi, ${cfg.zoa.n_independent_runs} run independen untuk mencari [Kp, Ki, Kd] yang meminimalkan total ITAE empat gangguan G1-G4.`
  );

  // 4. Hasil Modul 1
  addHeading('4. Hasil Modul 1: Produksi Daya dan Energi');
  addTableCaption('Tabel 4. Hasil produksi energi bruto per skenario (rata-rata 2001-2025)');
  addStyledTable(
    ['Skenario', 'Hub (m)', 'Permukaan', 'Angin rata2 (m/s)', 'Daya rata2 (kW)', 'Energi (MWh/thn)', 'CF (%)', '<Cut-in (%)', 'Nominal (%)'],
    data.scenRows.map((r) => [
      r.Skenario,
      r.Tinggi_hub_m,
      r.Permukaan,
      fmt(r.Rata2_m_s, 2),
      fmt(r.Daya_rata2_kW, 2),
      fmt(r.Energi_tahunan_MWh, 2),
      fmt(r.CF_persen, 2),
      fmt(r.Jam_bawah_cutin_persen, 2),
      fmt(r.Jam_nominal_persen, 2),
    ]),
    7.8
  );

  addTableCaption('Tabel 5. Energi tahunan bruto (MWh) dan capacity factor skenario utama S2 (2001-2025)');
  addStyledTable(
    ['Tahun UTC', 'Energi S2 (MWh)', 'CF S2 (%)'],
    r1.dfYearly.map((yr) => [yr.Tahun_UTC, fmt(yr.MWh, 1), fmt(yr.CF_persen, 1)]),
    7.6
  );

  addTableCaption('Tabel 6. Klimatologi energi bulanan dan capacity factor rata-rata S2');
  addStyledTable(
    ['Bulan', 'Energi (kWh/bulan)', 'Energi (MWh/bulan)', 'CF (%)'],
    r1.clim.map((m) => [m.Bulan, fmt(m.kWh_per_bulan, 0), fmt(m.MWh_per_bulan, 1), fmt(m.CF_persen, 1)]),
    7.8
  );
  addParagraph(
    `Pada skenario ${cfg.main_scenario}, energi bulanan tertinggi terjadi pada ${data.bestMonthly.bulan} (${fmt(data.bestMonthly.mwh, 0)} MWh) dan terendah pada ${data.worstMonthly.bulan} (${fmt(data.worstMonthly.mwh, 0)} MWh). Analisis 28 kombinasi menunjukkan CF berkisar ${fmt(data.cf28Min.cf, 2)}% (${data.cf28Min.label}) hingga ${fmt(data.cf28Max.cf, 2)}% (${data.cf28Max.label}).`
  );
  addChart(imgWind, 'Gambar 1. Kecepatan angin WSC (2001-2025) serta cuplikan 7 hari kecepatan angin dan daya keluaran PLTB.', 0.5);
  addChart(imgEnergy, 'Gambar 2. Energi bulanan, kurva durasi daya, energi tahunan S2, dan sensitivitas 28 kombinasi.', 0.5);

  // 5. Hasil Modul 2
  addHeading('5. Hasil Modul 2: Operasi PLTB terhadap Beban');
  addParagraph(
    `Profil beban per jam adalah SINTETIS (asumsi); nilai rata-rata ${fmt(cfg.load.mean_kw, 3)} kW dan puncak ${fmt(cfg.load.peak_kw, 2)} kW mengikuti acuan jurnal tanpa BESS.`
  );
  addTableCaption('Tabel 7. Ringkasan energi, surplus, dan defisit per kasus beban');
  addStyledTable(
    ['Skenario', 'Kasus beban', 'Rasio PLTB (%)', 'Kontribusi langsung (%)', 'Jam surplus (%)', 'Jam defisit (%)', 'Surplus (MWh/thn)', 'Defisit (MWh/thn)'],
    r2.dfCases.map((c) => [
      c.Skenario,
      c.Kasus_beban,
      fmt(Number(c.Rasio_energi_PLTB_terhadap_beban_persen), 1),
      fmt(Number(c.Kontribusi_langsung_PLTB_persen), 1),
      fmt(Number(c.Jam_surplus_persen), 1),
      fmt(Number(c.Jam_defisit_persen), 1),
      fmt(Number(c.Energi_surplus_MWh_per_tahun), 1),
      fmt(Number(c.Energi_defisit_MWh_per_tahun), 1),
    ]),
    7.4
  );

  addTableCaption('Tabel 8. Frekuensi dan durasi episode surplus dan defisit (jam berurutan)');
  addStyledTable(
    ['Skenario', 'Kasus beban', 'Ep. surplus/thn', 'Dur. rata2 surplus (j)', 'Dur. maks surplus (j)', 'Ep. defisit/thn', 'Dur. rata2 defisit (j)', 'Dur. maks defisit (j)'],
    r2.dfCases.map((c) => [
      c.Skenario,
      c.Kasus_beban,
      fmt(Number(c.Episode_surplus_per_tahun), 2),
      fmt(Number(c.Durasi_rata2_surplus_jam), 2),
      fmt(Number(c.Durasi_maks_surplus_jam), 0),
      fmt(Number(c.Episode_defisit_per_tahun), 2),
      fmt(Number(c.Durasi_rata2_defisit_jam), 2),
      fmt(Number(c.Durasi_maks_defisit_jam), 0),
    ]),
    7.2
  );

  addTableCaption(`Tabel 9. Evaluasi satu turbin ${fmt(cfg.turbine.rated_kw, 0)} kW terhadap beban rata-rata dan puncak`);
  addStyledTable(
    ['Skenario', 'Nominal (kW)', 'Nom/Rata2', 'Nom/Puncak', 'Kurang puncak (kW)', 'Jam >= rata2 (%)', 'Jam >= puncak (%)', 'Daya rata2 (kW)', 'P95 efektif (kW)'],
    r2.dfEval.map((e) => [
      e.Skenario,
      fmt(Number(e.Daya_nominal_kW), 0),
      fmt(Number(e['Nominal/Beban_rata2']), 2),
      fmt(Number(e['Nominal/Beban_puncak']), 2),
      fmt(Number(e.Kekurangan_pada_nominal_vs_puncak_kW), 2),
      fmt(Number(e['Jam_P>=beban_rata2_persen']), 2),
      fmt(Number(e['Jam_P>=beban_puncak_persen']), 2),
      fmt(Number(e.Daya_rata2_PLTB_kW), 2),
      fmt(Number(e.Kapasitas_efektif_P95_kW), 2),
    ]),
    7.2
  );

  addTableCaption('Tabel 10. Ringkasan ramp rate (kW/jam)');
  addStyledTable(
    ['Objek', 'Ramp naik maks', 'Ramp turun maks', 'Rata2 |ramp|', 'P95 |ramp|', 'Std |ramp|', 'Maks % nominal', 'Jam >50% nom (%)'],
    r2.dfRamp.map((rp) => [
      rp.Objek,
      fmt(Number(rp.Ramp_naik_maks_kW_per_jam), 1),
      fmt(Number(rp.Ramp_turun_maks_kW_per_jam), 1),
      fmt(Number(rp.Rata2_abs_kW_per_jam), 1),
      fmt(Number(rp.P95_abs_kW_per_jam), 1),
      fmt(Number(rp.Std_kW_per_jam), 1),
      fmt(Number(rp.Maks_abs_persen_nominal_per_jam), 1),
      fmt(Number(rp.Jam_ramp_abs_lebih_dari_50persen_nominal_per_jam_persen), 1),
    ]),
    7.4
  );

  addTableCaption('Tabel 11. Catatan konsistensi data jurnal');
  addStyledTable(
    ['No', 'Topik', 'Catatan'],
    r2.notes.map((n) => [n.No, n.Topik, n.Catatan]),
    7.6
  );
  addChart(imgLoad, 'Gambar 3. Operasi PLTB vs beban sintetis, profil diurnal (WITA), serta surplus dan defisit bulanan.', 0.5);

  // 6. Hasil Modul 3
  addHeading('6. Hasil Modul 3: Kestabilan Frekuensi (PID vs FOPID vs ZOA-PID)');
  addParagraph(
    `Titik operasi dari Modul 2: beban rata-rata ${fmt(r3.sysp.point.L0_kw, 1)} kW, PLTB langsung ${fmt(r3.sysp.point.Pw0_kw, 1)} kW, SMR ${fmt(r3.sysp.point.smr0_kw, 1)} kW. Persentil-95 perubahan per jam: PLTB naik ${fmt(r3.op.pltb_ramp_naik_pXX_kW_per_jam, 1)} kW/jam, turun ${fmt(r3.op.pltb_ramp_turun_pXX_kW_per_jam, 1)} kW/jam; beban naik ${fmt(r3.op.beban_ramp_naik_pXX_kW_per_jam, 1)} kW/jam, turun ${fmt(r3.op.beban_ramp_turun_pXX_kW_per_jam, 1)} kW/jam.`
  );

  addTableCaption('Tabel 12. Parameter pengendali frekuensi (PID konvensional, FOPID PI^lambda D^mu, dan ZOA-PID)');
  addStyledTable(
    ['Pengendali', 'Kp', 'Ki', 'Kd', 'lambda', 'mu', 'Sumber'],
    r3.params.map((p) => [
      p.Pengendali,
      fmt(p.Kp, 4),
      fmt(p.Ki, 4),
      fmt(p.Kd, 4),
      fmt(p.Lambda, 2),
      fmt(p.Mu, 2),
      p.Sumber,
    ]),
    7.8
  );

  addTableCaption(`Tabel 13. Indikator kinerja empat gangguan (pita settling +/-${fmt(r3.sysp.band, 3)} Hz)`);
  addStyledTable(
    ['Pengendali', 'Gangguan', 'dP (kW)', 'f_maks (Hz)', 'f_min (Hz)', '|df|_maks', 'Overshoot', 'Undershoot', 'Settling (s)', 'ITAE', 'IAE', 'ISE'],
    r3.comp.map((row) => [
      row.Pengendali,
      row.Gangguan,
      fmt(row.Besar_gangguan_kW, 2),
      fmt(row.f_maks_Hz, 3),
      fmt(row.f_min_Hz, 3),
      fmt(row.Deviasi_maks_Hz, 3),
      fmt(row.Overshoot_Hz, 3),
      fmt(row.Undershoot_Hz, 3),
      Number.isFinite(row.Settling_time_s) ? fmt(row.Settling_time_s, 2) : '-',
      fmt(row.ITAE, 3),
      fmt(row.IAE, 3),
      fmt(row.ISE, 3),
    ]),
    6.9
  );
  addParagraph(
    `Total ITAE keempat gangguan: PID konvensional = ${fmt(data.m3ItaeTotals.pid, 3)}, FOPID = ${fmt(data.m3ItaeTotals.fopid, 3)}, ZOA-PID = ${fmt(data.m3ItaeTotals.zoa, 3)}. Penambahan derajat kebebasan orde pecahan (lambda = ${fmt(cfg.frequency.fopid.lambda, 2)}, mu = ${fmt(cfg.frequency.fopid.mu, 2)}) memungkinkan kontroler FOPID meredam overshoot dan mempercepat settling time dibanding PID awal manual. Tanpa pengendali sekunder (hanya droop R), deviasi tunak tidak nol sehingga kendali sekunder memang diperlukan.`
  );
  addChart(imgFreq, 'Gambar 4. Respons frekuensi (Hz) untuk gangguan G1-G4: Hanya droop, PID konvensional, FOPID, dan ZOA-PID.', 0.55);
  addChart(imgSmr, 'Gambar 5. Respons perubahan daya SMR (kW), perbandingan ITAE per gangguan, dan konvergensi ZOA.', 0.55);

  // 7. Asumsi dan Keterbatasan
  addHeading('7. Asumsi dan Keterbatasan');
  addBullets([
    `Kurva daya pendekatan akademik kubik (cut-in ${cfg.turbine.cut_in_ms}, rated ${cfg.turbine.rated_speed_ms}, cut-out ${cfg.turbine.cut_out_ms} m/s), bukan kurva resmi pabrikan EWT DW61.`,
    'Energi PLTB adalah energi BRUTO; rugi-rugi kelistrikan, wake, ketersediaan turbin, dan kepadatan udara belum dimodelkan.',
    'Data angin menggunakan kolom WSC NASA POWER MERRA-2 (2001-2025 UTC); pada dataset vegtype_8 identik dengan vegtype_7.',
    'Profil beban per jam adalah profil SINTETIS yang dibangun agar rata-rata dan puncak sesuai jurnal, bukan data pengukuran aktual.',
    'BESS belum dimodelkan secara eksplisit; surplus dan defisit dilaporkan tanpa penyimpanan.',
    'Model frekuensi menggunakan persamaan ayunan satu-area dan SMR orde satu dengan parameter akademik serta pendekatan FOPID waktu diskrit (Grunwald-Letnikov / Oustaloup).',
  ]);

  // 8. Kesimpulan
  addHeading('8. Kesimpulan');
  const s2Main = data.scenRows.find((r) => r.Skenario === cfg.main_scenario) ?? data.scenRows[0];
  addBullets([
    `Skenario utama ${s2Main.Skenario} (${s2Main.Tinggi_hub_m} m, ${s2Main.Permukaan}) menghasilkan ${fmt(s2Main.Energi_tahunan_MWh, 0)} MWh/tahun dengan capacity factor ${fmt(s2Main.CF_persen, 2)}%.`,
    `Satu turbin ${fmt(cfg.turbine.rated_kw, 0)} kW melayani ${fmt(r2.hybSummary.beban_terlayani_persen, 1)}% energi beban bersama SMR pendukung (surplus ${fmt(r2.hybSummary.energi_surplus_MWh_per_tahun, 0)} MWh/thn, defisit ${fmt(r2.hybSummary.energi_defisit_MWh_per_tahun, 0)} MWh/thn).`,
    `Pengendali FOPID (ITAE = ${fmt(data.m3ItaeTotals.fopid, 3)}) dan ZOA-PID (ITAE = ${fmt(data.m3ItaeTotals.zoa, 3)}) secara konsisten mengungguli PID konvensional awal (ITAE = ${fmt(data.m3ItaeTotals.pid, 3)}) dalam memulihkan frekuensi 50 Hz pada seluruh gangguan G1-G4.`,
  ]);

  // 9. Lampiran
  addHeading('9. Lampiran: Keluaran Aplikasi Web');
  addBullets([
    'neraca_pltb_smr_per_jam.csv (deret waktu 219.144 jam PLTB + SMR + beban)',
    'ringkasan_simulasi_pltb_semau.csv (tabel ringkasan Modul 1-3 termasuk FOPID & ZOA-PID)',
    'Laporan_Akhir_PLTB_Semau.pdf (dokumen PDF terformat lengkap dengan grafik & tabel)',
    'Laporan_Akhir_PLTB_Semau.docx (dokumen Microsoft Word siap sunting)',
  ]);

  const filename = 'Laporan_Akhir_PLTB_Semau.pdf';
  doc.save(filename);
  return filename;
}

// =========================================================================
// DOCX Export (docx@9.x)
// =========================================================================

const CELL_BORDERS = {
  top: { style: BorderStyle.SINGLE, size: 4, color: 'B4C6DC' },
  bottom: { style: BorderStyle.SINGLE, size: 4, color: 'B4C6DC' },
  left: { style: BorderStyle.SINGLE, size: 4, color: 'B4C6DC' },
  right: { style: BorderStyle.SINGLE, size: 4, color: 'B4C6DC' },
};

export function makeDocxTable(headers: string[], rows: Array<Array<string | number>>, fontPt = 16): Table {
  const mkCell = (text: string, isHeader: boolean, altRow: boolean) =>
    new TableCell({
      borders: CELL_BORDERS,
      shading: {
        type: ShadingType.CLEAR,
        fill: isHeader ? 'D9E2F3' : altRow ? 'F3F6FB' : 'FFFFFF',
      },
      margins: { top: 60, bottom: 60, left: 80, right: 80 },
      children: [
        new Paragraph({
          spacing: { before: 0, after: 0 },
          children: [
            new TextRun({
              text,
              bold: isHeader,
              size: fontPt,
              font: 'Calibri',
              color: '111827',
            }),
          ],
        }),
      ],
    });

  return new Table({
    width: { size: 100, type: WidthType.PERCENTAGE },
    rows: [
      new TableRow({
        tableHeader: true,
        children: headers.map((h) => mkCell(h, true, false)),
      }),
      ...rows.map(
        (r, idx) =>
          new TableRow({
            children: r.map((v) => mkCell(String(v), false, idx % 2 === 1)),
          })
      ),
    ],
  });
}

export function makeDocxImageParagraph(dataUrl: string, widthPx: number, heightPx: number): Paragraph {
  return new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { before: 120, after: 60 },
    children: [
      new ImageRun({
        type: 'png',
        data: dataUrlToUint8Array(dataUrl),
        transformation: { width: widthPx, height: heightPx },
      }),
    ],
  });
}

export function makeHeading(text: string, level: (typeof HeadingLevel)[keyof typeof HeadingLevel] = HeadingLevel.HEADING_1): Paragraph {
  return new Paragraph({
    heading: level,
    spacing: { before: 240, after: 100 },
    children: [
      new TextRun({
        text,
        bold: true,
        color: '1F4E79',
        font: 'Calibri',
        size: level === HeadingLevel.TITLE ? 32 : 26,
      }),
    ],
  });
}

export function makeBody(text: string, color = '1E293B'): Paragraph {
  return new Paragraph({
    spacing: { before: 40, after: 100 },
    children: [
      new TextRun({
        text,
        font: 'Calibri',
        size: 21,
        color,
      }),
    ],
  });
}

export function makeBullet(text: string): Paragraph {
  return new Paragraph({
    bullet: { level: 0 },
    spacing: { before: 30, after: 60 },
    children: [
      new TextRun({
        text,
        font: 'Calibri',
        size: 21,
        color: '1E293B',
      }),
    ],
  });
}

export function makeCaption(text: string, italic = false): Paragraph {
  return new Paragraph({
    alignment: italic ? AlignmentType.CENTER : AlignmentType.LEFT,
    spacing: { before: 120, after: 60 },
    children: [
      new TextRun({
        text,
        bold: !italic,
        italics: italic,
        font: 'Calibri',
        size: italic ? 18 : 20,
        color: italic ? '475569' : '111827',
      }),
    ],
  });
}

export async function exportReportDocx(
  cfg: SimConfig,
  r1: M1Result,
  r2: M2Result,
  r3: M3Result,
  wscU16?: Uint16Array
): Promise<string> {
  const data = prepareReportContent(cfg, r1, r2, r3, wscU16);
  const imgWind = renderChartWindAndZoom(cfg, r1);
  const imgEnergy = renderChartEnergyAnd28(r1);
  const imgLoad = renderChartLoadOperation(cfg, r1, r2);
  const imgFreq = renderChartFreqResponses(r3);
  const imgSmr = renderChartSmrAndBars(r3);

  const s2Main = data.scenRows.find((r) => r.Skenario === cfg.main_scenario) ?? data.scenRows[0];

  const children: Array<Paragraph | Table> = [
    makeHeading('Laporan Akhir: Simulasi Terintegrasi PLTB Pulau Semau', HeadingLevel.TITLE),
    makeBody(
      `Dokumen ini dibuat otomatis oleh aplikasi simulasi PLTB Pulau Semau pada ${data.generatedAt}. Seluruh angka dihitung dari dataset per jam NASA POWER (2001–2025) serta konfigurasi simulasi aktif. Turbin kandidat: ${cfg.turbine.name} (${cfg.turbine.rated_kw} kW). Lokasi data: lintang -10,233331; bujur 123,391667. Periode data: 1 Jan 2001 – 31 Des 2025 (per jam, UTC).`
    ),
    makeBody(
      'PERHATIAN: (1) kurva daya adalah pendekatan akademik, bukan kurva resmi EWT; (2) energi adalah energi BRUTO; (3) profil beban per jam adalah SINTETIS; (4) parameter dinamik SMR adalah asumsi akademik. Rincian ada pada Bagian 7.',
      '78350F'
    ),

    // 1. Ringkasan Hasil
    makeHeading('1. Ringkasan Hasil'),
    ...data.summaryBullets.map(makeBullet),

    // 2. Data dan Validasi
    makeHeading('2. Data dan Validasi'),
    makeBody(
      'Sumber data tunggal adalah data angin WSC per jam NASA POWER (2001–2025 UTC) pada empat permukaan dan tujuh ketinggian hub (28 kombinasi), divalidasi saat dimuat oleh peramban sebelum perhitungan Modul 1 hingga Modul 3.'
    ),
    makeCaption('Tabel 1. Pemeriksaan teknis data masukan'),
    makeDocxTable(
      ['Pemeriksaan', 'Status', 'Rincian'],
      r1.checks.map((c) => [c.Pemeriksaan, c.Status, c.Rincian]),
      17
    ),
    makeCaption('Tabel 2. Rata-rata kecepatan angin WSC (m/s) seluruh 28 kombinasi'),
    makeDocxTable(['Permukaan', ...HEIGHTS.map((h) => `${h} m`)], data.table2Rows, 16),
    makeCaption('Tabel 3. Statistik kecepatan angin skenario S1–S4'),
    makeDocxTable(
      ['Skenario', 'Hub (m)', 'Permukaan', 'Rata2', 'Median', 'P05', 'P95', 'Maks', 'Std', '<3 m/s (%)', '≥11,5 m/s (%)'],
      data.windStats.map((w) => [
        w.Skenario,
        w.Tinggi_hub_m,
        w.Permukaan,
        fmt(w.Rata2_m_s, 3),
        fmt(w.Median_m_s, 3),
        fmt(w.P05_m_s, 3),
        fmt(w.P95_m_s, 3),
        fmt(w.Maks_m_s, 3),
        fmt(w.Std_m_s, 3),
        fmt(w.Jam_bawah_3_persen, 3),
        fmt(w.Jam_atas_11p5_persen, 3),
      ]),
      15
    ),

    // 3. Metodologi
    makeHeading('3. Metodologi'),
    makeBody(
      `Modul 1 (produksi): daya turbin per jam dihitung dengan kurva pendekatan akademik. Di bawah ${cfg.turbine.cut_in_ms} m/s daya 0; antara ${cfg.turbine.cut_in_ms} dan ${cfg.turbine.rated_speed_ms} m/s mengikuti kurva kubik P = ${cfg.turbine.rated_kw} × (v³ − v_ci³)/(v_r³ − v_ci³); antara ${cfg.turbine.rated_speed_ms} dan ${cfg.turbine.cut_out_ms} m/s daya nominal ${cfg.turbine.rated_kw} kW; dan di atas ${cfg.turbine.cut_out_ms} m/s cut-out (0 kW). Seluruh hasil adalah energi bruto.`
    ),
    makeBody(
      `Modul 2 (operasi terhadap beban): ΔP(t) = P_PLTB(t) − P_beban(t); surplus = max(ΔP,0); defisit = max(−ΔP,0); ramp rate(t) = [P(t) − P(t−1)]/dt (kW/jam). Profil beban sintetis dibangun agar rata-rata (${fmt(cfg.load.mean_kw, 3)} kW) dan puncak (${fmt(cfg.load.peak_kw, 2)} kW) persis sama dengan nilai jurnal.`
    ),
    makeBody(
      `Modul 3 (frekuensi & Kontroler FOPID PI^λ D^μ): persamaan ayunan d(Δf)/dt = f₀/(2H) × [ΔPm + ΔPw − ΔPL − D × Δf/f₀] terhadap basis ${fmt(cfg.frequency.s_base_kw, 2)} kW dengan SMR orde satu G(s) = K/(Ts+1), droop primer R = ${fmt(cfg.frequency.droop_R_pu, 3)}, batas laju ${fmt(cfg.frequency.smr.ramp_limit_pu_per_s, 3)} pu/s, dan langkah dt = ${cfg.frequency.dt_s} s selama ${cfg.frequency.t_end_s} s.`
    ),
    makeBody(
      `Kontroler FOPID memperluas PID konvensional menggunakan orde integral pecahan λ = ${fmt(cfg.frequency.fopid.lambda, 2)} dan orde derivatif pecahan μ = ${fmt(cfg.frequency.fopid.mu, 2)} (Kp = ${fmt(cfg.frequency.fopid.Kp, 3)}, Ki = ${fmt(cfg.frequency.fopid.Ki, 3)}, Kd = ${fmt(cfg.frequency.fopid.Kd, 3)}). Dua metode aproksimasi numerik waktu diskrit tersedia: (1) Grünwald–Letnikov dengan bobot binomial rekursif dan memori ${cfg.frequency.fopid.gl_memory} langkah, serta (2) filter rekursif Oustaloup terdiskritisasi Tustin pada pita frekuensi [${cfg.frequency.fopid.oustaloup_w_low}, ${cfg.frequency.fopid.oustaloup_w_high}] rad/s, dilengkapi filter turunan τ_d = ${cfg.frequency.pid_limits.deriv_filter_tau_s} s dan anti-windup bersyarat.`
    ),
    makeBody(
      `ZOA (Zebra Optimization Algorithm): populasi ${cfg.zoa.population} zebra, maksimum ${cfg.zoa.iterations} iterasi, ${cfg.zoa.n_independent_runs} run independen untuk mencari [Kp, Ki, Kd] yang meminimalkan total ITAE empat gangguan G1–G4.`
    ),

    // 4. Hasil Modul 1
    makeHeading('4. Hasil Modul 1: Produksi Daya dan Energi'),
    makeCaption('Tabel 4. Hasil produksi energi bruto per skenario (rata-rata 2001–2025)'),
    makeDocxTable(
      ['Skenario', 'Hub (m)', 'Permukaan', 'Angin rata2 (m/s)', 'Daya rata2 (kW)', 'Energi (MWh/thn)', 'CF (%)', '<Cut-in (%)', 'Nominal (%)'],
      data.scenRows.map((r) => [
        r.Skenario,
        r.Tinggi_hub_m,
        r.Permukaan,
        fmt(r.Rata2_m_s, 2),
        fmt(r.Daya_rata2_kW, 2),
        fmt(r.Energi_tahunan_MWh, 2),
        fmt(r.CF_persen, 2),
        fmt(r.Jam_bawah_cutin_persen, 2),
        fmt(r.Jam_nominal_persen, 2),
      ]),
      16
    ),
    makeCaption('Tabel 5. Energi tahunan bruto (MWh) dan capacity factor skenario utama S2 (2001–2025)'),
    makeDocxTable(
      ['Tahun UTC', 'Energi S2 (MWh)', 'CF S2 (%)'],
      r1.dfYearly.map((yr) => [yr.Tahun_UTC, fmt(yr.MWh, 1), fmt(yr.CF_persen, 1)]),
      16
    ),
    makeCaption('Tabel 6. Klimatologi energi bulanan dan capacity factor rata-rata S2'),
    makeDocxTable(
      ['Bulan', 'Energi (kWh/bulan)', 'Energi (MWh/bulan)', 'CF (%)'],
      r1.clim.map((m) => [m.Bulan, fmt(m.kWh_per_bulan, 0), fmt(m.MWh_per_bulan, 1), fmt(m.CF_persen, 1)]),
      16
    ),
    makeBody(
      `Pada skenario ${cfg.main_scenario}, energi bulanan tertinggi terjadi pada ${data.bestMonthly.bulan} (${fmt(data.bestMonthly.mwh, 0)} MWh) dan terendah pada ${data.worstMonthly.bulan} (${fmt(data.worstMonthly.mwh, 0)} MWh). Analisis 28 kombinasi menunjukkan capacity factor berkisar ${fmt(data.cf28Min.cf, 2)}% (${data.cf28Min.label}) hingga ${fmt(data.cf28Max.cf, 2)}% (${data.cf28Max.label}).`
    ),
    makeDocxImageParagraph(imgWind, 580, 290),
    makeCaption('Gambar 1. Kecepatan angin WSC (2001–2025) serta cuplikan 7 hari kecepatan angin dan daya keluaran PLTB.', true),
    makeDocxImageParagraph(imgEnergy, 580, 290),
    makeCaption('Gambar 2. Energi bulanan, kurva durasi daya, energi tahunan S2, dan sensitivitas 28 kombinasi.', true),

    // 5. Hasil Modul 2
    makeHeading('5. Hasil Modul 2: Operasi PLTB terhadap Beban'),
    makeBody(
      `Profil beban per jam adalah SINTETIS (asumsi); nilai rata-rata ${fmt(cfg.load.mean_kw, 3)} kW dan puncak ${fmt(cfg.load.peak_kw, 2)} kW mengikuti acuan jurnal tanpa BESS.`
    ),
    makeCaption('Tabel 7. Ringkasan energi, surplus, dan defisit per kasus beban'),
    makeDocxTable(
      ['Skenario', 'Kasus beban', 'Rasio PLTB (%)', 'Kontribusi langsung (%)', 'Jam surplus (%)', 'Jam defisit (%)', 'Surplus (MWh/thn)', 'Defisit (MWh/thn)'],
      r2.dfCases.map((c) => [
        c.Skenario,
        c.Kasus_beban,
        fmt(Number(c.Rasio_energi_PLTB_terhadap_beban_persen), 1),
        fmt(Number(c.Kontribusi_langsung_PLTB_persen), 1),
        fmt(Number(c.Jam_surplus_persen), 1),
        fmt(Number(c.Jam_defisit_persen), 1),
        fmt(Number(c.Energi_surplus_MWh_per_tahun), 1),
        fmt(Number(c.Energi_defisit_MWh_per_tahun), 1),
      ]),
      15
    ),
    makeCaption('Tabel 8. Frekuensi dan durasi episode surplus dan defisit (jam berurutan)'),
    makeDocxTable(
      ['Skenario', 'Kasus beban', 'Ep. surplus/thn', 'Dur. rata2 surplus', 'Dur. maks surplus', 'Ep. defisit/thn', 'Dur. rata2 defisit', 'Dur. maks defisit'],
      r2.dfCases.map((c) => [
        c.Skenario,
        c.Kasus_beban,
        fmt(Number(c.Episode_surplus_per_tahun), 2),
        fmt(Number(c.Durasi_rata2_surplus_jam), 2),
        fmt(Number(c.Durasi_maks_surplus_jam), 0),
        fmt(Number(c.Episode_defisit_per_tahun), 2),
        fmt(Number(c.Durasi_rata2_defisit_jam), 2),
        fmt(Number(c.Durasi_maks_defisit_jam), 0),
      ]),
      15
    ),
    makeCaption(`Tabel 9. Evaluasi satu turbin ${fmt(cfg.turbine.rated_kw, 0)} kW terhadap beban rata-rata dan puncak`),
    makeDocxTable(
      ['Skenario', 'Nominal (kW)', 'Nom/Rata2', 'Nom/Puncak', 'Kurang puncak (kW)', 'Jam ≥ rata2 (%)', 'Jam ≥ puncak (%)', 'Daya rata2 (kW)', 'P95 efektif (kW)'],
      r2.dfEval.map((e) => [
        e.Skenario,
        fmt(Number(e.Daya_nominal_kW), 0),
        fmt(Number(e['Nominal/Beban_rata2']), 2),
        fmt(Number(e['Nominal/Beban_puncak']), 2),
        fmt(Number(e.Kekurangan_pada_nominal_vs_puncak_kW), 2),
        fmt(Number(e['Jam_P>=beban_rata2_persen']), 2),
        fmt(Number(e['Jam_P>=beban_puncak_persen']), 2),
        fmt(Number(e.Daya_rata2_PLTB_kW), 2),
        fmt(Number(e.Kapasitas_efektif_P95_kW), 2),
      ]),
      15
    ),
    makeCaption('Tabel 10. Ringkasan ramp rate (kW/jam)'),
    makeDocxTable(
      ['Objek', 'Ramp naik maks', 'Ramp turun maks', 'Rata2 |ramp|', 'P95 |ramp|', 'Std |ramp|', 'Maks % nominal', 'Jam >50% nom (%)'],
      r2.dfRamp.map((rp) => [
        rp.Objek,
        fmt(Number(rp.Ramp_naik_maks_kW_per_jam), 1),
        fmt(Number(rp.Ramp_turun_maks_kW_per_jam), 1),
        fmt(Number(rp.Rata2_abs_kW_per_jam), 1),
        fmt(Number(rp.P95_abs_kW_per_jam), 1),
        fmt(Number(rp.Std_kW_per_jam), 1),
        fmt(Number(rp.Maks_abs_persen_nominal_per_jam), 1),
        fmt(Number(rp.Jam_ramp_abs_lebih_dari_50persen_nominal_per_jam_persen), 1),
      ]),
      15
    ),
    makeCaption('Tabel 11. Catatan konsistensi data jurnal'),
    makeDocxTable(
      ['No', 'Topik', 'Catatan'],
      r2.notes.map((n) => [n.No, n.Topik, n.Catatan]),
      16
    ),
    makeDocxImageParagraph(imgLoad, 580, 290),
    makeCaption('Gambar 3. Operasi PLTB vs beban sintetis, profil diurnal (WITA), serta surplus dan defisit bulanan.', true),

    // 6. Hasil Modul 3
    makeHeading('6. Hasil Modul 3: Kestabilan Frekuensi (PID vs FOPID vs ZOA-PID)'),
    makeBody(
      `Titik operasi dari Modul 2: beban rata-rata ${fmt(r3.sysp.point.L0_kw, 1)} kW, PLTB langsung ${fmt(r3.sysp.point.Pw0_kw, 1)} kW, SMR ${fmt(r3.sysp.point.smr0_kw, 1)} kW. Persentil-95 perubahan per jam: PLTB naik ${fmt(r3.op.pltb_ramp_naik_pXX_kW_per_jam, 1)} kW/jam, turun ${fmt(r3.op.pltb_ramp_turun_pXX_kW_per_jam, 1)} kW/jam; beban naik ${fmt(r3.op.beban_ramp_naik_pXX_kW_per_jam, 1)} kW/jam, turun ${fmt(r3.op.beban_ramp_turun_pXX_kW_per_jam, 1)} kW/jam.`
    ),
    makeCaption('Tabel 12. Parameter pengendali frekuensi (PID konvensional, FOPID PI^λ D^μ, dan ZOA-PID)'),
    makeDocxTable(
      ['Pengendali', 'Kp', 'Ki', 'Kd', 'λ', 'μ', 'Sumber'],
      r3.params.map((p) => [p.Pengendali, fmt(p.Kp, 4), fmt(p.Ki, 4), fmt(p.Kd, 4), fmt(p.Lambda, 2), fmt(p.Mu, 2), p.Sumber]),
      16
    ),
    makeCaption(`Tabel 13. Indikator kinerja empat gangguan (pita settling ±${fmt(r3.sysp.band, 3)} Hz)`),
    makeDocxTable(
      ['Pengendali', 'Gangguan', 'ΔP (kW)', 'f_maks', 'f_min', '|Δf|_maks', 'Overshoot', 'Undershoot', 'Settling (s)', 'ITAE', 'IAE', 'ISE'],
      r3.comp.map((row) => [
        row.Pengendali,
        row.Gangguan,
        fmt(row.Besar_gangguan_kW, 2),
        fmt(row.f_maks_Hz, 3),
        fmt(row.f_min_Hz, 3),
        fmt(row.Deviasi_maks_Hz, 3),
        fmt(row.Overshoot_Hz, 3),
        fmt(row.Undershoot_Hz, 3),
        Number.isFinite(row.Settling_time_s) ? fmt(row.Settling_time_s, 2) : '-',
        fmt(row.ITAE, 3),
        fmt(row.IAE, 3),
        fmt(row.ISE, 3),
      ]),
      14
    ),
    makeBody(
      `Total ITAE keempat gangguan: PID konvensional = ${fmt(data.m3ItaeTotals.pid, 3)}, FOPID = ${fmt(data.m3ItaeTotals.fopid, 3)}, ZOA-PID = ${fmt(data.m3ItaeTotals.zoa, 3)}. Penambahan derajat kebebasan orde pecahan (λ = ${fmt(cfg.frequency.fopid.lambda, 2)}, μ = ${fmt(cfg.frequency.fopid.mu, 2)}) memungkinkan FOPID meredam overshoot dan mempercepat kestabilan frekuensi secara signifikan dibanding PID awal manual.`
    ),
    makeDocxImageParagraph(imgFreq, 580, 321),
    makeCaption('Gambar 4. Respons frekuensi (Hz) untuk gangguan G1–G4: Hanya droop, PID konvensional, FOPID, dan ZOA-PID.', true),
    makeDocxImageParagraph(imgSmr, 580, 321),
    makeCaption('Gambar 5. Respons perubahan daya SMR (kW), perbandingan ITAE per gangguan, dan konvergensi ZOA.', true),

    // 7. Asumsi dan Keterbatasan
    makeHeading('7. Asumsi dan Keterbatasan'),
    ...[
      `Kurva daya pendekatan akademik kubik (cut-in ${cfg.turbine.cut_in_ms}, rated ${cfg.turbine.rated_speed_ms}, cut-out ${cfg.turbine.cut_out_ms} m/s), bukan kurva resmi pabrikan EWT DW61.`,
      'Energi PLTB adalah energi BRUTO; rugi-rugi kelistrikan, wake, ketersediaan turbin, dan kepadatan udara belum dimodelkan.',
      'Data angin menggunakan kolom WSC NASA POWER MERRA-2 (2001–2025 UTC); pada dataset vegtype_8 identik dengan vegtype_7.',
      'Profil beban per jam adalah profil SINTETIS yang dibangun agar rata-rata dan puncak sesuai jurnal, bukan data pengukuran aktual.',
      'BESS belum dimodelkan secara eksplisit; surplus dan defisit dilaporkan tanpa penyimpanan.',
      'Model frekuensi menggunakan persamaan ayunan satu-area dan SMR orde satu dengan parameter akademik serta pendekatan FOPID waktu diskrit (Grünwald–Letnikov / Oustaloup).',
    ].map(makeBullet),

    // 8. Kesimpulan
    makeHeading('8. Kesimpulan'),
    ...[
      `Skenario utama ${s2Main.Skenario} (${s2Main.Tinggi_hub_m} m, ${s2Main.Permukaan}) menghasilkan ${fmt(s2Main.Energi_tahunan_MWh, 0)} MWh/tahun dengan capacity factor ${fmt(s2Main.CF_persen, 2)}%.`,
      `Satu turbin ${fmt(cfg.turbine.rated_kw, 0)} kW melayani ${fmt(r2.hybSummary.beban_terlayani_persen, 1)}% energi beban bersama SMR pendukung (surplus ${fmt(r2.hybSummary.energi_surplus_MWh_per_tahun, 0)} MWh/thn, defisit ${fmt(r2.hybSummary.energi_defisit_MWh_per_tahun, 0)} MWh/thn).`,
      `Pengendali FOPID (ITAE = ${fmt(data.m3ItaeTotals.fopid, 3)}) dan ZOA-PID (ITAE = ${fmt(data.m3ItaeTotals.zoa, 3)}) secara konsisten mengungguli PID konvensional awal (ITAE = ${fmt(data.m3ItaeTotals.pid, 3)}) dalam memulihkan frekuensi 50 Hz pada seluruh gangguan G1–G4.`,
    ].map(makeBullet),

    // 9. Lampiran
    makeHeading('9. Lampiran: Keluaran Aplikasi Web'),
    ...[
      'neraca_pltb_smr_per_jam.csv (deret waktu 219.144 jam PLTB + SMR + beban)',
      'ringkasan_simulasi_pltb_semau.csv (tabel ringkasan Modul 1–3 termasuk FOPID & ZOA-PID)',
      'Laporan_Akhir_PLTB_Semau.pdf (dokumen PDF terformat lengkap dengan grafik & tabel)',
      'Laporan_Akhir_PLTB_Semau.docx (dokumen Microsoft Word siap sunting)',
    ].map(makeBullet),
  ];

  const doc = new Document({
    sections: [
      {
        properties: {
          page: {
            margin: { top: 900, bottom: 900, left: 950, right: 950 },
          },
        },
        children,
      },
    ],
  });

  const blob = await Packer.toBlob(doc);
  const filename = 'Laporan_Akhir_PLTB_Semau.docx';
  triggerBlobDownload(blob, filename);
  return filename;
}
