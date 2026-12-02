import React, { useState } from 'react';
import { BookOpenCheck, Download, FileCheck2, FileSpreadsheet, FileText, Loader2 } from 'lucide-react';
import { SimConfig } from '../sim/config';
import { exportComprehensiveReportDocx, exportComprehensiveReportPdf } from '../sim/comprehensiveReport';
import { M1Result } from '../sim/m1WindEnergy';
import { M2Result } from '../sim/m2LoadOperation';
import { M3Result } from '../sim/m3Frequency';
import { exportReportDocx, exportReportPdf } from '../sim/reportExporter';
import { fmt, formatUtcMs, START_UTC_MS, TOTAL_HOURS } from '../sim/theme';

interface Props {
  cfg: SimConfig;
  r1: M1Result | null;
  r2: M2Result | null;
  r3: M3Result | null;
  wscU16?: Uint16Array;
  logs: string[];
  onAppendLog: (msg: string) => void;
}

function downloadBlob(content: string, filename: string, mime: string) {
  const blob = new Blob(['\uFEFF' + content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

export const ResultsTab: React.FC<Props> = ({ cfg, r1, r2, r3, wscU16, logs, onAppendLog }) => {
  const [exporting, setExporting] = useState<'pdf' | 'docx' | 'full_pdf' | 'full_docx' | null>(null);

  const handleExportPdf = async () => {
    if (!r1 || !r2 || !r3 || exporting) return;
    setExporting('pdf');
    try {
      await new Promise((res) => setTimeout(res, 20));
      const fn = await exportReportPdf(cfg, r1, r2, r3, wscU16);
      onAppendLog(`Laporan Akhir PDF diekspor: ${fn} (9 bagian, Tabel 1-13, grafik Modul 1-3 & FOPID)`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      onAppendLog(`GALAT ekspor PDF: ${msg}`);
    } finally {
      setExporting(null);
    }
  };

  const handleExportDocx = async () => {
    if (!r1 || !r2 || !r3 || exporting) return;
    setExporting('docx');
    try {
      await new Promise((res) => setTimeout(res, 20));
      const fn = await exportReportDocx(cfg, r1, r2, r3, wscU16);
      onAppendLog(`Laporan Akhir DOCX diekspor: ${fn} (9 bagian, Tabel 1-13, grafik Modul 1-3 & FOPID)`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      onAppendLog(`GALAT ekspor DOCX: ${msg}`);
    } finally {
      setExporting(null);
    }
  };

  const handleExportFullPdf = async () => {
    if (!r1 || !r2 || !r3 || exporting) return;
    setExporting('full_pdf');
    try {
      await new Promise((res) => setTimeout(res, 20));
      const fn = await exportComprehensiveReportPdf(cfg, r1, r2, r3, wscU16);
      onAppendLog(
        `Laporan Lengkap & Pembuktian PDF diekspor: ${fn} (audit konfigurasi, 28 kombinasi, rekap 300 bulan, sampel 48 jam, 16 uji M3, jejak waktu t=0..120s, & 10 grafik resolusi tinggi)`
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      onAppendLog(`GALAT ekspor Laporan Lengkap PDF: ${msg}`);
    } finally {
      setExporting(null);
    }
  };

  const handleExportFullDocx = async () => {
    if (!r1 || !r2 || !r3 || exporting) return;
    setExporting('full_docx');
    try {
      await new Promise((res) => setTimeout(res, 20));
      const fn = await exportComprehensiveReportDocx(cfg, r1, r2, r3, wscU16);
      onAppendLog(
        `Laporan Lengkap & Pembuktian DOCX diekspor: ${fn} (audit konfigurasi, 28 kombinasi, rekap 300 bulan, sampel 48 jam, 16 uji M3, jejak waktu t=0..120s, & 10 grafik resolusi tinggi)`
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      onAppendLog(`GALAT ekspor Laporan Lengkap DOCX: ${msg}`);
    } finally {
      setExporting(null);
    }
  };

  const exportHourlyCsv = () => {
    if (!r2) return;
    const smrMin = cfg.frequency.smr.min_kw;
    const smrMax = cfg.frequency.smr.max_kw;
    const chunks: string[] = [
      'Timestamp_UTC,P_PLTB_kW,Beban_sintetis_kW,P_SMR_kW,Pasokan_total_kW,Delta_P_kW,Surplus_kW,Defisit_kW\n',
    ];
    for (let i = 0; i < TOTAL_HOURS; i++) {
      const ts = formatUtcMs(START_UTC_MS + i * 3600_000, true);
      const p = r2.pMain[i];
      const L = r2.profile[i];
      const smr = Math.min(Math.max(L - p, smrMin), smrMax);
      const sup = p + smr;
      const dP = sup - L;
      const sur = dP > 0 ? dP : 0;
      const def = dP < 0 ? -dP : 0;
      chunks.push(
        `${ts},${p.toFixed(4)},${L.toFixed(4)},${smr.toFixed(4)},${sup.toFixed(4)},${dP.toFixed(4)},${sur.toFixed(4)},${def.toFixed(4)}\n`
      );
    }
    const blob = new Blob(chunks, { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'neraca_pltb_smr_per_jam.csv';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    onAppendLog('CSV neraca per jam (219.144 baris) diekspor: neraca_pltb_smr_per_jam.csv');
  };

  const exportSummaryCsv = () => {
    if (!r1 || !r2 || !r3) return;
    const lines: string[] = ['=== RINGKASAN SKENARIO MODUL 1 ==='];
    const sCols = Object.keys(r1.dfScen[0]);
    lines.push(sCols.join(','));
    r1.dfScen.forEach((r) => lines.push(sCols.map((c) => (r as unknown as Record<string, unknown>)[c]).join(',')));

    lines.push('\n=== RINGKASAN PLTB + SMR MODUL 2 ===');
    Object.entries(r2.hybSummary).forEach(([k, v]) => lines.push(`${k},${v}`));

    lines.push('\n=== PARAMETER PID, FOPID & ZOA MODUL 3 ===');
    lines.push('Pengendali,Kp,Ki,Kd,Lambda,Mu,Sumber');
    r3.params.forEach((p) =>
      lines.push(`"${p.Pengendali}",${p.Kp},${p.Ki},${p.Kd},${p.Lambda},${p.Mu},"${p.Sumber}"`)
    );

    lines.push('\n=== PERBANDINGAN 12 PENGUJIAN MODUL 3 ===');
    const cCols = Object.keys(r3.comp[0]);
    lines.push(cCols.join(','));
    r3.comp.forEach((r) => lines.push(cCols.map((c) => (r as unknown as Record<string, unknown>)[c]).join(',')));

    downloadBlob(lines.join('\n'), 'ringkasan_simulasi_pltb_semau.csv', 'text/csv;charset=utf-8;');
    onAppendLog('CSV ringkasan semua modul diekspor: ringkasan_simulasi_pltb_semau.csv');
  };

  const exportMarkdownReport = () => {
    if (!r1 || !r2 || !r3) return;
    const s2 = r1.dfScen[0];
    const h = r2.hybSummary;
    const md = [
      '# Laporan Ringkas Simulasi Terintegrasi PLTB Pulau Semau',
      '',
      `- Turbin: ${cfg.turbine.name} (${cfg.turbine.rated_kw} kW, hub ${s2.Tinggi_hub_m} m, ${s2.Permukaan})`,
      `- Periode data: 2001-01-01 s.d. 2025-12-31 UTC (${s2.Jam_total.toLocaleString('id-ID')} jam)`,
      '',
      '## Modul 1 — Energi Angin (Bruto)',
      `- Kecepatan angin rata-rata: ${s2.Kecepatan_angin_rata2_m_s.toFixed(4)} m/s`,
      `- Daya PLTB rata-rata: ${s2.Daya_rata2_kW.toFixed(2)} kW`,
      `- Energi tahunan rata-rata: ${s2.Energi_tahunan_rata2_MWh.toFixed(2)} MWh/tahun`,
      `- Capacity factor: ${s2.Capacity_factor_persen.toFixed(2)}%`,
      '',
      '## Modul 2 — Operasi Hibrida PLTB + SMR (Beban Sintetis, tanpa BESS)',
      `- Energi beban terlayani: ${h.beban_terlayani_persen.toFixed(2)}%`,
      `- Jam terlayani penuh: ${h.jam_terlayani_penuh_persen.toFixed(2)}%`,
      `- Jam surplus: ${h.jam_surplus_persen.toFixed(2)}%`,
      `- Jam defisit: ${h.jam_defisit_persen.toFixed(2)}%`,
      `- Beban tinggi (P95) terlayani penuh: ${h.jam_beban_tinggi_terlayani_persen.toFixed(2)}%`,
      '',
      '## Modul 3 — Kestabilan Frekuensi (PID vs FOPID vs ZOA-PID)',
      ...r3.params.map(
        (p) =>
          `- ${p.Pengendali}: Kp=${p.Kp.toFixed(4)}, Ki=${p.Ki.toFixed(4)}, Kd=${p.Kd.toFixed(4)}, λ=${p.Lambda.toFixed(2)}, μ=${p.Mu.toFixed(2)} (${p.Sumber})`
      ),
      '',
      '> Catatan: Kurva daya kubik, profil beban sintetis, rentang SMR, dan parameter dinamik adalah asumsi model akademik.',
    ].join('\n');

    downloadBlob(md, 'Laporan_Simulasi_PLTB_Semau.md', 'text/markdown;charset=utf-8;');
    onAppendLog('Laporan Markdown diekspor: Laporan_Simulasi_PLTB_Semau.md');
  };

  const fopid = cfg.frequency.fopid;
  const fopidItae = r3 ? r3.comp.filter((r) => r.Pengendali === 'FOPID').reduce((a, b) => a + b.ITAE, 0) : 0;
  const pidItae = r3 ? r3.comp.filter((r) => r.Pengendali === 'PID konvensional').reduce((a, b) => a + b.ITAE, 0) : 0;
  const zoaItae = r3 ? r3.comp.filter((r) => r.Pengendali === 'ZOA-PID').reduce((a, b) => a + b.ITAE, 0) : 0;

  return (
    <div className="flex flex-col gap-3 h-full">
      <div>
        <h2 className="text-base font-bold text-[#e8eefb]">Hasil & Ekspor Laporan (opsional)</h2>
        <p className="text-xs text-[#8fa1c0] mt-0.5">
          Ekspor laporan akhir lengkap sesuai template (9 bagian, Tabel 1–13, dan grafik simulasi Modul 1–3 termasuk FOPID) langsung ke PDF atau Word (.docx).
        </p>
      </div>

      {/* Primary Report Export Actions (PDF & DOCX) */}
      <div className="bg-[#15213b] border border-[#263553] rounded p-3 flex flex-col gap-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="text-xs font-bold text-[#2dd4bf] uppercase tracking-wide">
              Ekspor Laporan Akhir Lengkap (Sesuai Template)
            </div>
            <div className="text-[11px] text-[#8fa1c0] mt-0.5">
              Menggunakan seluruh angka hasil perhitungan aktual (skenario aktif, neraca beban, PID konvensional, FOPID, dan ZOA-PID).
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              onClick={handleExportPdf}
              disabled={!r3 || exporting !== null}
              className="flex items-center gap-2 px-4 py-2 rounded text-xs font-bold bg-[#ef4444] text-white hover:bg-[#f87171] disabled:opacity-40 cursor-pointer transition-colors"
            >
              {exporting === 'pdf' ? <Loader2 className="w-4 h-4 animate-spin" /> : <FileText className="w-4 h-4" />}
              {exporting === 'pdf' ? 'Menyusun PDF...' : 'Unduh Laporan Akhir (.pdf)'}
            </button>
            <button
              onClick={handleExportDocx}
              disabled={!r3 || exporting !== null}
              className="flex items-center gap-2 px-4 py-2 rounded text-xs font-bold bg-[#2563eb] text-white hover:bg-[#3b82f6] disabled:opacity-40 cursor-pointer transition-colors"
            >
              {exporting === 'docx' ? <Loader2 className="w-4 h-4 animate-spin" /> : <FileCheck2 className="w-4 h-4" />}
              {exporting === 'docx' ? 'Menyusun DOCX...' : 'Unduh Laporan Word (.docx)'}
            </button>
          </div>
        </div>

        {/* Comprehensive Validation Report Actions (Multi-page Proof PDF & DOCX) */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[#263553]">
          <div>
            <div className="text-xs font-bold text-[#fbbf24] uppercase tracking-wide flex items-center gap-1.5">
              <BookOpenCheck className="w-4 h-4" />
              Ekspor Laporan Lengkap & Pembuktian Simulasi (Banyak Halaman / Sangat Mendetail)
            </div>
            <div className="text-[11px] text-[#8fa1c0] mt-0.5 max-w-3xl">
              Mencakup audit seluruh parameter aktif, 6 uji verifikasi otomatis (LULUS/GAGAL), sensitivitas lengkap 28 kombinasi, rekap energi 300 bulan (2001–2025), 12 kelas daya, profil diurnal 24 jam WITA, sampel neraca 48 jam, matriks 16 pengujian Modul 3, jejak waktu t=0..120s, &amp; 10 grafik detail.
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              onClick={handleExportFullPdf}
              disabled={!r3 || exporting !== null}
              className="flex items-center gap-2 px-4 py-2 rounded text-xs font-bold bg-[#f59e0b] text-[#0a1120] hover:bg-[#fbbf24] disabled:opacity-40 cursor-pointer transition-colors"
            >
              {exporting === 'full_pdf' ? <Loader2 className="w-4 h-4 animate-spin" /> : <BookOpenCheck className="w-4 h-4" />}
              {exporting === 'full_pdf' ? 'Menyusun Laporan Lengkap PDF...' : 'Unduh Laporan Lengkap & Pembuktian (.pdf)'}
            </button>
            <button
              onClick={handleExportFullDocx}
              disabled={!r3 || exporting !== null}
              className="flex items-center gap-2 px-4 py-2 rounded text-xs font-bold bg-[#0d9488] text-white hover:bg-[#14b8a6] disabled:opacity-40 cursor-pointer transition-colors"
            >
              {exporting === 'full_docx' ? <Loader2 className="w-4 h-4 animate-spin" /> : <BookOpenCheck className="w-4 h-4" />}
              {exporting === 'full_docx' ? 'Menyusun Laporan Lengkap DOCX...' : 'Unduh Laporan Lengkap & Pembuktian (.docx)'}
            </button>
          </div>
        </div>

        {/* Active FOPID & Controller Summary Bar */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2 pt-2 border-t border-[#263553] text-[11px]">
          <div className="bg-[#0f1830] border border-[#263553] rounded px-3 py-2">
            <div className="font-bold text-[#2dd4bf]">Status Kontroler FOPID (PI^λ D^μ)</div>
            <div className="text-[#e8eefb] mt-0.5">
              Aktif: Kp={fmt(fopid.Kp, 2)}, Ki={fmt(fopid.Ki, 2)}, Kd={fmt(fopid.Kd, 2)}, λ={fmt(fopid.lambda, 2)}, μ={fmt(fopid.mu, 2)} ({fopid.method === 'grunwald_letnikov' ? 'Grünwald–Letnikov' : 'Oustaloup'})
            </div>
            <div className="text-[#8fa1c0] mt-0.5">
              Total ITAE G1–G4: FOPID = <strong className="text-[#2dd4bf]">{r3 ? fmt(fopidItae, 2) : '-'}</strong> &nbsp;|&nbsp; ZOA-PID = <strong className="text-[#60a5fa]">{r3 ? fmt(zoaItae, 2) : '-'}</strong> &nbsp;|&nbsp; PID = <strong className="text-[#fb923c]">{r3 ? fmt(pidItae, 2) : '-'}</strong>
            </div>
          </div>
          <div className="bg-[#0f1830] border border-[#263553] rounded px-3 py-2">
            <div className="font-bold text-[#60a5fa]">Struktur Isi Laporan (.pdf / .docx)</div>
            <div className="text-[#8fa1c0] mt-0.5 leading-snug">
              Tersedia 2 mode: (1) Laporan Akhir standar template (Tabel 1–13) dan (2) Laporan Lengkap &amp; Pembuktian (multi-halaman penuh: 28 kombinasi, 300 bulan, 16 uji M3, jejak waktu t=0..120s, &amp; 10 grafik).
            </div>
          </div>
        </div>
      </div>

      {/* Data & Summary Exports */}
      <div className="flex flex-wrap gap-2.5">
        <button
          onClick={exportHourlyCsv}
          disabled={!r2}
          className="flex items-center gap-2 px-4 py-2 rounded text-xs font-bold bg-[#2dd4bf] text-[#04211d] hover:bg-[#5eead4] disabled:opacity-40 cursor-pointer"
        >
          <Download className="w-4 h-4" />
          Ekspor neraca per jam PLTB + SMR (CSV)
        </button>
        <button
          onClick={exportSummaryCsv}
          disabled={!r3}
          className="flex items-center gap-2 px-4 py-2 rounded text-xs font-semibold bg-[#1b2a4a] hover:bg-[#263b66] text-[#e8eefb] border border-[#263553] disabled:opacity-40 cursor-pointer"
        >
          <FileSpreadsheet className="w-4 h-4 text-[#34d399]" />
          Unduh ringkasan Modul 1-3 (CSV)
        </button>
        <button
          onClick={exportMarkdownReport}
          disabled={!r3}
          className="flex items-center gap-2 px-4 py-2 rounded text-xs font-semibold bg-[#1b2a4a] hover:bg-[#263b66] text-[#e8eefb] border border-[#263553] disabled:opacity-40 cursor-pointer"
        >
          <FileText className="w-4 h-4 text-[#60a5fa]" />
          Unduh laporan ringkas (.md)
        </button>
      </div>

      <div className="flex-1 flex flex-col bg-[#15213b] border border-[#263553] rounded overflow-hidden min-h-[280px]">
        <div className="h-0.5 bg-[#60a5fa]" />
        <div className="px-3 py-2 text-[10px] font-bold text-[#8fa1c0] uppercase border-b border-[#263553]">
          Log proses
        </div>
        <pre className="flex-1 p-3 m-0 overflow-auto text-xs font-mono text-[#e8eefb] bg-[#0f1830] whitespace-pre-wrap leading-relaxed">
          {logs.join('\n')}
        </pre>
      </div>
    </div>
  );
};

