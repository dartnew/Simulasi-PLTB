import React, { useEffect, useRef } from 'react';
import { fmt, mix, T } from '../sim/theme';

export interface LineSeriesSpec {
  name: string;
  color: string;
  xs: number[];
  ys: number[];
  area?: boolean;
  dashed?: boolean;
  visible?: boolean;
  lineWidth?: number;
}

export interface HLineSpec {
  value: number;
  color: string;
  label?: string;
}

export interface VLineSpec {
  value: number;
  color: string;
  label?: string;
}

export interface ScatterPointSpec {
  x: number;
  y: number;
  color: string;
  label?: string;
}

export interface LineChartProps {
  title: string;
  unit?: string;
  xLabel?: string;
  series: LineSeriesSpec[];
  hlines?: HLineSpec[];
  vlines?: VLineSpec[];
  band?: [number, number];
  points?: ScatterPointSpec[];
  xRange?: [number, number];
  yRange?: [number, number];
  decimals?: number;
  logY?: boolean;
  height?: number;
  xTicks?: string[];
  className?: string;
}

export const LineChartCanvas: React.FC<LineChartProps> = ({
  title,
  unit = '',
  xLabel = '',
  series,
  hlines = [],
  vlines = [],
  band,
  points = [],
  xRange,
  yRange,
  decimals = 1,
  logY = false,
  height = 170,
  xTicks,
  className,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(rect.width || canvas.parentElement?.clientWidth || 500, 260);
    const h = Math.max(rect.height || height, 110);
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.fillStyle = T.CARD;
    ctx.fillRect(0, 0, w, h);

    const padL = 56;
    const padR = 14;
    const padT = 30;
    const padB = xLabel ? 32 : 22;
    const pw = Math.max(w - padL - padR, 40);
    const ph = Math.max(h - padT - padB, 30);

    // Header title & unit
    ctx.fillStyle = T.MUTED;
    ctx.font = 'bold 10.5px Inter, sans-serif';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.fillText(title, padL, 12);

    if (unit) {
      ctx.fillStyle = T.SUBTLE;
      ctx.font = '10px Inter, sans-serif';
      ctx.textAlign = 'right';
      ctx.fillText(unit, w - padR, 12);
    }

    const visSeries = series.filter((s) => s.visible !== false && s.xs.length > 0 && s.xs.length === s.ys.length);

    let x0 = xRange ? xRange[0] : Infinity;
    let x1 = xRange ? xRange[1] : -Infinity;
    if (!xRange) {
      for (const s of visSeries) {
        if (s.xs[0] < x0) x0 = s.xs[0];
        if (s.xs[s.xs.length - 1] > x1) x1 = s.xs[s.xs.length - 1];
        for (let k = 0; k < s.xs.length; k++) {
          if (s.xs[k] < x0) x0 = s.xs[k];
          if (s.xs[k] > x1) x1 = s.xs[k];
        }
      }
      if (!Number.isFinite(x0) || !Number.isFinite(x1)) {
        x0 = 0;
        x1 = 1;
      }
    }
    if (x1 - x0 < 1e-9) x1 = x0 + 1;

    const mapY = (y: number) => (logY ? Math.log10(Math.max(y, 1e-7)) : y);

    let y0 = yRange ? mapY(yRange[0]) : Infinity;
    let y1 = yRange ? mapY(yRange[1]) : -Infinity;
    if (!yRange) {
      for (const s of visSeries) {
        for (let k = 0; k < s.ys.length; k++) {
          const yv = s.ys[k];
          if (!Number.isFinite(yv) || (logY && yv <= 0)) continue;
          const my = mapY(yv);
          if (my < y0) y0 = my;
          if (my > y1) y1 = my;
        }
      }
      for (const hl of hlines) {
        if (Number.isFinite(hl.value) && (!logY || hl.value > 0)) {
          const my = mapY(hl.value);
          if (my < y0) y0 = my;
          if (my > y1) y1 = my;
        }
      }
      if (!Number.isFinite(y0) || !Number.isFinite(y1)) {
        y0 = 0;
        y1 = 1;
      }
      if (y1 - y0 < 1e-9) y1 = y0 + 1;
      const pad = 0.08 * (y1 - y0);
      y0 -= pad;
      y1 += pad;
    }

    const toPxX = (x: number) => padL + ((x - x0) / (x1 - x0)) * pw;
    const toPxY = (y: number) => padT + ph - ((mapY(y) - y0) / (y1 - y0)) * ph;

    // Grid & Y ticks
    ctx.strokeStyle = T.BORDER;
    ctx.lineWidth = 0.7;
    ctx.fillStyle = T.SUBTLE;
    ctx.font = '9.5px Inter, sans-serif';
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';
    for (let i = 0; i <= 4; i++) {
      const fy = y0 + ((y1 - y0) * (4 - i)) / 4;
      const py = padT + (ph * i) / 4;
      ctx.beginPath();
      ctx.moveTo(padL, py);
      ctx.lineTo(padL + pw, py);
      ctx.stroke();
      const disp = logY ? Math.pow(10, fy) : fy;
      ctx.fillText(logY ? disp.toExponential(1) : fmt(disp, decimals), padL - 6, py);
    }

    // X ticks
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    const nXTicks = xTicks ? xTicks.length : 5;
    for (let i = 0; i < nXTicks; i++) {
      const fx = x0 + ((x1 - x0) * i) / Math.max(nXTicks - 1, 1);
      const px = toPxX(fx);
      ctx.beginPath();
      ctx.moveTo(px, padT);
      ctx.lineTo(px, padT + ph);
      ctx.stroke();
      const lbl = xTicks ? xTicks[i] : fmt(fx, Math.abs(x1 - x0) < 10 ? 1 : 0);
      ctx.fillText(lbl, px, padT + ph + 4);
    }

    if (xLabel) {
      ctx.fillStyle = T.MUTED;
      ctx.font = '9.5px Inter, sans-serif';
      ctx.fillText(xLabel, padL + pw / 2, h - 11);
    }

    // Clip plot area
    ctx.save();
    ctx.beginPath();
    ctx.rect(padL, padT, pw, ph);
    ctx.clip();

    // Settling band
    if (band) {
      const byTop = toPxY(band[1]);
      const byBot = toPxY(band[0]);
      ctx.fillStyle = 'rgba(52, 211, 153, 0.12)';
      ctx.fillRect(padL, byTop, pw, byBot - byTop);
    }

    // HLines
    for (const hl of hlines) {
      const py = toPxY(hl.value);
      ctx.save();
      ctx.strokeStyle = hl.color;
      ctx.lineWidth = 1;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(padL, py);
      ctx.lineTo(padL + pw, py);
      ctx.stroke();
      ctx.restore();
      if (hl.label) {
        ctx.fillStyle = hl.color;
        ctx.font = '9px Inter, sans-serif';
        ctx.textAlign = 'right';
        ctx.textBaseline = 'bottom';
        ctx.fillText(hl.label, padL + pw - 4, py - 2);
      }
    }

    // VLines
    for (const vl of vlines) {
      const px = toPxX(vl.value);
      ctx.save();
      ctx.strokeStyle = vl.color;
      ctx.lineWidth = 1.2;
      ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.moveTo(px, padT);
      ctx.lineTo(px, padT + ph);
      ctx.stroke();
      ctx.restore();
      if (vl.label) {
        ctx.fillStyle = vl.color;
        ctx.font = 'bold 9px Inter, sans-serif';
        ctx.textAlign = 'left';
        ctx.textBaseline = 'top';
        ctx.fillText(vl.label, Math.min(px + 4, padL + pw - 50), padT + 3);
      }
    }

    // Area & Lines
    for (const s of visSeries) {
      if (s.area) {
        const yBase = Math.min(padT + ph, Math.max(padT, toPxY(0)));
        ctx.fillStyle = mix(s.color, T.CARD, 0.78);
        ctx.beginPath();
        let started = false;
        let lastPx = padL;
        for (let k = 0; k < s.xs.length; k++) {
          if (!Number.isFinite(s.ys[k])) continue;
          const px = toPxX(s.xs[k]);
          const py = toPxY(s.ys[k]);
          if (!started) {
            ctx.moveTo(px, yBase);
            ctx.lineTo(px, py);
            started = true;
          } else {
            ctx.lineTo(px, py);
          }
          lastPx = px;
        }
        if (started) {
          ctx.lineTo(lastPx, yBase);
          ctx.closePath();
          ctx.fill();
        }
      }

      ctx.save();
      ctx.strokeStyle = s.color;
      ctx.lineWidth = s.lineWidth ?? 1.7;
      if (s.dashed) ctx.setLineDash([5, 4]);
      ctx.beginPath();
      let started = false;
      for (let k = 0; k < s.xs.length; k++) {
        const yv = s.ys[k];
        if (!Number.isFinite(yv) || (logY && yv <= 0)) {
          started = false;
          continue;
        }
        const px = toPxX(s.xs[k]);
        const py = toPxY(yv);
        if (!started) {
          ctx.moveTo(px, py);
          started = true;
        } else {
          ctx.lineTo(px, py);
        }
      }
      ctx.stroke();
      ctx.restore();
    }

    // Scatter Points
    for (const pt of points) {
      if (!Number.isFinite(pt.x) || !Number.isFinite(pt.y)) continue;
      const px = toPxX(pt.x);
      const py = toPxY(pt.y);
      ctx.fillStyle = pt.color;
      ctx.beginPath();
      ctx.arc(px, py, 3.6, 0, Math.PI * 2);
      ctx.fill();
      if (pt.label) {
        ctx.fillStyle = pt.color;
        ctx.font = 'bold 9px Inter, sans-serif';
        ctx.textAlign = px > padL + pw * 0.7 ? 'right' : 'left';
        ctx.textBaseline = 'bottom';
        ctx.fillText(pt.label, px + (px > padL + pw * 0.7 ? -6 : 6), py - 3);
      }
    }

    ctx.restore(); // unclip

    // Plot border
    ctx.strokeStyle = T.BORDER;
    ctx.lineWidth = 1;
    ctx.strokeRect(padL, padT, pw, ph);

    // Compact legend at top-left inside plot
    if (visSeries.length > 0) {
      let lx = padL + 8;
      const ly = padT + 10;
      ctx.font = '10px Inter, sans-serif';
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      for (const s of visSeries) {
        const tw = ctx.measureText(s.name).width;
        if (lx + tw + 24 > padL + pw) break;
        ctx.strokeStyle = s.color;
        ctx.lineWidth = 2.2;
        ctx.beginPath();
        ctx.moveTo(lx, ly);
        ctx.lineTo(lx + 12, ly);
        ctx.stroke();
        ctx.fillStyle = T.TEXT;
        ctx.fillText(s.name, lx + 16, ly);
        lx += tw + 28;
      }
    }

    ctx.restore();
  }, [title, unit, xLabel, series, hlines, vlines, band, points, xRange, yRange, decimals, logY, height, xTicks]);

  return (
    <canvas
      ref={canvasRef}
      style={{ height: `${height}px` }}
      className={className ?? 'w-full block rounded border border-[#263553] bg-[#15213b]'}
    />
  );
};

export interface BarGroup {
  name: string;
  color: string;
  values: number[];
}

export interface BarChartProps {
  title: string;
  unit?: string;
  labels: string[];
  groups: BarGroup[];
  highlightIdx?: number;
  highlightColor?: string;
  vmax?: number;
  note?: string;
  decimals?: number;
  height?: number;
  rotateLabels?: boolean;
  className?: string;
}

export const BarChartCanvas: React.FC<BarChartProps> = ({
  title,
  unit = '',
  labels,
  groups,
  highlightIdx = -1,
  highlightColor = T.AMBER,
  vmax: vmaxProp,
  note = '',
  decimals = 0,
  height = 170,
  rotateLabels = false,
  className,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(rect.width || canvas.parentElement?.clientWidth || 500, 260);
    const h = Math.max(rect.height || height, 110);
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.fillStyle = T.CARD;
    ctx.fillRect(0, 0, w, h);

    const padL = 54;
    const padR = 14;
    const padT = 28;
    const padB = rotateLabels ? 52 : 24;
    const pw = Math.max(w - padL - padR, 40);
    const ph = Math.max(h - padT - padB, 30);

    let vmax = vmaxProp ?? 1;
    if (vmaxProp === undefined) {
      let mx = 0;
      for (const g of groups) {
        for (const v of g.values) if (v > mx) mx = v;
      }
      vmax = Math.max(mx * 1.12, 1);
    }

    ctx.fillStyle = T.MUTED;
    ctx.font = 'bold 10.5px Inter, sans-serif';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.fillText(title.toUpperCase(), padL, 12);

    ctx.fillStyle = T.SUBTLE;
    ctx.font = '10px Inter, sans-serif';
    ctx.textAlign = 'right';
    ctx.fillText((note ? note + '   ' : '') + unit, w - padR, 12);

    ctx.strokeStyle = T.BORDER;
    ctx.lineWidth = 0.7;
    ctx.font = '9.5px Inter, sans-serif';
    ctx.textAlign = 'right';
    for (let i = 0; i <= 4; i++) {
      const gy = padT + (ph * i) / 4;
      ctx.beginPath();
      ctx.moveTo(padL, gy);
      ctx.lineTo(padL + pw, gy);
      ctx.stroke();
      ctx.fillStyle = T.SUBTLE;
      ctx.fillText(fmt(vmax * (1 - i / 4), decimals), padL - 6, gy);
    }

    const n = labels.length;
    const ng = groups.length;
    const slotW = pw / Math.max(n, 1);
    const innerW = slotW * 0.72;
    const barW = innerW / Math.max(ng, 1);

    for (let i = 0; i < n; i++) {
      const sx = padL + i * slotW + slotW * 0.14;
      for (let g = 0; g < ng; g++) {
        const val = groups[g].values[i] ?? 0;
        const bx = sx + g * barW;
        const bh = ph * Math.min(Math.max(val / vmax, 0), 1);
        const by = padT + ph - bh;
        ctx.fillStyle = i === highlightIdx && ng === 1 ? highlightColor : groups[g].color;
        if (val > 0) {
          ctx.fillRect(bx + 0.5, by, Math.max(barW - 1, 2), bh);
        } else {
          ctx.fillStyle = T.BORDER;
          ctx.fillRect(bx + 0.5, padT + ph - 2, Math.max(barW - 1, 2), 2);
        }
      }

      // Label
      ctx.save();
      ctx.fillStyle = i === highlightIdx ? T.TEXT : T.SUBTLE;
      ctx.font = '9.5px Inter, sans-serif';
      const lx = padL + (i + 0.5) * slotW;
      const ly = padT + ph + 6;
      if (rotateLabels) {
        ctx.translate(lx, ly);
        ctx.rotate(-Math.PI / 4);
        ctx.textAlign = 'right';
        ctx.textBaseline = 'middle';
        ctx.fillText(labels[i], 0, 0);
      } else {
        ctx.textAlign = 'center';
        ctx.textBaseline = 'top';
        ctx.fillText(labels[i], lx, ly);
      }
      ctx.restore();
    }

    if (groups.length > 1) {
      let lx = padL + 8;
      const ly = padT + 10;
      ctx.font = '10px Inter, sans-serif';
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      for (const g of groups) {
        ctx.fillStyle = g.color;
        ctx.fillRect(lx, ly - 4, 10, 8);
        ctx.fillStyle = T.TEXT;
        ctx.fillText(g.name, lx + 14, ly);
        lx += ctx.measureText(g.name).width + 26;
      }
    }

    ctx.restore();
  }, [title, unit, labels, groups, highlightIdx, highlightColor, vmaxProp, note, decimals, height, rotateLabels]);

  return (
    <canvas
      ref={canvasRef}
      style={{ height: `${height}px` }}
      className={className ?? 'w-full block rounded border border-[#263553] bg-[#15213b]'}
    />
  );
};

export interface FreqMeterProps {
  values: Record<string, number>;
  controllers: Array<{ name: string; color: string }>;
  f0?: number;
  span?: number;
  band?: number;
}

export const FreqMeterCanvas: React.FC<FreqMeterProps> = ({
  values,
  controllers,
  f0 = 50.0,
  span = 1.0,
  band = 0.05,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(rect.width || canvas.parentElement?.clientWidth || 500, 260);
    const h = 74;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.fillStyle = T.CARD;
    ctx.fillRect(0, 0, w, h);

    const l = 28;
    const r = 28;
    const y = h * 0.54;
    const pw = w - l - r;
    const px = (f: number) => l + ((f - (f0 - span)) / (2 * span)) * pw;

    ctx.fillStyle = T.PANEL;
    ctx.strokeStyle = T.BORDER;
    ctx.fillRect(l, y - 7, pw, 14);
    ctx.strokeRect(l, y - 7, pw, 14);

    ctx.fillStyle = mix(T.AMBER, T.PANEL, 0.82);
    ctx.fillRect(px(f0 - 0.5), y - 7, px(f0 + 0.5) - px(f0 - 0.5), 14);

    ctx.fillStyle = mix(T.GREEN, T.PANEL, 0.52);
    ctx.fillRect(px(f0 - band), y - 7, px(f0 + band) - px(f0 - band), 14);

    ctx.strokeStyle = T.SUBTLE;
    ctx.fillStyle = T.SUBTLE;
    ctx.font = '9.5px Inter, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    for (let k = -4; k <= 4; k++) {
      const f = f0 + (k * span) / 4;
      const x = px(f);
      ctx.beginPath();
      ctx.moveTo(x, y + 9);
      ctx.lineTo(x, y + 14);
      ctx.stroke();
      ctx.fillText(fmt(f, 2), x, y + 16);
    }

    controllers.forEach((c, i) => {
      const f = Math.min(Math.max(values[c.name] ?? f0, f0 - span), f0 + span);
      const x = px(f);
      const yOff = (i % 2) * 2;
      ctx.fillStyle = c.color;
      ctx.beginPath();
      ctx.moveTo(x - 6, y - 20 + yOff);
      ctx.lineTo(x + 6, y - 20 + yOff);
      ctx.lineTo(x, y - 8);
      ctx.closePath();
      ctx.fill();
    });

    ctx.fillStyle = T.MUTED;
    ctx.font = 'bold 10px Inter, sans-serif';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.fillText('FREKUENSI (Hz)', l, 11);

    ctx.restore();
  }, [values, controllers, f0, span, band]);

  return <canvas ref={canvasRef} className="w-full h-[74px] block rounded border border-[#263553] bg-[#15213b]" />;
};
