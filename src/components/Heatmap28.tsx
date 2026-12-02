import React from 'react';
import { Combo28Row } from '../sim/m1WindEnergy';
import { fmt, HEIGHTS, SURFACES, T } from '../sim/theme';
import { LineChartCanvas } from './Charts';

function viridisColor(t: number): string {
  const c = Math.max(0, Math.min(1, t));
  // 5-stop viridis approximation
  const stops: Array<[number, number, number]> = [
    [68, 1, 84],
    [59, 82, 139],
    [33, 145, 140],
    [94, 201, 98],
    [253, 231, 37],
  ];
  const scaled = c * (stops.length - 1);
  const idx = Math.min(stops.length - 2, Math.floor(scaled));
  const f = scaled - idx;
  const r = Math.round(stops[idx][0] + (stops[idx + 1][0] - stops[idx][0]) * f);
  const g = Math.round(stops[idx][1] + (stops[idx + 1][1] - stops[idx][1]) * f);
  const b = Math.round(stops[idx][2] + (stops[idx + 1][2] - stops[idx][2]) * f);
  return `rgb(${r},${g},${b})`;
}

interface Props {
  df28: Combo28Row[];
}

export const Heatmap28: React.FC<Props> = ({ df28 }) => {
  if (!df28 || df28.length === 0) {
    return <div className="p-4 text-sm text-[#8fa1c0]">Data 28 kombinasi tidak tersedia.</div>;
  }

  const renderGrid = (metric: 'Capacity_factor_persen' | 'Energi_tahunan_rata2_MWh', title: string, dec: number) => {
    const vals = df28.map((r) => r[metric]);
    const vmin = Math.min(...vals);
    const vmax = Math.max(...vals);
    const span = Math.max(vmax - vmin, 1e-6);

    return (
      <div className="bg-[#15213b] border border-[#263553] rounded p-3">
        <div className="text-xs font-bold text-[#8fa1c0] mb-3">{title}</div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse">
            <thead>
              <tr>
                <th className="p-1.5 text-left text-[#8fa1c0]">Permukaan</th>
                {HEIGHTS.map((h) => (
                  <th key={h} className="p-1.5 text-center text-[#8fa1c0]">
                    {h} m
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {SURFACES.map((sfc) => (
                <tr key={sfc}>
                  <td className="p-1.5 font-medium text-[#e8eefb] whitespace-nowrap">{sfc}</td>
                  {HEIGHTS.map((h) => {
                    const row = df28.find((r) => r.Permukaan === sfc && r.Tinggi_hub_m === h);
                    const v = row ? row[metric] : 0;
                    const t = (v - vmin) / span;
                    return (
                      <td
                        key={h}
                        style={{
                          backgroundColor: viridisColor(t),
                          color: t > 0.72 ? '#0a1120' : '#ffffff',
                        }}
                        className="p-2 text-center font-semibold border border-[#0a1120]/50"
                      >
                        {fmt(v, dec)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  };

  const sfcColors: Record<string, string> = {
    vegtype_7: T.GREEN,
    vegtype_8: T.MUTED,
    vegtype_11: T.PURPLE,
    airportgrass: T.PINK,
  };

  const lineSeries = SURFACES.map((sfc) => {
    const sub = df28.filter((r) => r.Permukaan === sfc).sort((a, b) => a.Tinggi_hub_m - b.Tinggi_hub_m);
    return {
      name: sfc,
      color: sfcColors[sfc],
      xs: sub.map((r) => r.Tinggi_hub_m),
      ys: sub.map((r) => r.Capacity_factor_persen),
      dashed: sfc === 'vegtype_8',
    };
  });

  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
        {renderGrid('Capacity_factor_persen', 'Capacity factor (%), 28 kombinasi', 1)}
        {renderGrid('Energi_tahunan_rata2_MWh', 'Energi tahunan (MWh), 28 kombinasi', 0)}
      </div>
      <LineChartCanvas
        title="Capacity factor terhadap tinggi hub (vegtype_8 identik dengan vegtype_7)"
        unit="%"
        xLabel="Tinggi hub (m)"
        series={lineSeries}
        height={230}
        decimals={1}
      />
    </div>
  );
};
