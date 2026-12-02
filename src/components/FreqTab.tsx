import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Play, Pause, RotateCcw } from 'lucide-react';
import { LIVE_SPEEDS, SimConfig } from '../sim/config';
import { M2Result } from '../sim/m2LoadOperation';
import {
  buildFopidParams,
  disturbances,
  DisturbanceSpec,
  FreqLive,
  hourOperatingPoint,
  M3Result,
  SCEN_SHORT,
  standardOperatingPoint,
  systemParams,
  SystemParams,
} from '../sim/m3Frequency';
import { PlaybackState } from '../sim/playback';
import { fmt, mix, T } from '../sim/theme';
import { BarChartCanvas, FreqMeterCanvas, LineChartCanvas, ScatterPointSpec } from './Charts';
import { DataTable } from './DataTable';

interface Props {
  cfg: SimConfig;
  r2: M2Result;
  r3: M3Result;
  zoaGains: [number, number, number];
  snapshot: { p: number; load: number; label: string } | null;
  pbState: PlaybackState | null;
}

const SUBTABS = [
  { id: 'live', label: 'Simulasi per detik' },
  { id: 'eight', label: 'Ringkasan 12 pengujian: Respons 4 gangguan' },
  { id: 'smr', label: 'Ringkasan 12 pengujian: Daya SMR' },
  { id: 'conv', label: 'Konvergensi ZOA' },
  { id: 'bars', label: 'Perbandingan Indikator' },
  { id: 't_comp', label: 'Tabel indikator' },
  { id: 't_par', label: 'Parameter PID, FOPID & ZOA' },
] as const;

const CONTROLLERS = [
  { name: 'Hanya droop', color: T.SUBTLE },
  { name: 'PID konvensional', color: T.ORANGE },
  { name: 'FOPID', color: T.TEAL },
  { name: 'ZOA-PID', color: T.BLUE },
];

export const FreqTab: React.FC<Props> = ({ cfg, r2, r3, zoaGains, snapshot }) => {
  const [sub, setSub] = useState<(typeof SUBTABS)[number]['id']>('live');
  const [startMode, setStartMode] = useState<'jam' | 'standar'>('jam');
  const [liveRunning, setLiveRunning] = useState(false);
  const [liveSpeed, setLiveSpeed] = useState(2.0);
  const [showDroop, setShowDroop] = useState(true);
  const [manualKw, setManualKw] = useState('20');
  const [scenInfo, setScenInfo] = useState('');
  const [, setTick] = useState(0);

  const liveRef = useRef<FreqLive | null>(null);
  const syspRef = useRef<SystemParams | null>(null);
  const distsRef = useRef<DisturbanceSpec[]>([]);
  const dPLRef = useRef(0);
  const dPwRef = useRef(0);
  const accRef = useRef(0);
  const schedRef = useRef<{ t: number; dPL: number; dPw: number; label: string; applied: boolean; t_end: number } | null>(null);

  const startData = useMemo(() => {
    const std = standardOperatingPoint(cfg, r2.op);
    const smr = cfg.frequency.smr;
    if (startMode === 'jam' && snapshot) {
      const { point, ok } = hourOperatingPoint(cfg, snapshot.p, snapshot.load);
      if (ok) {
        return {
          point,
          text: `Jam simulasi ${snapshot.label}: beban ${fmt(snapshot.load, 0)} kW, PLTB ${fmt(snapshot.p, 0)} kW, SMR ${fmt(
            point.smr0_kw,
            0
          )} kW (di dalam rentang ${fmt(smr.min_kw, 0)}-${fmt(smr.max_kw, 0)} kW).`,
        };
      }
      return {
        point: std,
        text: `Jam simulasi ${snapshot.label}: beban ${fmt(snapshot.load, 0)} kW - PLTB ${fmt(snapshot.p, 0)} kW = ${fmt(
          snapshot.load - snapshot.p,
          0
        )} kW berada di luar rentang SMR ${fmt(smr.min_kw, 0)}-${fmt(
          smr.max_kw,
          0
        )} kW, jadi SMR tidak punya ruang mengatur. Dipakai titik standar: beban ${fmt(std.L0_kw, 0)} kW, PLTB ${fmt(
          std.Pw0_kw,
          0
        )} kW, SMR ${fmt(std.smr0_kw, 0)} kW.`,
      };
    }
    return {
      point: std,
      text: `Titik standar: beban ${fmt(std.L0_kw, 0)} kW, PLTB ${fmt(std.Pw0_kw, 0)} kW, SMR ${fmt(std.smr0_kw, 0)} kW.`,
    };
  }, [cfg, r2.op, startMode, snapshot]);

  const rebuildLive = useCallback(() => {
    try {
      const sysp = systemParams(cfg, r2.op, startData.point);
      const dists = disturbances(cfg, r2.op, sysp.base_kw, sysp.Pw0_pu * sysp.base_kw);
      const F = cfg.frequency;
      const pid: [number, number, number] = [F.pid_conventional.Kp, F.pid_conventional.Ki, F.pid_conventional.Kd];
      const fop = buildFopidParams(cfg, sysp);
      syspRef.current = sysp;
      distsRef.current = dists;
      liveRef.current = new FreqLive(sysp, {
        'Hanya droop': [0, 0, 0],
        'PID konvensional': pid,
        FOPID: fop,
        'ZOA-PID': zoaGains,
      });
      dPLRef.current = 0;
      dPwRef.current = 0;
      accRef.current = 0;
      schedRef.current = null;
      setLiveRunning(false);
      setScenInfo(
        `FOPID (${fop.method}): Kp=${fop.Kp.toFixed(2)}, Ki=${fop.Ki.toFixed(2)}, Kd=${fop.Kd.toFixed(2)}, λ=${fop.lambda.toFixed(
          2
        )}, μ=${fop.mu.toFixed(2)} | ZOA: Kp=${zoaGains[0].toFixed(2)}, Ki=${zoaGains[1].toFixed(2)}, Kd=${zoaGains[2].toFixed(
          2
        )}. Pilih G1-G4 untuk memulai.`
      );
      setTick((t) => t + 1);
    } catch {
      liveRef.current = null;
    }
  }, [cfg, r2.op, startData.point, zoaGains]);

  useEffect(() => {
    rebuildLive();
  }, [rebuildLive]);

  const feasibilityText = (dPL: number, dPw: number) => {
    const sp = syspRef.current;
    if (!sp) return '';
    const need = (dPL - dPw) * sp.base_kw;
    const lo = sp.dpm_lo * sp.base_kw;
    const hi = sp.dpm_hi * sp.base_kw;
    if (lo - 1e-9 <= need && need <= hi + 1e-9) {
      return `Kebutuhan perubahan daya SMR ${need >= 0 ? '+' : ''}${need.toFixed(1)} kW (batas ${lo.toFixed(0)} s.d. +${hi.toFixed(
        0
      )} kW): masih dalam kapasitas SMR.`;
    }
    return `PERINGATAN: kebutuhan perubahan daya SMR ${need.toFixed(1)} kW melebihi batas (${lo.toFixed(0)} s.d. +${hi.toFixed(
      0
    )} kW). Frekuensi tidak dapat kembali ke 50 Hz karena SMR sudah mentok.`;
  };

  const runScenario = (k: number) => {
    rebuildLive();
    const sp = syspRef.current;
    const lv = liveRef.current;
    if (!sp || !lv) return;
    const d = distsRef.current[k];
    schedRef.current = {
      t: sp.t_d,
      dPL: d.dPL,
      dPw: d.dPw,
      label: d.nama.split(' ')[0],
      applied: false,
      t_end: sp.t_end,
    };
    setScenInfo(`${d.nama}: ${d.kW >= 0 ? '+' : ''}${d.kW.toFixed(1)} kW pada t = ${fmt(sp.t_d, 0)} s.  ${feasibilityText(d.dPL, d.dPw)}`);
    setLiveRunning(true);
  };

  const triggerManual = (key: 'load_up' | 'load_dn' | 'wind_dn' | 'wind_up') => {
    const lv = liveRef.current;
    const sp = syspRef.current;
    if (!lv || !sp) return;
    const parsed = Number(manualKw.trim().replace(',', '.'));
    if (!Number.isFinite(parsed)) {
      setScenInfo('Galat: Besar gangguan harus berupa angka (kW).');
      return;
    }
    const mag = Math.abs(parsed) / sp.base_kw;
    const ratedPu = (cfg.turbine.rated_kw * (cfg.turbine.units ?? 1)) / sp.base_kw;
    let dPL = dPLRef.current;
    let dPw = dPwRef.current;
    let note = '';
    if (key === 'load_up') dPL += mag;
    else if (key === 'load_dn') dPL -= mag;
    else if (key === 'wind_dn') dPw -= mag;
    else if (key === 'wind_up') dPw += mag;

    if (sp.L0_pu + dPL < 0) {
      dPL = -sp.L0_pu;
      note = 'Batas fisik: beban tidak bisa negatif. ';
    }
    if (sp.Pw0_pu + dPw < 0) {
      dPw = -sp.Pw0_pu;
      note = 'Batas fisik: daya PLTB tidak bisa di bawah nol. ';
    }
    if (sp.Pw0_pu + dPw > ratedPu) {
      dPw = ratedPu - sp.Pw0_pu;
      note = 'Batas fisik: daya PLTB tidak bisa melebihi daya nominal. ';
    }
    schedRef.current = null;
    dPLRef.current = dPL;
    dPwRef.current = dPw;
    const labels = { load_up: 'Beban+', load_dn: 'Beban-', wind_dn: 'Angin-', wind_up: 'Angin+' };
    lv.markEvent(labels[key]);
    setScenInfo(`${note}Gangguan neto ${((dPL - dPw) * sp.base_kw).toFixed(1)} kW. ${feasibilityText(dPL, dPw)}`);
    if (!liveRunning) setLiveRunning(true);
    setTick((t) => t + 1);
  };

  // Animation loop for live frequency simulation
  useEffect(() => {
    if (!liveRunning || sub !== 'live') return;
    let rafId = 0;
    let lastT = performance.now();

    const stepLoop = (now: number) => {
      const dtReal = Math.min((now - lastT) / 1000, 0.1);
      lastT = now;
      const lv = liveRef.current;
      const sp = syspRef.current;
      if (lv && sp) {
        accRef.current += (dtReal * liveSpeed) / sp.dt;
        const n = Math.min(Math.floor(accRef.current), 4000);
        accRef.current -= n;
        for (let k = 0; k < n; k++) {
          const sc = schedRef.current;
          if (sc && !sc.applied && lv.t >= sc.t - 1e-12) {
            dPLRef.current = sc.dPL;
            dPwRef.current = sc.dPw;
            lv.markEvent(sc.label);
            sc.applied = true;
          }
          lv.step(dPLRef.current, dPwRef.current);
          if (sc && lv.t >= sc.t_end + 0.5 * sp.dt) {
            setLiveRunning(false);
            setScenInfo((prev) => `${prev}  Selesai (${fmt(sc.t_end, 0)} s).`);
            schedRef.current = null;
            break;
          }
        }
        if (n > 0) setTick((t) => (t + 1) % 1000000);
      }
      rafId = requestAnimationFrame(stepLoop);
    };
    rafId = requestAnimationFrame(stepLoop);
    return () => cancelAnimationFrame(rafId);
  }, [liveRunning, liveSpeed, sub]);

  const lv = liveRef.current;
  const sp = syspRef.current;

  // Prepare live chart arrays
  let xs: number[] = [];
  let xRange: [number, number] = [0, 120];
  const freqSeries: Array<{ name: string; color: string; xs: number[]; ys: number[]; visible?: boolean }> = [];
  const smrSeries: Array<{ name: string; color: string; xs: number[]; ys: number[] }> = [];
  let distYs: number[] = [];
  const points: ScatterPointSpec[] = [];
  const meterVals: Record<string, number> = {};

  if (lv && sp) {
    const win = sp.t_end;
    const x0 = Math.max(0, lv.t - win);
    xRange = [x0, x0 + win];
    const nPts = Math.floor(win / sp.dt) + 2;
    const startIdx = Math.max(0, lv.hist_t.length - nPts);
    xs = lv.hist_t.slice(startIdx);
    const dfSlice = lv.hist_df.slice(startIdx);
    const dpmSlice = lv.hist_dpm.slice(startIdx);

    CONTROLLERS.forEach((c, i) => {
      meterVals[c.name] = sp.f0 + lv.df[i];
      freqSeries.push({
        name: c.name,
        color: c.color,
        xs,
        ys: dfSlice.map((row) => sp.f0 + row[i]),
        visible: c.name === 'Hanya droop' ? showDroop : true,
      });
      if (c.name !== 'Hanya droop') {
        smrSeries.push({
          name: c.name,
          color: c.color,
          xs,
          ys: dpmSlice.map((row) => sp.smr0_kw + row[i] * sp.base_kw),
        });
      }

      if (c.name === 'Hanya droop' && !showDroop) return;
      if (!Number.isNaN(lv.peak_t[i]) && lv.maxdev[i] > 1e-4) {
        points.push({
          x: lv.peak_t[i],
          y: sp.f0 + lv.peak_df[i],
          color: c.color,
          label: lv.peak_df[i] < 0 ? 'turun maks' : 'naik maks',
        });
      }
      if (c.name !== 'Hanya droop') {
        const stt = lv.settlingEstimate(i);
        if (stt !== null && lv.event_t0 !== null && lv.maxdev[i] > 1e-4) {
          points.push({
            x: lv.event_t0 + stt,
            y: sp.f0,
            color: T.GREEN,
            label: `tenang ${fmt(stt, 1)} s`,
          });
        }
      }
    });

    const netKw = (dPLRef.current - dPwRef.current) * sp.base_kw;
    const tFirst = lv.events.length > 0 ? lv.events[0].t : null;
    distYs = xs.map((t) => (tFirst === null || t < tFirst ? 0 : netKw));
  }

  const netKwDisplay = sp ? (dPLRef.current - dPwRef.current) * sp.base_kw : 0;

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

      {sub === 'live' && lv && sp && (
        <div className="flex flex-col gap-3">
          <div className="grid grid-cols-1 lg:grid-cols-[1fr_340px] gap-3">
            {/* Left charts */}
            <div className="flex flex-col gap-2.5">
              <FreqMeterCanvas values={meterVals} controllers={CONTROLLERS} f0={sp.f0} band={sp.band} />
              <LineChartCanvas
                title="Frekuensi sistem"
                unit="Hz"
                series={freqSeries}
                xRange={xRange}
                band={[sp.f0 - sp.band, sp.f0 + sp.band]}
                hlines={[{ value: sp.f0, color: T.SUBTLE }]}
                vlines={lv.events.map((ev) => ({ value: ev.t, color: T.AMBER, label: ev.label }))}
                points={points}
                height={230}
                decimals={2}
              />
              <LineChartCanvas
                title="Daya SMR (absolut) - batas min/maks = asumsi"
                unit="kW"
                series={smrSeries}
                xRange={xRange}
                yRange={[sp.smr_min_kw - 15, sp.smr_max_kw + 15]}
                hlines={[
                  { value: sp.smr_min_kw, color: T.RED, label: 'min' },
                  { value: sp.smr_max_kw, color: T.RED, label: 'maks' },
                ]}
                vlines={lv.events.map((ev) => ({ value: ev.t, color: T.AMBER }))}
                height={150}
                decimals={0}
              />
              <LineChartCanvas
                title="Gangguan neto (beban - angin)"
                unit="kW"
                series={[{ name: 'Gangguan neto', color: T.AMBER, xs, ys: distYs, area: true }]}
                xRange={xRange}
                hlines={[{ value: 0, color: T.SUBTLE }]}
                vlines={lv.events.map((ev) => ({ value: ev.t, color: T.AMBER }))}
                height={110}
                decimals={0}
              />
            </div>

            {/* Right controls & controller cards */}
            <div className="flex flex-col gap-2.5">
              <div className="bg-[#15213b] border border-[#263553] rounded overflow-hidden">
                <div className="h-0.5 bg-[#2dd4bf]" />
                <div className="p-3">
                  <div className="text-[10px] font-bold text-[#8fa1c0] uppercase mb-1.5">
                    Kondisi awal (sebelum gangguan)
                  </div>
                  <div className="flex flex-col gap-1 text-xs">
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="radio"
                        checked={startMode === 'jam'}
                        onChange={() => setStartMode('jam')}
                        className="accent-[#2dd4bf]"
                      />
                      <span>Ikuti jam simulasi</span>
                    </label>
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="radio"
                        checked={startMode === 'standar'}
                        onChange={() => setStartMode('standar')}
                        className="accent-[#2dd4bf]"
                      />
                      <span>Titik standar (SMR di tengah rentang)</span>
                    </label>
                  </div>
                  <div className="text-[11px] text-[#8fa1c0] mt-2 leading-snug">{startData.text}</div>
                </div>
              </div>

              <div className="bg-[#15213b] border border-[#263553] rounded overflow-hidden">
                <div className="h-0.5 bg-[#fbbf24]" />
                <div className="p-3">
                  <div className="text-[10px] font-bold text-[#8fa1c0] uppercase mb-2">
                    Pilih gangguan (terjadi pada detik ke-5)
                  </div>
                  <div className="grid grid-cols-2 gap-1.5">
                    {(['G1 Beban naik', 'G2 Beban turun', 'G3 Angin turun', 'G4 Angin naik'] as const).map((lab, idx) => (
                      <button
                        key={lab}
                        onClick={() => runScenario(idx)}
                        className="px-2 py-2 text-xs font-bold bg-[#1b2a4a] hover:bg-[#263b66] text-[#e8eefb] rounded border border-[#263553] cursor-pointer transition-colors"
                      >
                        {lab}
                      </button>
                    ))}
                  </div>
                  <div className="text-[11px] text-[#fbbf24] mt-2 leading-snug">{scenInfo}</div>

                  <div className="flex items-center justify-between mt-3 pt-2 border-t border-[#263553]">
                    <span className="text-[11px] text-[#8fa1c0]">Tambah gangguan manual (kW):</span>
                    <input
                      type="text"
                      value={manualKw}
                      onChange={(e) => setManualKw(e.target.value)}
                      className="w-16 px-2 py-1 text-xs text-right bg-[#1b2a4a] border border-[#263553] rounded text-[#e8eefb]"
                    />
                  </div>
                  <div className="grid grid-cols-4 gap-1 mt-1.5">
                    {(
                      [
                        ['Beban +', 'load_up'],
                        ['Beban -', 'load_dn'],
                        ['Angin -', 'wind_dn'],
                        ['Angin +', 'wind_up'],
                      ] as const
                    ).map(([lab, key]) => (
                      <button
                        key={key}
                        onClick={() => triggerManual(key)}
                        className="py-1.5 text-[11px] font-bold bg-[#1b2a4a] hover:bg-[#263b66] text-[#e8eefb] rounded border border-[#263553] cursor-pointer"
                      >
                        {lab}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              {(
                [
                  ['PID konvensional', T.ORANGE, 1],
                  ['FOPID (PI^λ D^μ)', T.TEAL, 2],
                  ['ZOA-PID', T.BLUE, 3],
                  ['Hanya droop', T.SUBTLE, 0],
                ] as const
              ).map(([nm, col, idx]) => {
                const dev = Math.abs(lv.df[idx]);
                const stLabel = dev <= sp.band ? 'NORMAL' : dev <= 0.5 ? 'MENYIMPANG' : 'KRITIS';
                const stCol = dev <= sp.band ? T.GREEN : dev <= 0.5 ? T.AMBER : T.RED;
                const stt = lv.settlingEstimate(idx);
                return (
                  <div key={nm} className="bg-[#15213b] border border-[#263553] rounded overflow-hidden">
                    <div className="h-0.5" style={{ backgroundColor: col === T.SUBTLE ? T.MUTED : col }} />
                    <div className="px-3 py-2">
                      <div className="text-[10px] font-bold text-[#8fa1c0] uppercase">{nm}</div>
                      <div className="flex items-center justify-between mt-0.5">
                        <div className="flex items-baseline gap-1.5">
                          <span className="text-xl font-bold text-[#e8eefb]">{fmt(sp.f0 + lv.df[idx], 3)}</span>
                          <span className="text-xs font-bold" style={{ color: col }}>
                            Hz
                          </span>
                        </div>
                        <span
                          className="text-[10px] font-bold px-2 py-0.5 rounded"
                          style={{ backgroundColor: mix(stCol, T.BG, 0.78), color: stCol }}
                        >
                          {stLabel}
                        </span>
                      </div>
                      <div className="text-[11px] text-[#8fa1c0] mt-1 leading-tight">
                        dev. maks {fmt(lv.maxdev[idx], 3)} Hz | naik {fmt(lv.maxpos[idx], 3)} / turun {fmt(lv.maxneg[idx], 3)} Hz
                        <br />
                        ITAE {fmt(lv.itae[idx], 2)} | IAE {fmt(lv.iae[idx], 2)} | tenang {stt === null ? '-' : `${fmt(stt, 1)} s`}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Bottom live bar */}
          <div className="flex flex-wrap items-center justify-between gap-3 bg-[#0f1830] border border-[#263553] rounded px-3 py-2">
            <div className="flex flex-wrap items-center gap-2.5">
              <button
                onClick={() => setLiveRunning((r) => !r)}
                className="flex items-center gap-1.5 px-3.5 py-1.5 rounded text-xs font-bold bg-[#2dd4bf] text-[#04211d] hover:bg-[#5eead4] cursor-pointer"
              >
                {liveRunning ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                {liveRunning ? 'Jeda' : 'Mulai'}
              </button>
              <button
                onClick={() => {
                  rebuildLive();
                  setScenInfo('Direset ke kondisi tunak 50 Hz. Pilih G1-G4.');
                }}
                className="flex items-center gap-1 px-3 py-1.5 rounded text-xs font-semibold bg-[#1b2a4a] hover:bg-[#263b66] text-[#e8eefb] cursor-pointer"
              >
                <RotateCcw className="w-3.5 h-3.5" /> Reset
              </button>
              <label className="text-xs text-[#8fa1c0] ml-2">Kecepatan:</label>
              <select
                value={liveSpeed}
                onChange={(e) => setLiveSpeed(Number(e.target.value))}
                className="bg-[#1b2a4a] border border-[#263553] rounded px-2 py-1 text-xs text-[#e8eefb]"
              >
                {LIVE_SPEEDS.map((s) => (
                  <option key={s.label} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
              <label className="flex items-center gap-1.5 text-xs text-[#e8eefb] ml-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={showDroop}
                  onChange={(e) => setShowDroop(e.target.checked)}
                  className="accent-[#2dd4bf]"
                />
                tampilkan 'hanya droop'
              </label>
            </div>
            <div className="flex items-center gap-4">
              <span className="text-[11px] text-[#5d6f90] hidden xl:inline">
                Model akademik; H, D, T, droop, rentang SMR = asumsi.
              </span>
              <span className="text-xs font-bold text-[#2dd4bf]">
                t = {fmt(lv.t, 1)} s | gangguan neto {netKwDisplay >= 0 ? '+' : ''}
                {fmt(netKwDisplay, 1)} kW
              </span>
            </div>
          </div>
        </div>
      )}

      {sub === 'eight' && (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
          {r3.dists.map((d, j) => (
            <LineChartCanvas
              key={d.nama}
              title={`${d.nama} (${d.kW >= 0 ? '+' : ''}${fmt(d.kW, 1)} kW)`}
              unit="Hz"
              xLabel="Waktu (s)"
              series={[
                { name: 'Hanya droop', color: T.SUBTLE, xs: r3.trNone.t, ys: r3.trNone.df[j].map((v) => r3.sysp.f0 + v) },
                {
                  name: `PID (Kp=${r3.pid0[0].toFixed(2)}, Ki=${r3.pid0[1].toFixed(2)}, Kd=${r3.pid0[2].toFixed(2)})`,
                  color: T.ORANGE,
                  xs: r3.trPid.t,
                  ys: r3.trPid.df[j].map((v) => r3.sysp.f0 + v),
                },
                {
                  name: `FOPID (λ=${r3.fopidParams.lambda.toFixed(2)}, μ=${r3.fopidParams.mu.toFixed(2)})`,
                  color: T.TEAL,
                  xs: r3.trFopid.t,
                  ys: r3.trFopid.df[j].map((v) => r3.sysp.f0 + v),
                },
                {
                  name: `ZOA-PID (Kp=${(r3.zoaBest?.[0] ?? 0).toFixed(2)}, Ki=${(r3.zoaBest?.[1] ?? 0).toFixed(2)}, Kd=${(
                    r3.zoaBest?.[2] ?? 0
                  ).toFixed(2)})`,
                  color: T.BLUE,
                  xs: r3.trZoa.t,
                  ys: r3.trZoa.df[j].map((v) => r3.sysp.f0 + v),
                },
              ]}
              band={[r3.sysp.f0 - r3.sysp.band, r3.sysp.f0 + r3.sysp.band]}
              hlines={[{ value: r3.sysp.f0, color: T.MUTED }]}
              vlines={[{ value: r3.sysp.t_d, color: T.MUTED }]}
              height={240}
              decimals={2}
            />
          ))}
        </div>
      )}

      {sub === 'smr' && (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
          {r3.dists.map((d, j) => (
            <LineChartCanvas
              key={d.nama}
              title={`Perubahan daya SMR, ${d.nama}`}
              unit="kW"
              xLabel="Waktu (s)"
              series={[
                {
                  name: 'PID konvensional',
                  color: T.ORANGE,
                  xs: r3.trPid.t,
                  ys: r3.trPid.dpm[j].map((v) => v * r3.sysp.base_kw),
                },
                {
                  name: 'FOPID',
                  color: T.TEAL,
                  xs: r3.trFopid.t,
                  ys: r3.trFopid.dpm[j].map((v) => v * r3.sysp.base_kw),
                },
                {
                  name: 'ZOA-PID',
                  color: T.BLUE,
                  xs: r3.trZoa.t,
                  ys: r3.trZoa.dpm[j].map((v) => v * r3.sysp.base_kw),
                },
              ]}
              height={240}
              decimals={1}
            />
          ))}
        </div>
      )}

      {sub === 'conv' && (
        <div>
          {r3.conv && r3.conv.length > 0 ? (
            <LineChartCanvas
              title="Konvergensi ZOA (jumlah ITAE empat gangguan)"
              unit="ITAE total"
              xLabel="Iterasi"
              series={[
                {
                  name: 'ZOA (run terbaik)',
                  color: T.BLUE,
                  xs: r3.conv.map((c) => c.Iterasi),
                  ys: r3.conv.map((c) => c.ITAE_total_terbaik),
                },
              ]}
              hlines={
                r3.rsBest !== null ? [{ value: r3.rsBest, color: T.AMBER, label: 'Pencarian acak (validasi)' }] : []
              }
              height={320}
              decimals={3}
            />
          ) : (
            <div className="p-8 text-center text-sm text-[#8fa1c0] bg-[#15213b] border border-[#263553] rounded">
              Belum ada data konvergensi. Klik 'Optimasi ulang ZOA saja' di panel kiri untuk melihat kurva konvergensi.
            </div>
          )}
        </div>
      )}

      {sub === 'bars' && (
        <div className="grid grid-cols-1 xl:grid-cols-3 gap-3">
          {(['Deviasi_maks_Hz', 'ITAE', 'IAE'] as const).map((k) => {
            const titles = {
              Deviasi_maks_Hz: 'Deviasi frekuensi maksimum (Hz)',
              ITAE: 'ITAE (4 gangguan)',
              IAE: 'IAE (4 gangguan)',
            };
            const pidVals = r3.comp.filter((r) => r.Pengendali === 'PID konvensional').map((r) => r[k]);
            const fopVals = r3.comp.filter((r) => r.Pengendali === 'FOPID').map((r) => r[k]);
            const zoaVals = r3.comp.filter((r) => r.Pengendali === 'ZOA-PID').map((r) => r[k]);
            return (
              <BarChartCanvas
                key={k}
                title={titles[k]}
                labels={[...SCEN_SHORT]}
                groups={[
                  { name: 'PID konvensional', color: T.ORANGE, values: pidVals },
                  { name: 'FOPID', color: T.TEAL, values: fopVals },
                  { name: 'ZOA-PID', color: T.BLUE, values: zoaVals },
                ]}
                height={280}
                decimals={k === 'Deviasi_maks_Hz' ? 3 : 2}
              />
            );
          })}
        </div>
      )}

      {sub === 't_comp' && (
        <DataTable
          rows={r3.comp.map((r) => ({
            Pengendali: r.Pengendali,
            Gangguan: r.Gangguan,
            Besar_gangguan_kW: r.Besar_gangguan_kW,
            Deviasi_maks_Hz: r.Deviasi_maks_Hz,
            Overshoot_Hz: r.Overshoot_Hz,
            Undershoot_Hz: r.Undershoot_Hz,
            Settling_time_s: r.Settling_time_s,
            ITAE: r.ITAE,
            IAE: r.IAE,
            ISE: r.ISE,
            Std_dPm_pu: r.Std_dPm_pu,
            Dalam_batas_output_SMR: r.Dalam_batas_output_SMR,
          }))}
          decimals={4}
          note="Indikator kinerja 12 pengujian (4 gangguan x 3 pengendali: PID konvensional, FOPID, dan ZOA-PID) dari titik operasi standar."
        />
      )}

      {sub === 't_par' && (
        <DataTable
          rows={r3.params as unknown as Array<Record<string, unknown>>}
          decimals={4}
          note="Gain PID awal = nilai manual (asumsi); FOPID memakai orde integral λ dan orde derivatif μ pecahan."
        />
      )}
    </div>
  );
};
