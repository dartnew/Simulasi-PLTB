import React, { useState } from 'react';
import { SimConfig } from '../sim/config';
import { M1Result } from '../sim/m1WindEnergy';
import { M2Result } from '../sim/m2LoadOperation';
import { PlaybackState, WindowSeries } from '../sim/playback';
import { fmt, T } from '../sim/theme';
import { BarChartCanvas, LineChartCanvas } from './Charts';
import { DataTable } from './DataTable';

interface Props {
  cfg: SimConfig;
  r1: M1Result;
  r2: M2Result;
  pbState: PlaybackState | null;
  pbWin: WindowSeries | null;
  winUnit: string;
  winDiv: number;
}

const SUBTABS = [
  { id: 'live', label: 'Langsung (mengikuti waktu simulasi)' },
  { id: 'sum_hyb', label: 'Ringkasan sistem PLTB + SMR' },
  { id: 'diurnal', label: 'Ringkasan: PLTB vs beban & profil harian' },
  { id: 'ramp', label: 'Ringkasan: Ramp rate (distribusi)' },
  { id: 'eval', label: 'Ringkasan: Turbin vs beban rata-rata/puncak' },
  { id: 't_eval', label: 'Tabel: Evaluasi 1 turbin' },
  { id: 't_ramp', label: 'Tabel: Ramp rate' },
  { id: 't_notes', label: 'Tabel: Catatan konsistensi jurnal' },
] as const;

export const LoadTab: React.FC<Props> = ({ cfg, r1, r2, pbState, pbWin, winUnit, winDiv }) => {
  const [sub, setSub] = useState<(typeof SUBTABS)[number]['id']>('live');
  const st = pbState;
  const xs = pbWin ? pbWin.x.map((x) => x / winDiv) : [];

  const s = r2.hybSummary;
  const hybRows = [
    { Indikator: 'Jam terlayani penuh (tanpa defisit)', Nilai: s.jam_terlayani_penuh_persen, Satuan: '%' },
    { Indikator: 'Jam defisit', Nilai: s.jam_defisit_persen, Satuan: '%' },
    { Indikator: 'Jam surplus', Nilai: s.jam_surplus_persen, Satuan: '%' },
    { Indikator: 'Energi beban terlayani', Nilai: s.beban_terlayani_persen, Satuan: '%' },
    { Indikator: 'Jam beban tinggi (persentil-95) terlayani penuh', Nilai: s.jam_beban_tinggi_terlayani_persen, Satuan: '%' },
    { Indikator: 'Energi beban', Nilai: s.energi_beban_MWh_per_tahun, Satuan: 'MWh/tahun' },
    { Indikator: 'Energi PLTB (bruto)', Nilai: s.energi_PLTB_MWh_per_tahun, Satuan: 'MWh/tahun' },
    { Indikator: 'Energi SMR', Nilai: s.energi_SMR_MWh_per_tahun, Satuan: 'MWh/tahun' },
    { Indikator: 'Energi surplus', Nilai: s.energi_surplus_MWh_per_tahun, Satuan: 'MWh/tahun' },
    { Indikator: 'Energi defisit', Nilai: s.energi_defisit_MWh_per_tahun, Satuan: 'MWh/tahun' },
    { Indikator: 'SMR di batas bawah', Nilai: s.smr_di_batas_bawah_persen, Satuan: '% jam' },
    { Indikator: 'SMR di batas atas', Nilai: s.smr_di_batas_atas_persen, Satuan: '% jam' },
    { Indikator: 'Defisit maksimum', Nilai: s.defisit_maks_kW, Satuan: 'kW' },
    { Indikator: 'Surplus maksimum', Nilai: s.surplus_maks_kW, Satuan: 'kW' },
  ];

  // Zoom 7 days around 2024-07-01 (index ~205968)
  const zoomStart = 205968;
  const zoomHours = 168;
  const zoomX = Array.from({ length: zoomHours }, (_, i) => i);
  const zoomP = Array.from({ length: zoomHours }, (_, i) => r2.pMain[zoomStart + i]);
  const zoomL = Array.from({ length: zoomHours }, (_, i) => r2.profile[zoomStart + i]);
  const zoomRampP = Array.from({ length: zoomHours }, (_, i) => r2.rampP[zoomStart + i]);
  const zoomRampL = Array.from({ length: zoomHours }, (_, i) => r2.rampL[zoomStart + i]);

  const neracaText = !st
    ? '-'
    : st.surplus > 0.5
    ? `Surplus ${fmt(st.surplus, 0)}`
    : st.deficit > 0.5
    ? `Defisit ${fmt(st.deficit, 0)}`
    : 'Seimbang';
  const neracaCol = !st ? T.TEXT : st.surplus > 0.5 ? T.AMBER : st.deficit > 0.5 ? T.RED : T.GREEN;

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
          <div className="grid grid-cols-2 sm:grid-cols-6 gap-2">
            {[
              { label: 'BEBAN (KW)', val: fmt(st.load, 0), col: T.ORANGE },
              { label: 'PLTB (KW)', val: fmt(st.p, 0), col: T.GREEN },
              { label: 'SMR (KW)', val: fmt(st.smr, 0), col: T.BLUE },
              { label: 'NERACA', val: neracaText, col: neracaCol },
              {
                label: 'PLTB LANGSUNG (% BEBAN)',
                val: st.load > 0 ? fmt((100 * st.direct) / st.load, 0) : '-',
                col: T.TEAL,
              },
              {
                label: 'BEBAN TERLAYANI (%)',
                val: st.e_load > 1 ? fmt(100 * (1 - st.e_def / st.e_load), 1) : '-',
                col: T.PURPLE,
              },
            ].map((c) => (
              <div key={c.label} className="bg-[#15213b] border border-[#263553] rounded px-3 py-2">
                <div className="text-[10px] font-bold text-[#8fa1c0]">{c.label}</div>
                <div className="text-lg font-bold mt-0.5 truncate" style={{ color: c.col }}>
                  {c.val}
                </div>
              </div>
            ))}
          </div>

          <LineChartCanvas
            title="Daya: PLTB, SMR dan beban sintetis (ASUMSI)"
            unit={`kW  |  x: ${winUnit} terhadap sekarang`}
            series={[
              { name: 'PLTB', color: T.GREEN, xs, ys: pbWin.p },
              { name: 'SMR', color: T.BLUE, xs, ys: pbWin.smr },
              { name: 'Pasokan total', color: T.TEXT, xs, ys: pbWin.supply },
              { name: 'Beban sintetis', color: T.ORANGE, xs, ys: pbWin.load },
            ]}
            hlines={[{ value: cfg.load.peak_kw, color: T.RED, label: 'puncak jurnal' }]}
            vlines={[{ value: 0, color: T.AMBER, label: 'sekarang' }]}
            height={190}
            decimals={0}
          />

          <LineChartCanvas
            title="Surplus (+) dan defisit (-) terhadap pasokan PLTB + SMR (tanpa BESS)"
            unit="kW"
            series={[
              { name: 'Surplus', color: T.GREEN, xs, ys: pbWin.surplus, area: true },
              { name: 'Defisit', color: T.RED, xs, ys: pbWin.deficit, area: true },
            ]}
            hlines={[{ value: 0, color: T.SUBTLE }]}
            vlines={[{ value: 0, color: T.AMBER }]}
            height={155}
            decimals={0}
          />

          <LineChartCanvas
            title="Ramp rate = [P(t) - P(t-1)] / 1 jam"
            unit="kW/jam"
            series={[
              { name: 'PLTB', color: T.GREEN, xs, ys: pbWin.ramp_p },
              { name: 'Beban', color: T.ORANGE, xs, ys: pbWin.ramp_l },
            ]}
            hlines={[{ value: 0, color: T.SUBTLE }]}
            vlines={[{ value: 0, color: T.AMBER }]}
            height={155}
            decimals={0}
          />
        </div>
      )}

      {sub === 'sum_hyb' && (
        <DataTable
          rows={hybRows}
          decimals={2}
          note="Neraca per jam 2001-2025: SMR mengikuti kebutuhan di dalam rentang (ASUMSI); BESS tidak dihitung; beban per jam SINTETIS."
        />
      )}

      {sub === 'diurnal' && (
        <div className="flex flex-col gap-3">
          <LineChartCanvas
            title="Daya PLTB vs beban, 2024-07-01 s.d. 2024-07-08 (UTC)"
            unit="kW"
            xLabel="Jam sejak awal minggu"
            series={[
              { name: `PLTB ${r2.main}`, color: T.GREEN, xs: zoomX, ys: zoomP },
              { name: 'Beban sintetis per jam (ASUMSI)', color: T.ORANGE, xs: zoomX, ys: zoomL },
            ]}
            hlines={[
              { value: cfg.load.mean_kw, color: T.MUTED, label: `Rata-rata jurnal ${cfg.load.mean_kw} kW` },
              { value: cfg.load.peak_kw, color: T.RED, label: `Puncak jurnal ${cfg.load.peak_kw} kW` },
            ]}
            height={235}
            decimals={0}
          />
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
            <LineChartCanvas
              title="Profil harian rata-rata (jam lokal WITA)"
              unit="kW"
              xLabel="Jam lokal (WITA)"
              series={[
                {
                  name: 'Beban P95',
                  color: T.RED,
                  xs: r2.diurnal.map((d) => d.Jam_lokal_WITA),
                  ys: r2.diurnal.map((d) => d.Beban_P95_kW),
                  dashed: true,
                },
                {
                  name: 'Beban sintetis rata-rata',
                  color: T.ORANGE,
                  xs: r2.diurnal.map((d) => d.Jam_lokal_WITA),
                  ys: r2.diurnal.map((d) => d.Beban_rata2_kW),
                },
                {
                  name: `PLTB ${r2.main} rata-rata`,
                  color: T.GREEN,
                  xs: r2.diurnal.map((d) => d.Jam_lokal_WITA),
                  ys: r2.diurnal.map((d) => d.PLTB_rata2_kW),
                },
              ]}
              height={235}
              decimals={0}
            />
            <BarChartCanvas
              title={`Kontribusi PLTB langsung bulanan rata-rata (${r2.main})`}
              unit="MWh/bulan"
              labels={r2.monthlyClim.map((m) => m.Bulan)}
              groups={[
                { name: 'Energi beban', color: T.ORANGE, values: r2.monthlyClim.map((m) => m.Energi_beban_MWh_per_bulan) },
                { name: 'PLTB langsung', color: T.GREEN, values: r2.monthlyClim.map((m) => m.Energi_langsung_MWh_per_bulan) },
              ]}
              height={235}
              decimals={0}
            />
          </div>
        </div>
      )}

      {sub === 'ramp' && (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
          <LineChartCanvas
            title="Ramp rate per jam, 2024-07-01 s.d. 2024-07-08"
            unit="kW/jam"
            xLabel="Jam"
            series={[
              { name: `PLTB ${r2.main}`, color: T.PURPLE, xs: zoomX, ys: zoomRampP },
              { name: 'Beban sintetis', color: T.ORANGE, xs: zoomX, ys: zoomRampL },
            ]}
            hlines={[{ value: 0, color: T.MUTED }]}
            height={300}
            decimals={0}
          />
          <LineChartCanvas
            title="Distribusi ramp rate PLTB (skala log)"
            unit="kerapatan"
            xLabel="kW/jam"
            series={[
              {
                name: r2.main,
                color: T.GREEN,
                xs: r2.rampHist.centers,
                ys: r2.rampHist.density.map((d) => (d > 0 ? d : NaN)),
              },
            ]}
            logY
            height={300}
            decimals={4}
          />
        </div>
      )}

      {sub === 'eval' && (
        <LineChartCanvas
          title="Kurva durasi daya PLTB terhadap beban rata-rata dan puncak"
          unit="kW"
          xLabel="% waktu daya terlampaui"
          series={[
            {
              name: r2.main,
              color: T.GREEN,
              xs: r1.durationCurve.pct,
              ys: r1.durationCurve.kw,
              area: true,
            },
          ]}
          hlines={[
            { value: cfg.load.mean_kw, color: T.MUTED, label: `Beban rata-rata ${cfg.load.mean_kw} kW` },
            { value: cfg.load.peak_kw, color: T.RED, label: `Beban puncak ${cfg.load.peak_kw} kW (> nominal ${fmt(r2.rated, 0)} kW)` },
          ]}
          height={340}
          decimals={0}
        />
      )}

      {sub === 't_eval' && (
        <DataTable
          rows={r2.dfEval}
          decimals={2}
          note="PLTB saja terhadap beban sintetis (tanpa SMR). Beban per jam = PROFIL SINTETIS; nilai jurnal tidak diubah."
        />
      )}

      {sub === 't_ramp' && (
        <DataTable
          rows={r2.dfRamp}
          decimals={1}
          note="Statistik ramp rate per jam (PLTB vs beban sintetis)."
        />
      )}

      {sub === 't_notes' && (
        <DataTable
          rows={r2.notes as unknown as Array<Record<string, unknown>>}
          decimals={2}
          note="Catatan konsistensi terhadap angka jurnal."
        />
      )}
    </div>
  );
};
