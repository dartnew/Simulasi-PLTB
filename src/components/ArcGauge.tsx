import React from 'react';
import { fmt, T } from '../sim/theme';

interface Mark {
  value: number;
  label: string;
}

interface Props {
  title: string;
  unit: string;
  value: number;
  vmax: number;
  color: string;
  decimals?: number;
  marks?: Mark[];
}

export const ArcGauge: React.FC<Props> = ({ title, unit, value, vmax, color, decimals = 1, marks = [] }) => {
  const w = 156;
  const h = 114;
  const cx = w / 2;
  const cy = h - 24;
  const r = 46;
  const vClamped = Math.max(0, Math.min(value, vmax));
  const frac = vmax > 0 ? vClamped / vmax : 0;

  const arcPath = (startFrac: number, endFrac: number) => {
    const a1 = Math.PI * (1 - startFrac);
    const a2 = Math.PI * (1 - endFrac);
    const x1 = cx + r * Math.cos(a1);
    const y1 = cy - r * Math.sin(a1);
    const x2 = cx + r * Math.cos(a2);
    const y2 = cy - r * Math.sin(a2);
    return `M ${x1} ${y1} A ${r} ${r} 0 0 1 ${x2} ${y2}`;
  };

  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} className="block mx-auto">
      <path d={arcPath(0, 1)} fill="none" stroke={T.BORDER} strokeWidth={11} strokeLinecap="butt" />
      {frac > 0.002 && (
        <path d={arcPath(0, frac)} fill="none" stroke={color} strokeWidth={11} strokeLinecap="butt" />
      )}
      {marks.map((m, idx) => {
        const a = Math.PI * (1 - Math.min(1, Math.max(0, m.value / vmax)));
        const x1 = cx + (r - 8) * Math.cos(a);
        const y1 = cy - (r - 8) * Math.sin(a);
        const x2 = cx + (r + 8) * Math.cos(a);
        const y2 = cy - (r + 8) * Math.sin(a);
        const lx = cx + (r + 16) * Math.cos(a);
        const ly = cy - (r + 16) * Math.sin(a);
        return (
          <g key={idx}>
            <line x1={x1} y1={y1} x2={x2} y2={y2} stroke={T.MUTED} strokeWidth={1.6} />
            <text x={lx} y={ly} fill={T.SUBTLE} fontSize="8" textAnchor="middle" dominantBaseline="middle">
              {m.label}
            </text>
          </g>
        );
      })}
      <text x={cx} y={cy - r * 0.34} fill={T.TEXT} fontSize="18" fontWeight="bold" textAnchor="middle">
        {fmt(value, decimals)}
      </text>
      <text x={cx} y={cy - r * 0.34 + 17} fill={T.MUTED} fontSize="10" textAnchor="middle">
        {unit}
      </text>
      <text x={cx} y={h - 6} fill={T.MUTED} fontSize="9" fontWeight="bold" textAnchor="middle">
        {title.toUpperCase()}
      </text>
    </svg>
  );
};
