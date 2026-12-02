import React, { useState } from 'react';
import { SimConfig } from '../sim/config';
import { M1Result } from '../sim/m1WindEnergy';
import { PlaybackState, WindowSeries } from '../sim/playback';
import { fmt, MONTH_NAMES, T } from '../sim/theme';
import { BarChartCanvas, LineChartCanvas } from './Charts';
import { DataTable } from './DataTable';
import { Heatmap28 } from './Heatmap28';

interface Props {
  cfg: SimConfig;
  r1: M1Result;
  pbState: PlaybackState | null;
  pbWin: WindowSeries | null;
  pbStartPos: number;
  pbPos: number;
  pbMonthly: { vals: number[]; cur: number };
  monthVmax: number;
  winUnit: string;
  winDiv: number;
}

const SUBTABS = [
  { id: 'live', label: 'Langsung (mengikuti waktu simulasi)' },
  { id: 'dist', label: 'Ringkasan: Kurva durasi & distribusi' },
  { id: 'monthly', label: 'Ringkasan: Rata-rata bulanan' },
  { id: 'd28', label: 'Ringkasan: 28 kombinasi (opsional)' },
  { id: 't_scen', label: 'Tabel: Ringkasan skenario' },
  { id: 't_28', label: 'Tabel: 28 kombinasi (opsional)' },
  { id: 't_year', label: 'Tabel: Energi tahunan' },
  { id: 't_check', label: 'Tabel: Validasi data' },
] as const;

const MODE_LABEL: Record<PlaybackState['mode'], string> = {
  stop: 'Berhenti',
  run: 'Beroperasi',
  rated: 'Daya nominal',
  cutout: 'Cut-out',
};

export const EnergyTab: React.FC<Props> = ({
  cfg,
  r1,
  pbState,
  pbWin,
  pbStartPos,
  pbPos,
  pbMonthly,
  monthVmax,
  winUnit,
  winDiv,
}) => {
  const [sub, setSub] = useState<(typeof SUBTABS)[number]['id']>('live');
  const tb = cfg.turbine;
  const rated = r1.ratedKw;
  const hoursElapsed = Math.max(pbPos - pbStartPos, 1e-6);
  const st = pbState;
  const xs = pbWin ? pbWin.x.map((x) => x / winDiv) : [];

  return (
    <div className="flex flex-col gap-3 h-full">
      <div className="flex flex-wrap gap-1 border-b border-[#263553] pb-2">
        {SUBTABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setSub(t.id)}
            className={`px-3 py-1.5 text-xs font-semibold rounded transition-colors cursor-pointer ${
              sub === t.id
                ? 'bg-[#1b2a4a] text-[#60a5fa] border border-[#263553]'
                : 'bg-[#0f1830] text-[#8fa1c0] hover:text-[#e8eefb] border border-transparent'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {sub === 'live' && st && pbWin && (
        <div className="flex flex-col gap-3">
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
            {[
              { label: 'ANGIN (M/S)', val: fmt(st.v, 1), col: T.TEAL },
              { label: 'DAYA PLTB (KW)', val: fmt(st.p, 0), col: T.GREEN },
              {
                label: 'CF SEJAK MULAI (%)',
                val: hoursElapsed > 1 ? fmt((100 * st.e_pltb) / (rated * hoursElapsed), 1) : '-',
                col: T.AMBER,
              },
              {
                label: 'ENERGI SEJAK MULAI',
                val: st.e_pltb >= 10000 ? `${fmt(st.e_pltb / 1000, 2)} MWh` : `${fmt(st.e_pltb, 0)} kWh`,
                col: T.BLUE,
              },
              { label: 'STATUS TURBIN', val: MODE_LABEL[st.mode], col: T.PURPLE },
            ].map((c) => (
              <div key={c.label} className="bg-[#15213b] border border-[#263553] rounded px-3 py-2">
                <div className="text-[10px] font-bold text-[#8fa1c0]">{c.label}</div>
                <div className="text-lg font-bold mt-0.5" style={{ color: c.col }}>
                  {c.val}
                </div>
              </div>
            ))}
          </div>

          <LineChartCanvas
            title="Kecepatan angin WSC 69 m (vegtype_7)"
            unit={`m/s  |  x: ${winUnit} terhadap sekarang`}
            series={[{ name: 'Kecepatan angin', color: T.TEAL, xs, ys: pbWin.v }]}
            hlines={[
              { value: tb.cut_in_ms, color: T.MUTED, label: 'cut-in' },
              { value: tb.rated_speed_ms, color: T.AMBER, label: 'rated' },
            ]}
            vlines={[{ value: 0, color: T.AMBER, label: 'sekarang' }]}
            height={175}
            decimals={1}
          />

          <LineChartCanvas
            title="Daya keluaran PLTB (kurva daya pendekatan akademik, BRUTO)"
            unit={`kW  |  x: ${winUnit} terhadap sekarang`}
            series={[{ name: 'PLTB', color: T.GREEN, xs, ys: pbWin.p, area: true }]}
            hlines={[{ value: rated, color: T.AMBER, label: 'nominal' }]}
            vlines={[{ value: 0, color: T.AMBER }]}
            height={175}
            decimals={0}
          />

          <BarChartCanvas
            title="Energi PLTB per bulan pada tahun berjalan (terisi seiring waktu)"
            unit="MWh"
            labels={MONTH_NAMES}
            groups={[{ name: 'Energi PLTB', color: T.GREEN, values: pbMonthly.vals }]}
            highlightIdx={pbMonthly.cur}
            vmax={monthVmax}
            note={`tahun ${new Date(st.ts_utc_ms).getUTCFullYear()}  |  total sejauh ini ${fmt(
              pbMonthly.vals.reduce((a, b) => a + b, 0),
              1
            )} MWh`}
            height={175}
          />
        </div>
      )}

      {sub === 'dist' && (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
          <LineChartCanvas
            title="Kurva durasi daya keluaran (S2: 69 m, vegtype_7)"
            unit="kW"
            xLabel="% waktu daya terlampaui"
            series={[
              {
                name: 'S2 (69 m, vegtype_7)',
                color: T.GREEN,
                xs: r1.durationCurve.pct,
                ys: r1.durationCurve.kw,
                area: true,
              },
            ]}
            height={320}
            decimals={0}
          />
          <BarChartCanvas
            title="Distribusi kelas daya keluaran"
            unit="% jam"
            labels={r1.dfDist.map((d) => d.label)}
            groups={[{ name: 'S2', color: T.GREEN, values: r1.dfDist.map((d) => d.percent) }]}
            height={320}
            decimals={1}
            rotateLabels
          />
        </div>
      )}

      {sub === 'monthly' && (
        <div className="flex flex-col gap-3">
          <BarChartCanvas
            title="Energi bulanan rata-rata 2001-2025 (BRUTO)"
            unit="MWh/bulan"
            labels={r1.clim.map((c) => c.Bulan)}
            groups={[{ name: 'S2 (69 m, vegtype_7)', color: T.GREEN, values: r1.clim.map((c) => c.MWh_per_bulan) }]}
            height={230}
            decimals={0}
          />
          <LineChartCanvas
            title="Energi bulanan deret waktu skenario S2 (2001-2025, BRUTO)"
            unit="MWh/bulan"
            xLabel="Tahun (UTC)"
            series={[
              {
                name: 'Energi bulanan S2',
                color: T.GREEN,
                xs: r1.monthlySeries.map((m) => m.year + m.month / 12),
                ys: r1.monthlySeries.map((m) => m.mwh),
                lineWidth: 1.3,
              },
            ]}
            height={230}
            decimals={0}
          />
        </div>
      )}

      {sub === 'd28' && <Heatmap28 df28={r1.df28} />}

      {sub === 't_scen' && (
        <DataTable
          rows={r1.dfScen.map((r) => ({
            Skenario: r.Skenario,
            Tinggi_hub_m: r.Tinggi_hub_m,
            Permukaan: r.Permukaan,
            Kecepatan_angin_rata2_m_s: r.Kecepatan_angin_rata2_m_s,
            Daya_rata2_kW: r.Daya_rata2_kW,
            Daya_maks_kW: r.Daya_maks_kW,
            Energi_tahunan_rata2_MWh: r.Energi_tahunan_rata2_MWh,
            Capacity_factor_persen: r.Capacity_factor_persen,
            Jam_di_bawah_cut_in_persen: r.Jam_di_bawah_cut_in_persen,
            Jam_daya_nominal_persen: r.Jam_daya_nominal_persen,
            Jam_cut_out_persen: r.Jam_cut_out_persen,
          }))}
          decimals={3}
          note="Energi BRUTO; kurva daya pendekatan akademik (bukan kurva resmi EWT)."
        />
      )}

      {sub === 't_28' && (
        <DataTable
          rows={r1.df28 as unknown as Array<Record<string, unknown>>}
          decimals={3}
          note="vegtype_8 identik dengan vegtype_7 pada dataset."
        />
      )}

      {sub === 't_year' && (
        <DataTable
          rows={r1.dfYearly as unknown as Array<Record<string, unknown>>}
          decimals={2}
        />
      )}

      {sub === 't_check' && (
        <DataTable
          rows={r1.checks as unknown as Array<Record<string, unknown>>}
          decimals={2}
          note="Pemeriksaan teknis saat data dibaca."
        />
      )}
    </div>
  );
};
