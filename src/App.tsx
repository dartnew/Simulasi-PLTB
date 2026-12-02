import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  BarChart3,
  Cpu,
  Download,
  Home,
  PanelLeftClose,
  PanelLeftOpen,
  Pause,
  Play,
  RotateCcw,
  Wind,
  Zap,
} from 'lucide-react';
import { ArcGauge } from './components/ArcGauge';
import { LineChartCanvas } from './components/Charts';
import { EnergyTab } from './components/EnergyTab';
import { FreqTab } from './components/FreqTab';
import { LoadTab } from './components/LoadTab';
import { PlantDiagram } from './components/PlantDiagram';
import { ResultsTab } from './components/ResultsTab';
import { TurbineScene } from './components/TurbineScene';
import {
  cloneConfig,
  DEFAULT_CONFIG,
  DEFAULT_ZOA,
  formatParam,
  getPath,
  MAIN_SCENARIO,
  PARAMS,
  SimConfig,
  SPEEDS,
  START_DEFAULT,
  validateAndBuildConfig,
} from './sim/config';
import { loadDataset, LoadedDataset } from './sim/dataLoader';
import { FopidMethod } from './sim/fopid';
import { M1Result, runM1 } from './sim/m1WindEnergy';
import { M2Result, runM2 } from './sim/m2LoadOperation';
import { M3Result, quickEval, runM3OptimizeAsync } from './sim/m3Frequency';
import { Playback, PlaybackState, WindowSeries } from './sim/playback';
import { fmt, formatWitaLabel, mix, T } from './sim/theme';

type MainTabId = 'home' | 'sim' | 'energy' | 'load' | 'freq' | 'out';

const TABS: Array<{ id: MainTabId; label: string; icon: React.ReactNode }> = [
  { id: 'home', label: 'Beranda', icon: <Home className="w-3.5 h-3.5" /> },
  { id: 'sim', label: 'Simulasi', icon: <Wind className="w-3.5 h-3.5" /> },
  { id: 'energy', label: 'Energi', icon: <Zap className="w-3.5 h-3.5" /> },
  { id: 'load', label: 'Beban', icon: <BarChart3 className="w-3.5 h-3.5" /> },
  { id: 'freq', label: 'Frekuensi', icon: <Activity className="w-3.5 h-3.5" /> },
  { id: 'out', label: 'Hasil (opsional)', icon: <Download className="w-3.5 h-3.5" /> },
];

function buildInitialRawParams(cfg: SimConfig): Record<string, string> {
  const rec: Record<string, string> = {};
  for (const p of PARAMS) {
    rec[p.path] = formatParam(getPath(cfg, p.path));
  }
  return rec;
}

export function App() {
  const [activeTab, setActiveTab] = useState<MainTabId>('home');
  const [sidebarOpen, setSidebarOpen] = useState(true);

  const [cfg, setCfg] = useState<SimConfig>(() => cloneConfig(DEFAULT_CONFIG));
  const [paramInputs, setParamInputs] = useState<Record<string, string>>(() => buildInitialRawParams(DEFAULT_CONFIG));
  const [fopidMethod, setFopidMethod] = useState<FopidMethod>(DEFAULT_CONFIG.frequency.fopid.method);
  const [paramError, setParamError] = useState<string | null>(null);

  const [busy, setBusy] = useState(true);
  const [chipState, setChipState] = useState<{ text: string; color: string }>({ text: 'MEMUAT', color: T.AMBER });
  const [statusText, setStatusText] = useState('Memuat data angin NASA POWER (2001-2025)...');
  const [progressPct, setProgressPct] = useState<number>(15);

  const [dataset, setDataset] = useState<LoadedDataset | null>(null);
  const [r1, setR1] = useState<M1Result | null>(null);
  const [r2, setR2] = useState<M2Result | null>(null);
  const [r3, setR3] = useState<M3Result | null>(null);
  const [r3Official, setR3Official] = useState(false);
  const [zoaGains, setZoaGains] = useState<[number, number, number]>(DEFAULT_ZOA);
  const [logs, setLogs] = useState<string[]>(['Memulai aplikasi simulasi PLTB Pulau Semau...']);

  // Playback state & refs
  const pbRef = useRef<Playback | null>(null);
  const pbStateRef = useRef<PlaybackState | null>(null);
  const pbAngleRef = useRef<number>(0);
  const [pbPlaying, setPbPlaying] = useState(true);
  const [pbSpeed, setPbSpeed] = useState(24);
  const [jumpInput, setJumpInput] = useState(START_DEFAULT);
  const [jumpError, setJumpError] = useState<string | null>(null);
  const [pbTick, setPbTick] = useState(0);
  const [freqSnapshot, setFreqSnapshot] = useState<{ p: number; load: number; label: string } | null>(null);

  const appendLog = useCallback((msg: string) => {
    setLogs((prev) => {
      const next = [...prev, msg];
      return next.length > 500 ? next.slice(next.length - 500) : next;
    });
  }, []);

  const buildPlayback = useCallback(
    (newCfg: SimConfig, res1: M1Result, res2: M2Result) => {
      const oldPos = pbRef.current?.pos ?? null;
      const wasPlaying = pbRef.current ? pbRef.current.playing : true;
      const smr = newCfg.frequency.smr;
      const pb = new Playback(
        res1.scen[MAIN_SCENARIO].v,
        res1.scen[MAIN_SCENARIO].p,
        res2.profile,
        newCfg.turbine,
        newCfg.data.utc_offset_hours,
        smr.min_kw,
        smr.max_kw
      );
      pb.speed = pbSpeed;
      if (oldPos !== null) {
        pb.pos = oldPos;
        pb.startPos = oldPos;
      } else {
        pb.seekDate(START_DEFAULT);
      }
      pb.playing = wasPlaying;
      pbRef.current = pb;
      const st = pb.state();
      pbStateRef.current = st;
      pbAngleRef.current = pb.angle;
      setPbPlaying(pb.playing);
      setFreqSnapshot({
        p: st.p,
        load: st.load,
        label: `${formatWitaLabel(st.ts_utc_ms, newCfg.data.utc_offset_hours)} WITA`,
      });
      setPbTick((t) => t + 1);
    },
    [pbSpeed]
  );

  // Startup load
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        setStatusText('Mengunduh data angin NASA POWER Semau (2001-2025) ...');
        setProgressPct(25);
        const ds = await loadDataset();
        if (cancelled) return;
        setDataset(ds);

        setStatusText('Menghitung Modul 1 & Modul 2 ...');
        setProgressPct(65);
        await new Promise((r) => setTimeout(r, 10));

        const initCfg = cloneConfig(DEFAULT_CONFIG);
        const res1 = runM1(initCfg, ds.wscU16, ds.checks, appendLog);
        const res2 = runM2(initCfg, res1, ds.defaultLoadProfile, appendLog);
        const zoaTuple: [number, number, number] = ds.defaultZoa.params[1]
          ? [
              Number(ds.defaultZoa.params[1].Kp),
              Number(ds.defaultZoa.params[1].Ki),
              Number(ds.defaultZoa.params[1].Kd),
            ]
          : DEFAULT_ZOA;
        const res3 = quickEval(initCfg, res2.op, zoaTuple, ds.defaultZoa);

        if (cancelled) return;
        setR1(res1);
        setR2(res2);
        setR3(res3);
        setZoaGains(zoaTuple);
        setR3Official(false);
        buildPlayback(initCfg, res1, res2);

        setBusy(false);
        setProgressPct(0);
        setChipState({ text: 'SIAP', color: T.GREEN });
        setStatusText("Siap. Tekan 'Putar' di tab Simulasi, atau buka tab Frekuensi untuk menguji gangguan.");
      } catch (err) {
        if (cancelled) return;
        const msg = err instanceof Error ? err.message : String(err);
        appendLog(`GALAT saat memuat data: ${msg}`);
        setBusy(false);
        setChipState({ text: 'GALAT', color: T.RED });
        setStatusText(`Galat: ${msg}`);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [appendLog, buildPlayback]);

  // Shared animation tick loop
  useEffect(() => {
    let rafId = 0;
    let lastT = performance.now();
    let frame = 0;

    const tick = (now: number) => {
      const dt = Math.min((now - lastT) / 1000, 0.1);
      lastT = now;
      frame++;
      const pb = pbRef.current;
      if (pb && activeTab !== 'freq') {
        if (pb.playing) {
          const st = pb.advance(dt);
          pbStateRef.current = st;
          pbAngleRef.current = pb.angle;
          if (frame % 3 === 0) {
            setPbTick((t) => (t + 1) % 1000000);
          }
        }
      }
      rafId = requestAnimationFrame(tick);
    };
    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
  }, [activeTab]);

  // Tab switch handling (pause playback & snapshot when entering Frekuensi)
  const handleTabChange = (nextTab: MainTabId) => {
    if (nextTab === 'freq' && activeTab !== 'freq' && pbRef.current) {
      if (pbRef.current.playing) {
        pbRef.current.playing = false;
        setPbPlaying(false);
      }
      const st = pbRef.current.state();
      pbStateRef.current = st;
      setFreqSnapshot({
        p: st.p,
        load: st.load,
        label: `${formatWitaLabel(st.ts_utc_ms, cfg.data.utc_offset_hours)} WITA`,
      });
    }
    setActiveTab(nextTab);
  };

  // Parameter actions
  const handleApplyAndRun = async () => {
    if (busy || !dataset) return;
    setParamError(null);
    let parsed: { cfg: SimConfig; groups: Set<'m12' | 'm3'> };
    try {
      parsed = validateAndBuildConfig(cfg, paramInputs);
    } catch (err) {
      setParamError(err instanceof Error ? err.message : String(err));
      return;
    }
    if (fopidMethod !== cfg.frequency.fopid.method) {
      parsed.groups.add('m3');
    }
    parsed.cfg.frequency.fopid.method = fopidMethod;
    if (parsed.groups.size === 0) {
      setStatusText('Tidak ada parameter yang berubah.');
      return;
    }
    const nextCfg = parsed.cfg;
    const doM12 = parsed.groups.has('m12');
    setCfg(nextCfg);
    setBusy(true);
    setChipState({ text: 'BEKERJA', color: T.AMBER });
    setStatusText(`Menghitung ulang (${doM12 ? 'energi, beban, ' : ''}optimasi ZOA)...`);
    setProgressPct(5);
    appendLog(`\n>>> Menghitung ulang (${doM12 ? 'Modul 1-2 + ' : ''}Optimasi ZOA Modul 3)`);

    try {
      let curR1 = r1!;
      let curR2 = r2!;
      if (doM12) {
        await new Promise((r) => setTimeout(r, 10));
        curR1 = runM1(nextCfg, dataset.wscU16, dataset.checks, appendLog);
        curR2 = runM2(nextCfg, curR1, dataset.defaultLoadProfile, appendLog);
        setR1(curR1);
        setR2(curR2);
        buildPlayback(nextCfg, curR1, curR2);
      }
      const curR3 = await runM3OptimizeAsync(
        nextCfg,
        curR2.op,
        (pct, txt) => {
          setProgressPct(pct);
          setStatusText(txt);
        },
        appendLog
      );
      setR3(curR3);
      if (curR3.zoaBest) setZoaGains(curR3.zoaBest);
      setR3Official(true);
      setChipState({ text: 'SIAP', color: T.GREEN });
      setStatusText('Perhitungan ulang selesai.');
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setParamError(msg);
      appendLog(`GALAT: ${msg}`);
      setChipState({ text: 'GALAT', color: T.RED });
    } finally {
      setBusy(false);
      setProgressPct(0);
    }
  };

  const handleRunZoaOnly = async () => {
    if (busy || !r2) return;
    setParamError(null);
    let parsed: { cfg: SimConfig; groups: Set<'m12' | 'm3'> };
    try {
      parsed = validateAndBuildConfig(cfg, paramInputs);
    } catch (err) {
      setParamError(err instanceof Error ? err.message : String(err));
      return;
    }
    parsed.cfg.frequency.fopid.method = fopidMethod;
    const nextCfg = parsed.cfg;
    setCfg(nextCfg);
    setBusy(true);
    setChipState({ text: 'BEKERJA', color: T.AMBER });
    setStatusText('Optimasi ulang ZOA...');
    appendLog('\n>>> Optimasi ulang ZOA');
    try {
      const curR3 = await runM3OptimizeAsync(
        nextCfg,
        r2.op,
        (pct, txt) => {
          setProgressPct(pct);
          setStatusText(txt);
        },
        appendLog
      );
      setR3(curR3);
      if (curR3.zoaBest) setZoaGains(curR3.zoaBest);
      setR3Official(true);
      setChipState({ text: 'SIAP', color: T.GREEN });
      setStatusText('Optimasi ZOA selesai.');
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setParamError(msg);
      appendLog(`GALAT: ${msg}`);
    } finally {
      setBusy(false);
      setProgressPct(0);
    }
  };

  const handleResetParams = () => {
    const def = cloneConfig(DEFAULT_CONFIG);
    setParamInputs(buildInitialRawParams(def));
    setFopidMethod(def.frequency.fopid.method);
    setParamError(null);
    setStatusText("Parameter dikembalikan ke nilai bawaan. Klik 'Terapkan & hitung' untuk menghitung ulang.");
  };

  // Playback controls
  const togglePlay = () => {
    const pb = pbRef.current;
    if (!pb) return;
    pb.playing = !pb.playing;
    setPbPlaying(pb.playing);
  };

  const restartPlay = () => {
    const pb = pbRef.current;
    if (!pb) return;
    pb.seekFraction(0);
    const st = pb.state();
    pbStateRef.current = st;
    setPbTick((t) => t + 1);
  };

  const jumpToDate = () => {
    const pb = pbRef.current;
    if (!pb) return;
    if (!pb.seekDate(jumpInput)) {
      setJumpError('Format tanggal harus YYYY-MM-DD, mis. 2024-07-01.');
      return;
    }
    setJumpError(null);
    const st = pb.state();
    pbStateRef.current = st;
    setPbTick((t) => t + 1);
  };

  const handleSlider = (frac: number) => {
    const pb = pbRef.current;
    if (!pb) return;
    pb.seekFraction(frac);
    const st = pb.state();
    pbStateRef.current = st;
    setPbTick((t) => t + 1);
  };

  const handleSpeedChange = (spd: number) => {
    setPbSpeed(spd);
    if (pbRef.current) pbRef.current.speed = spd;
  };

  // Derived playback window data for active frame
  const pb = pbRef.current;
  const st = pbStateRef.current;
  const winHours = Math.min(Math.max(pbSpeed * 12.0, 36.0), 24.0 * 120);
  const winUnit = winHours <= 72 ? 'jam' : 'hari';
  const winDiv = winHours <= 72 ? 1.0 : 24.0;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const pbWin: WindowSeries | null = useMemo(() => (pb ? pb.window(winHours, 200) : null), [pb, pbTick, winHours]);
  const pbMonthly = useMemo(
    () => (pb && st ? pb.monthlyEnergy(new Date(st.ts_utc_ms).getUTCFullYear()) : { vals: new Array(12).fill(0), cur: -1 }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [pb, pbTick]
  );
  const monthVmax = useMemo(() => {
    if (!r1) return 200;
    return Math.max(Math.max(...r1.monthlySeries.map((m) => m.mwh)) * 1.1, 10);
  }, [r1]);

  // KPI metrics for Home tab
  const s2Row = r1?.dfScen[0];
  const hyb = r2?.hybSummary;
  const itaePid = r3 ? r3.comp.filter((r) => r.Pengendali === 'PID konvensional').reduce((a, b) => a + b.ITAE, 0) : 0;
  const itaeFopid = r3 ? r3.comp.filter((r) => r.Pengendali === 'FOPID').reduce((a, b) => a + b.ITAE, 0) : 0;
  const itaeZoa = r3 ? r3.comp.filter((r) => r.Pengendali === 'ZOA-PID').reduce((a, b) => a + b.ITAE, 0) : 0;

  // Group params by section
  const paramSections = useMemo(() => {
    const groups: Array<{ section: string; items: typeof PARAMS }> = [];
    for (const p of PARAMS) {
      let grp = groups.find((g) => g.section === p.section);
      if (!grp) {
        grp = { section: p.section, items: [] };
        groups.push(grp);
      }
      grp.items.push(p);
    }
    return groups;
  }, []);

  const simXs = pbWin ? pbWin.x.map((x) => x / winDiv) : [];
  const modeGaugeColor = st
    ? { stop: T.MUTED, run: T.GREEN, rated: T.AMBER, cutout: T.RED }[st.mode]
    : T.GREEN;

  return (
    <div className="h-screen w-screen overflow-hidden flex flex-col bg-[#0a1120] text-[#e8eefb]">
      {/* Header */}
      <header className="h-14 shrink-0 bg-[#0f1830] border-b border-[#263553] flex items-center justify-between pr-4">
        <div className="flex items-center h-full">
          <div className="w-1.5 h-full bg-[#2dd4bf]" />
          <button
            onClick={() => setSidebarOpen((o) => !o)}
            title={sidebarOpen ? 'Sembunyikan panel parameter' : 'Tampilkan panel parameter'}
            className="ml-2.5 p-1.5 rounded hover:bg-[#1b2a4a] text-[#8fa1c0] hover:text-[#e8eefb] cursor-pointer"
          >
            {sidebarOpen ? <PanelLeftClose className="w-4 h-4" /> : <PanelLeftOpen className="w-4 h-4" />}
          </button>
          <div className="ml-3">
            <h1 className="text-sm sm:text-base font-bold tracking-wide text-[#e8eefb] leading-tight">
              PLTB PULAU SEMAU
            </h1>
            <p className="text-[11px] text-[#8fa1c0] hidden md:block">
              Simulasi terintegrasi &nbsp;|&nbsp; PLTB EWT DW61 900 kW &nbsp;|&nbsp; hub 69 m &nbsp;|&nbsp; SMR pendukung &nbsp;|&nbsp; kestabilan frekuensi
            </p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <div className="text-xs sm:text-sm font-bold text-[#2dd4bf] hidden sm:block">
            Waktu simulasi:{' '}
            {st ? `${formatWitaLabel(st.ts_utc_ms, cfg.data.utc_offset_hours)} WITA ${pbPlaying ? '▶' : '⏸'}` : '-'}
          </div>
          <span
            className="px-2.5 py-1 rounded text-[11px] font-bold tracking-wide"
            style={{ backgroundColor: mix(chipState.color, T.BG, 0.78), color: chipState.color }}
          >
            {chipState.text}
          </span>
        </div>
      </header>

      {/* Main Workspace */}
      <div className="flex-1 flex min-h-0">
        {/* Left Sidebar: PARAMETER */}
        {sidebarOpen && (
          <aside className="w-[300px] shrink-0 bg-[#0f1830] border-r border-[#263553] flex flex-col min-h-0">
            <div className="px-4 pt-3 pb-2 shrink-0">
              <div className="text-xs font-bold text-[#2dd4bf] tracking-wider">PARAMETER</div>
              <div className="mt-2 p-2.5 bg-[#15213b] border border-[#263553] rounded">
                <div className="text-[10px] font-bold text-[#8fa1c0]">DIKUNCI</div>
                <div className="text-xs text-[#e8eefb] mt-0.5 leading-snug">
                  EWT DW61 &nbsp;|&nbsp; hub 69 m &nbsp;|&nbsp; vegtype_7
                  <br />
                  Data angin NASA POWER (WSC) 2001-2025
                </div>
              </div>
              <div className="text-[11px] text-[#5d6f90] mt-1.5">Nilai bertanda (asumsi) bukan data aktual.</div>
            </div>

            <div className="flex-1 overflow-y-auto px-3 pb-3">
              {paramSections.map((sec) => (
                <div key={sec.section} className="mt-3">
                  <div className="text-[10px] font-bold text-[#2dd4bf] uppercase pb-1 border-b border-[#263553]">
                    {sec.section}
                  </div>
                  <div className="flex flex-col gap-1.5 mt-2">
                    {sec.items.map((p) => (
                      <div key={p.path} className="flex items-center justify-between gap-2">
                        <label className="text-xs text-[#e8eefb] truncate" title={p.label}>
                          {p.label}
                        </label>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <input
                            type="text"
                            value={paramInputs[p.path] ?? ''}
                            onChange={(e) =>
                              setParamInputs((prev) => ({
                                ...prev,
                                [p.path]: e.target.value,
                              }))
                            }
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') handleApplyAndRun();
                            }}
                            className="w-16 px-1.5 py-1 text-xs text-right bg-[#1b2a4a] text-[#e8eefb] border border-[#263553] focus:border-[#2dd4bf] outline-none rounded"
                          />
                          <span className="text-[10px] text-[#5d6f90] w-9 truncate">{p.unit}</span>
                        </div>
                      </div>
                    ))}
                    {sec.section.startsWith('Kontroler FOPID') && (
                      <div className="flex items-center justify-between gap-2 mt-1">
                        <label className="text-xs text-[#e8eefb] truncate" title="Metode aproksimasi numerik FOPID">
                          Aproksimasi
                        </label>
                        <select
                          value={fopidMethod}
                          onChange={(e) => setFopidMethod(e.target.value as FopidMethod)}
                          className="w-[140px] px-1.5 py-1 text-[11px] bg-[#1b2a4a] text-[#e8eefb] border border-[#263553] focus:border-[#2dd4bf] outline-none rounded"
                        >
                          <option value="grunwald_letnikov">Grünwald–Letnikov</option>
                          <option value="oustaloup">Oustaloup (Tustin)</option>
                        </select>
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>

            <div className="p-3 border-t border-[#263553] shrink-0 flex flex-col gap-1.5">
              {paramError && (
                <div className="p-2 text-[11px] bg-[#f87171]/15 border border-[#f87171]/40 text-[#f87171] rounded leading-snug">
                  {paramError}
                </div>
              )}
              <button
                onClick={handleApplyAndRun}
                disabled={busy}
                className="w-full py-2 rounded text-xs font-bold bg-[#2dd4bf] text-[#04211d] hover:bg-[#5eead4] disabled:opacity-40 cursor-pointer transition-colors"
              >
                Terapkan & hitung
              </button>
              <button
                onClick={handleRunZoaOnly}
                disabled={busy || !r2}
                className="w-full py-1.5 rounded text-xs font-semibold bg-[#1b2a4a] hover:bg-[#263b66] text-[#e8eefb] border border-[#263553] disabled:opacity-40 cursor-pointer transition-colors flex items-center justify-center gap-1.5"
              >
                <Cpu className="w-3.5 h-3.5 text-[#60a5fa]" />
                Optimasi ulang ZOA saja
              </button>
              <button
                onClick={handleResetParams}
                disabled={busy}
                className="w-full py-1.5 rounded text-xs font-semibold bg-[#15213b] hover:bg-[#1b2a4a] text-[#8fa1c0] hover:text-[#e8eefb] border border-[#263553] disabled:opacity-40 cursor-pointer transition-colors"
              >
                Kembalikan ke bawaan
              </button>
            </div>
          </aside>
        )}

        {/* Right Content Area */}
        <main className="flex-1 flex flex-col min-w-0 min-h-0">
          {/* Top Notebook Tabs */}
          <nav className="flex items-center gap-1 px-3 pt-2 bg-[#0a1120] border-b border-[#263553] overflow-x-auto shrink-0">
            {TABS.map((t) => (
              <button
                key={t.id}
                onClick={() => handleTabChange(t.id)}
                className={`flex items-center gap-1.5 px-4 py-2 text-xs font-bold rounded-t transition-colors whitespace-nowrap cursor-pointer ${
                  activeTab === t.id
                    ? 'bg-[#1b2a4a] text-[#2dd4bf] border-t border-x border-[#263553]'
                    : 'bg-[#0f1830] text-[#8fa1c0] hover:text-[#e8eefb]'
                }`}
              >
                {t.icon}
                {t.label}
              </button>
            ))}
          </nav>

          {/* Tab Body */}
          <div className="flex-1 overflow-y-auto p-3">
            {/* TAB: BERANDA */}
            {activeTab === 'home' && (
              <div className="flex flex-col gap-3">
                <div className="bg-[#15213b] border border-[#263553] rounded overflow-hidden">
                  <div className="h-[3px] bg-[#2dd4bf]" />
                  <div className="p-4">
                    <h2 className="text-lg font-bold text-[#e8eefb]">
                      Dari data angin per jam sampai kestabilan frekuensi
                    </h2>
                    <p className="text-xs sm:text-sm text-[#8fa1c0] mt-1 leading-relaxed max-w-5xl">
                      PLTB EWT DW61 (900 kW) bersama SMR pendukung melayani beban Pulau Semau. Semua grafik per jam bergerak pada satu waktu simulasi; kestabilan frekuensi diuji per detik dengan PID konvensional, FOPID (PI^λ D^μ), dan ZOA-PID.
                    </p>
                  </div>
                </div>

                {/* 6 KPIs */}
                <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-2.5">
                  {[
                    {
                      title: 'CAPACITY FACTOR PLTB',
                      value: s2Row ? fmt(s2Row.Capacity_factor_persen, 2) : '-',
                      unit: '%',
                      color: T.GREEN,
                      note: '69 m, vegtype_7, EWT DW61',
                    },
                    {
                      title: 'ENERGI PLTB PER TAHUN',
                      value: s2Row ? fmt(s2Row.Energi_tahunan_rata2_MWh, 0) : '-',
                      unit: 'MWh',
                      color: T.TEAL,
                      note: 'BRUTO, tanpa rugi-rugi',
                    },
                    {
                      title: 'ENERGI BEBAN TERLAYANI',
                      value: hyb ? fmt(hyb.beban_terlayani_persen, 1) : '-',
                      unit: '%',
                      color: T.BLUE,
                      note: 'PLTB + SMR, tanpa BESS',
                    },
                    {
                      title: 'JAM SURPLUS',
                      value: hyb ? fmt(hyb.jam_surplus_persen, 1) : '-',
                      unit: '%',
                      color: T.AMBER,
                      note: 'pasokan > beban (SMR di batas bawah)',
                    },
                    {
                      title: 'BEBAN TINGGI TERLAYANI',
                      value: hyb ? fmt(hyb.jam_beban_tinggi_terlayani_persen, 1) : '-',
                      unit: '%',
                      color: T.ORANGE,
                      note: 'jam beban persentil-95 tanpa defisit',
                    },
                    {
                      title: 'ITAE FOPID / ZOA / PID',
                      value: r3 ? `${fmt(itaeFopid, 1)} | ${fmt(itaeZoa, 1)} | ${fmt(itaePid, 1)}` : '-',
                      unit: '',
                      color: T.PURPLE,
                      note: 'FOPID vs ZOA-PID vs PID awal' + (r3Official ? '' : ' (gain ZOA tersimpan)'),
                    },
                  ].map((k) => (
                    <div key={k.title} className="bg-[#15213b] border border-[#263553] rounded overflow-hidden flex flex-col">
                      <div className="h-0.5" style={{ backgroundColor: k.color }} />
                      <div className="p-3 flex-1 flex flex-col justify-between">
                        <div className="text-[10px] font-bold text-[#8fa1c0]">{k.title}</div>
                        <div className="flex items-baseline gap-1.5 my-1">
                          <span className="text-xl font-bold text-[#e8eefb]">{k.value}</span>
                          {k.unit && (
                            <span className="text-xs font-bold" style={{ color: k.color }}>
                              {k.unit}
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-[#5d6f90] leading-tight">{k.note}</div>
                      </div>
                    </div>
                  ))}
                </div>

                {/* Two Info Cards */}
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                  <div className="bg-[#15213b] border border-[#263553] rounded overflow-hidden">
                    <div className="h-0.5 bg-[#2dd4bf]" />
                    <div className="p-4">
                      <div className="text-xs font-bold text-[#8fa1c0] uppercase mb-2">Cara memakai</div>
                      <ol className="text-xs sm:text-sm text-[#e8eefb] space-y-1.5 list-decimal list-inside">
                        <li>Data angin NASA POWER 2001-2025 dimuat otomatis saat aplikasi dibuka.</li>
                        <li>
                          Tab <strong>'Simulasi'</strong>: atur Putar/Jeda, Kecepatan, atau lompat ke tanggal. Satu waktu ini menggerakkan turbin, alur daya, dan semua grafik di tab Energi dan Beban.
                        </li>
                        <li>
                          Tab <strong>'Energi'</strong> dan <strong>'Beban'</strong> bergerak mengikuti waktu yang sama; sub-tab 'Ringkasan' berisi grafik dan tabel diam.
                        </li>
                        <li>
                          Tab <strong>'Frekuensi'</strong>: pilih gangguan G1-G4 atau gangguan manual untuk melihat PID konvensional, FOPID (PI^λ D^μ), dan ZOA-PID memulihkan 50 Hz per detik.
                        </li>
                        <li>Ubah parameter di panel kiri, lalu klik 'Terapkan & hitung'.</li>
                      </ol>
                    </div>
                  </div>

                  <div className="bg-[#15213b] border border-[#263553] rounded overflow-hidden">
                    <div className="h-0.5 bg-[#fbbf24]" />
                    <div className="p-4">
                      <div className="text-xs font-bold text-[#8fa1c0] uppercase mb-2">Asumsi yang perlu diingat</div>
                      <ul className="text-xs sm:text-sm text-[#e8eefb] space-y-1.5 list-disc list-inside">
                        <li>Kurva daya = pendekatan akademik (kubik), BUKAN kurva resmi EWT; rated speed 11,5 m/s adalah asumsi.</li>
                        <li>Energi PLTB = BRUTO (rugi-rugi blok belum dimodelkan). BESS tidak dihitung.</li>
                        <li>Beban per jam = profil SINTETIS; rata-rata dan puncak sama dengan nilai jurnal.</li>
                        <li>SMR 200-300 kW (titik standar 250 kW) = ASUMSI model akademik, bukan karakteristik SMR nyata.</li>
                        <li>H, D, T, droop, dan skala gangguan = asumsi akademik. RPM rotor = perkiraan ilustrasi.</li>
                        <li>Antar jam dihaluskan linear hanya untuk tampilan; energi dihitung dari nilai per jam.</li>
                      </ul>
                    </div>
                  </div>
                </div>

                <div className="text-xs text-[#8fa1c0] px-1">
                  {s2Row
                    ? `Dataset: ${s2Row.Jam_total.toLocaleString('id-ID')} jam per kombinasi, 2001-01-01 s.d. 2025-12-31 (UTC). Seluruh pemeriksaan data lolos.`
                    : 'Memuat ringkasan dataset...'}
                </div>
              </div>
            )}

            {/* TAB: SIMULASI */}
            {activeTab === 'sim' && (
              <div className="flex flex-col gap-3">
                <div className="grid grid-cols-1 lg:grid-cols-[1fr_330px] gap-3">
                  {/* Left: Scene + PlantDiagram + 2 Mini Charts */}
                  <div className="flex flex-col gap-2.5 min-w-0">
                    <div className="h-[270px] sm:h-[300px]">
                      <TurbineScene
                        stateRef={pbStateRef}
                        angleRef={pbAngleRef}
                        hubHeight={69}
                        rotorDiameter={cfg.turbine.rotor_diameter_m}
                      />
                    </div>
                    <PlantDiagram
                      stateRef={pbStateRef}
                      smrMin={cfg.frequency.smr.min_kw}
                      smrMax={cfg.frequency.smr.max_kw}
                    />
                    {pbWin && (
                      <div className="grid grid-cols-1 xl:grid-cols-2 gap-2.5">
                        <LineChartCanvas
                          title="Angin"
                          unit={`m/s | x: ${winUnit} terhadap sekarang`}
                          series={[{ name: 'Kecepatan angin', color: T.TEAL, xs: simXs, ys: pbWin.v }]}
                          vlines={[{ value: 0, color: T.AMBER, label: 'sekarang' }]}
                          height={125}
                          decimals={1}
                        />
                        <LineChartCanvas
                          title="Daya (kW)"
                          unit={`kW | x: ${winUnit}`}
                          series={[
                            { name: 'PLTB', color: T.GREEN, xs: simXs, ys: pbWin.p, area: true },
                            { name: 'SMR', color: T.BLUE, xs: simXs, ys: pbWin.smr },
                            { name: 'Beban sintetis', color: T.ORANGE, xs: simXs, ys: pbWin.load },
                          ]}
                          vlines={[{ value: 0, color: T.AMBER }]}
                          height={125}
                          decimals={0}
                        />
                      </div>
                    )}
                  </div>

                  {/* Right: Gauges, 4 Stats, Energy Since Start */}
                  <div className="flex flex-col gap-2.5">
                    <div className="grid grid-cols-2 bg-[#15213b] border border-[#263553] rounded p-2">
                      <ArcGauge
                        title="Kecepatan angin"
                        unit="m/s"
                        value={st?.v ?? 0}
                        vmax={30}
                        color={T.BLUE}
                        decimals={1}
                        marks={[
                          { value: cfg.turbine.cut_in_ms, label: fmt(cfg.turbine.cut_in_ms, 0) },
                          { value: cfg.turbine.rated_speed_ms, label: fmt(cfg.turbine.rated_speed_ms, 1) },
                          { value: cfg.turbine.cut_out_ms, label: fmt(cfg.turbine.cut_out_ms, 0) },
                        ]}
                      />
                      <ArcGauge
                        title="Daya PLTB"
                        unit="kW"
                        value={st?.p ?? 0}
                        vmax={cfg.turbine.rated_kw * (cfg.turbine.units ?? 1)}
                        color={modeGaugeColor}
                        decimals={0}
                        marks={[{ value: cfg.turbine.rated_kw * (cfg.turbine.units ?? 1), label: 'nom.' }]}
                      />
                    </div>

                    <div className="grid grid-cols-2 gap-2">
                      {[
                        { title: 'BEBAN (KW)', val: st ? fmt(st.load, 0) : '-', col: T.ORANGE },
                        { title: 'SMR (KW)', val: st ? fmt(st.smr, 0) : '-', col: T.BLUE },
                        {
                          title: 'NERACA dP (KW)',
                          val: st ? (st.dP >= 0.5 ? '+' : '') + fmt(st.dP, 0) : '-',
                          col: st ? (st.dP > 0.5 ? T.AMBER : st.dP < -0.5 ? T.RED : T.GREEN) : T.AMBER,
                        },
                        {
                          title: 'RAMP PLTB (KW/JAM)',
                          val: st ? (st.ramp >= 0 ? '+' : '') + fmt(st.ramp, 0) : '-',
                          col: T.PURPLE,
                        },
                      ].map((c) => (
                        <div key={c.title} className="bg-[#15213b] border border-[#263553] rounded px-3 py-2">
                          <div className="text-[10px] font-bold text-[#8fa1c0]">{c.title}</div>
                          <div className="text-lg font-bold mt-0.5" style={{ color: c.col }}>
                            {c.val}
                          </div>
                        </div>
                      ))}
                    </div>

                    <div className="bg-[#15213b] border border-[#263553] rounded p-3">
                      <div className="text-[10px] font-bold text-[#8fa1c0] uppercase mb-2">
                        ENERGI SEJAK PEMUTARAN DIMULAI
                      </div>
                      <div className="space-y-1.5 text-xs">
                        {[
                          { label: 'PLTB (bruto)', key: 'e_pltb' as const, col: T.GREEN },
                          { label: 'SMR', key: 'e_smr' as const, col: T.BLUE },
                          { label: 'Beban', key: 'e_load' as const, col: T.ORANGE },
                          { label: 'PLTB langsung terpakai', key: 'e_used' as const, col: T.TEAL },
                          { label: 'Surplus', key: 'e_sur' as const, col: T.AMBER },
                          { label: 'Defisit', key: 'e_def' as const, col: T.RED },
                        ].map((row) => {
                          const v = st ? st[row.key] : 0;
                          const txt = v >= 10000 ? `${fmt(v / 1000, 2)} MWh` : `${fmt(v, 0)} kWh`;
                          return (
                            <div key={row.key} className="flex items-center justify-between">
                              <span className="text-[#e8eefb]">{row.label}</span>
                              <span className="font-bold" style={{ color: row.col }}>
                                {txt}
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    </div>

                    <p className="text-[11px] text-[#5d6f90] leading-snug">
                      RPM = perkiraan ilustrasi (rentang 12-24 rpm); putaran layar diperlambat. Daya = kurva akademik; rugi-rugi blok belum dimodelkan.
                    </p>
                  </div>
                </div>

                {/* Shared Playback Control Bar */}
                <div className="bg-[#0f1830] border border-[#263553] rounded px-3 py-2 flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      onClick={togglePlay}
                      disabled={!pb}
                      className="flex items-center gap-1.5 px-3.5 py-1.5 rounded text-xs font-bold bg-[#2dd4bf] text-[#04211d] hover:bg-[#5eead4] disabled:opacity-40 cursor-pointer"
                    >
                      {pbPlaying ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                      {pbPlaying ? 'Jeda' : 'Putar'}
                    </button>
                    <button
                      onClick={restartPlay}
                      disabled={!pb}
                      className="flex items-center gap-1 px-3 py-1.5 rounded text-xs font-semibold bg-[#1b2a4a] hover:bg-[#263b66] text-[#e8eefb] disabled:opacity-40 cursor-pointer"
                    >
                      <RotateCcw className="w-3.5 h-3.5" /> Ulang
                    </button>

                    <label className="text-xs text-[#8fa1c0] ml-2">Kecepatan:</label>
                    <select
                      value={pbSpeed}
                      onChange={(e) => handleSpeedChange(Number(e.target.value))}
                      className="bg-[#1b2a4a] border border-[#263553] rounded px-2 py-1 text-xs text-[#e8eefb]"
                    >
                      {SPEEDS.map((s) => (
                        <option key={s.label} value={s.value}>
                          {s.label}
                        </option>
                      ))}
                    </select>

                    <label className="text-xs text-[#8fa1c0] ml-2">Tanggal (YYYY-MM-DD):</label>
                    <input
                      type="text"
                      value={jumpInput}
                      onChange={(e) => setJumpInput(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') jumpToDate();
                      }}
                      className="w-24 px-2 py-1 text-xs bg-[#1b2a4a] border border-[#263553] rounded text-[#e8eefb]"
                    />
                    <button
                      onClick={jumpToDate}
                      disabled={!pb}
                      className="px-3 py-1 rounded text-xs font-semibold bg-[#1b2a4a] hover:bg-[#263b66] text-[#e8eefb] border border-[#263553] cursor-pointer"
                    >
                      Lompat
                    </button>
                    {jumpError && <span className="text-xs text-[#f87171]">{jumpError}</span>}
                  </div>

                  <div className="flex items-center gap-2.5 ml-auto">
                    <span className="text-xs text-[#8fa1c0]">Posisi 2001-2025</span>
                    <input
                      type="range"
                      min={0}
                      max={1000}
                      value={Math.round((st?.frac_pos ?? 0) * 1000)}
                      onChange={(e) => handleSlider(Number(e.target.value) / 1000)}
                      className="w-48 sm:w-64 accent-[#2dd4bf] cursor-pointer"
                    />
                  </div>
                </div>
              </div>
            )}

            {/* TAB: ENERGI */}
            {activeTab === 'energy' && r1 && (
              <EnergyTab
                cfg={cfg}
                r1={r1}
                pbState={st}
                pbWin={pbWin}
                pbStartPos={pb?.startPos ?? 0}
                pbPos={pb?.pos ?? 0}
                pbMonthly={pbMonthly}
                monthVmax={monthVmax}
                winUnit={winUnit}
                winDiv={winDiv}
              />
            )}

            {/* TAB: BEBAN */}
            {activeTab === 'load' && r1 && r2 && (
              <LoadTab
                cfg={cfg}
                r1={r1}
                r2={r2}
                pbState={st}
                pbWin={pbWin}
                winUnit={winUnit}
                winDiv={winDiv}
              />
            )}

            {/* TAB: FREKUENSI */}
            {activeTab === 'freq' && r2 && r3 && (
              <FreqTab
                cfg={cfg}
                r2={r2}
                r3={r3}
                zoaGains={zoaGains}
                snapshot={freqSnapshot}
                pbState={st}
              />
            )}

            {/* TAB: HASIL */}
            {activeTab === 'out' && (
              <ResultsTab cfg={cfg} r1={r1} r2={r2} r3={r3} wscU16={dataset?.wscU16} logs={logs} onAppendLog={appendLog} />
            )}
          </div>
        </main>
      </div>

      {/* Bottom Status Bar */}
      <footer className="h-7 shrink-0 bg-[#0f1830] border-t border-[#263553] px-3.5 flex items-center justify-between gap-4">
        <span className="text-[11px] text-[#8fa1c0] truncate">{statusText}</span>
        <div className="w-56 h-2 bg-[#0a1120] border border-[#263553] rounded overflow-hidden shrink-0">
          <div
            className="h-full bg-[#2dd4bf] transition-all duration-150"
            style={{ width: `${Math.max(0, Math.min(100, progressPct))}%` }}
          />
        </div>
      </footer>
    </div>
  );
}

export default App;
