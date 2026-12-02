"""Modul ekspor laporan otomatis ke format PDF (fpdf2) dan Word (.docx / python-docx).

Menghasilkan dokumen laporan profesional berisi:
1. Header & Identitas Simulasi
2. Tabel Parameter Input & Tuning Kontroler (Turbin, SMR, PID, FOPID)
3. Grafik Hasil Simulasi beresolusi tinggi (angin, kecepatan rotor/daya, kontrol SMR, frekuensi)
4. Ringkasan Analisis & Tabel Data Numerik perbandingan performa kontroler.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from .common import LAPORAN_DIR, ensure_dirs, fmt_id
from .m3_frequency import SCEN_SHORT


def _safe_ascii(text: Any) -> str:
    """Normalisasi teks agar aman dirender font standar PDF/FPDF2."""
    s = str(text)
    repl = {
        "\u03bb": "lambda",
        "\u03bc": "mu",
        "\u0394": "d",
        "\u2264": "<=",
        "\u2265": ">=",
        "\u2013": "-",
        "\u2014": "-",
        "\u00b1": "+/-",
    }
    for k, v in repl.items():
        s = s.replace(k, v)
    return s.encode("latin-1", errors="replace").decode("latin-1")


def _estimate_rotor_rpm(wind_ms: np.ndarray, cfg: dict[str, Any]) -> np.ndarray:
    """Estimasi kecepatan putar rotor (RPM) dari kurva angin dan tip-speed ratio nominal."""
    t = cfg["turbine"]
    d_rot = float(t["rotor_diameter_m"])
    cut_in = float(t["cut_in_ms"])
    rated_v = float(t["rated_speed_ms"])
    cut_out = float(t["cut_out_ms"])
    tsr_opt = 7.0
    rpm_rated = (tsr_opt * rated_v * 60.0) / (np.pi * max(d_rot, 1.0))

    rpm = np.zeros_like(wind_ms, dtype=np.float64)
    mid = (wind_ms >= cut_in) & (wind_ms < rated_v)
    rpm[mid] = rpm_rated * ((wind_ms[mid] - 0.5 * cut_in) / max(rated_v - 0.5 * cut_in, 1e-6))
    rpm[(wind_ms >= rated_v) & (wind_ms < cut_out)] = rpm_rated
    return np.clip(rpm, 0.0, rpm_rated)


def render_report_charts(
    cfg: dict[str, Any],
    m1: dict[str, Any],
    m2: dict[str, Any],
    m3: dict[str, Any],
    img_dir: Path,
    dpi: int = 220,
) -> dict[str, Path]:
    """Render 4 grafik beresolusi tinggi untuk disematkan ke laporan PDF & DOCX."""
    img_dir.mkdir(parents=True, exist_ok=True)
    main = cfg["main_scenario"]
    sc = m1["scen"][main]
    v = np.asarray(sc["v"], dtype=np.float64)
    p = np.asarray(sc["p"], dtype=np.float64)
    rpm = _estimate_rotor_rpm(v, cfg)

    # 1. Grafik Profil Angin, Kecepatan Putar Rotor, dan Daya PLTB (cuplikan 168 jam / 7 hari)
    n_win = min(168, len(v))
    start_idx = max(0, min(len(v) - n_win, len(v) - 8760))
    sl = slice(start_idx, start_idx + n_win)
    hrs = np.arange(n_win)

    fig, axes = plt.subplots(3, 1, figsize=(8.2, 6.2), sharex=True)
    axes[0].plot(hrs, v[sl], color="#0284c7", linewidth=1.3)
    axes[0].axhline(float(cfg["turbine"]["cut_in_ms"]), color="#94a3b8", linestyle="--", linewidth=0.8, label="Cut-in")
    axes[0].axhline(float(cfg["turbine"]["rated_speed_ms"]), color="#16a34a", linestyle="--", linewidth=0.8, label="Rated")
    axes[0].set_ylabel("Angin (m/s)")
    axes[0].set_title(f"Profil Kecepatan Angin, Kecepatan Rotor, dan Daya PLTB ({main}, Cuplikan 7 Hari)", fontweight="bold")
    axes[0].legend(loc="upper right", fontsize=8)
    axes[0].grid(alpha=0.3)

    axes[1].plot(hrs, rpm[sl], color="#7c3aed", linewidth=1.3)
    axes[1].set_ylabel("Rotor (RPM)")
    axes[1].grid(alpha=0.3)

    axes[2].plot(hrs, p[sl], color="#0d9488", linewidth=1.4, label="Daya PLTB")
    axes[2].plot(hrs, np.asarray(m2["profile"])[sl], color="#ea580c", linewidth=1.1, alpha=0.85, label="Beban")
    axes[2].set_ylabel("Daya (kW)")
    axes[2].set_xlabel("Jam ke- (dalam jendela 7 hari)")
    axes[2].legend(loc="upper right", fontsize=8)
    axes[2].grid(alpha=0.3)
    fig.tight_layout()
    p_wind_rotor = img_dir / "fig1_angin_rotor_daya.png"
    fig.savefig(p_wind_rotor, dpi=dpi)
    plt.close(fig)

    # 2. Grafik Klimatologi Bulanan & Kurva Durasi Daya
    fig, axes = plt.subplots(1, 2, figsize=(8.4, 3.6))
    mc = m2["monthly_clim"]
    x = np.arange(len(mc))
    w = 0.32
    axes[0].bar(x - w / 2, mc["Energi_PLTB_MWh_per_bulan"], width=w, color="#0d9488", label="PLTB")
    axes[0].bar(x + w / 2, mc["Energi_beban_MWh_per_bulan"], width=w, color="#f59e0b", label="Beban")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(mc["Bulan"], fontsize=7.5)
    axes[0].set_ylabel("Energi (MWh/bln)")
    axes[0].set_title("Klimatologi Energi Bulanan PLTB vs Beban", fontweight="bold", fontsize=9.5)
    axes[0].legend(fontsize=8)
    axes[0].grid(axis="y", alpha=0.3)

    dc = m1["duration_curve"]
    axes[1].plot(dc["pct"], dc["kw"], color="#2563eb", linewidth=1.8)
    axes[1].fill_between(dc["pct"], dc["kw"], color="#2563eb", alpha=0.14)
    axes[1].set_xlabel("Durasi Waktu (%)")
    axes[1].set_ylabel("Daya PLTB (kW)")
    axes[1].set_title("Kurva Durasi Daya PLTB", fontweight="bold", fontsize=9.5)
    axes[1].grid(alpha=0.3)
    fig.tight_layout()
    p_clim_dur = img_dir / "fig2_klimatologi_durasi.png"
    fig.savefig(p_clim_dur, dpi=dpi)
    plt.close(fig)

    # 3. Grafik Respons Frekuensi 4 Gangguan (PID vs FOPID vs ZOA-PID vs Droop)
    t_arr = m3["tr_pid"]["t"]
    f0 = m3["sysp"]["f0"]
    band = m3["sysp"]["band"]
    fig, axes = plt.subplots(2, 2, figsize=(8.4, 5.8), sharex=True)
    for j, ax in enumerate(axes.flat):
        ax.axhspan(f0 - band, f0 + band, color="#16a34a", alpha=0.10)
        ax.axhline(f0, color="#64748b", linestyle=":", linewidth=0.9)
        ax.plot(t_arr, f0 + m3["tr_none"]["df"][j], color="#94a3b8", linestyle="--", linewidth=1.1, label="Hanya droop")
        ax.plot(t_arr, f0 + m3["tr_pid"]["df"][j], color="#ea580c", linewidth=1.4, label="PID konv.")
        if m3.get("tr_fopid") is not None:
            ax.plot(t_arr, f0 + m3["tr_fopid"]["df"][j], color="#0d9488", linewidth=1.9, label="FOPID")
        ax.plot(t_arr, f0 + m3["tr_zoa"]["df"][j], color="#16a34a", linestyle="-.", linewidth=1.4, label="ZOA-PID")
        ax.set_title(f"{SCEN_SHORT[j]} ({m3['dists'][j]['kW']:+.1f} kW)", fontsize=9.5, fontweight="bold")
        if j >= 2:
            ax.set_xlabel("Waktu (s)")
        if j % 2 == 0:
            ax.set_ylabel("Frekuensi (Hz)")
        ax.grid(alpha=0.3)
        if j == 0:
            ax.legend(fontsize=7.5, ncol=2)
    fig.suptitle("Perbandingan Respons Frekuensi Sistem: PID vs FOPID vs ZOA-PID", fontweight="bold", fontsize=10.5)
    fig.tight_layout()
    p_freq = img_dir / "fig3_respons_frekuensi.png"
    fig.savefig(p_freq, dpi=dpi)
    plt.close(fig)

    # 4. Grafik Respons Daya Kontrol SMR & Perbandingan ITAE
    fig, axes = plt.subplots(1, 2, figsize=(8.4, 3.8))
    base = m3["sysp"]["base_kw"]
    smr0 = m3["sysp"]["smr0_kw"]
    axes[0].plot(t_arr, smr0 + m3["tr_pid"]["dpm"][0] * base, color="#ea580c", linewidth=1.4, label="PID konv.")
    if m3.get("tr_fopid") is not None:
        axes[0].plot(t_arr, smr0 + m3["tr_fopid"]["dpm"][0] * base, color="#0d9488", linewidth=1.9, label="FOPID")
    axes[0].plot(t_arr, smr0 + m3["tr_zoa"]["dpm"][0] * base, color="#16a34a", linestyle="-.", linewidth=1.4, label="ZOA-PID")
    axes[0].set_title("Respons Daya SMR (Gangguan G1)", fontweight="bold", fontsize=9.5)
    axes[0].set_xlabel("Waktu (s)")
    axes[0].set_ylabel("Daya SMR (kW)")
    axes[0].legend(fontsize=8)
    axes[0].grid(alpha=0.3)

    comp = m3["comp"]
    ctrls = [c for c in ["PID konvensional", "FOPID", "ZOA-PID"] if c in set(comp["Pengendali"])]
    c_map = {"PID konvensional": "#ea580c", "FOPID": "#0d9488", "ZOA-PID": "#16a34a"}
    x = np.arange(len(SCEN_SHORT))
    bw = 0.25 if len(ctrls) == 3 else 0.35
    for idx, c in enumerate(ctrls):
        sub = comp[comp["Pengendali"] == c]
        vals = [float(sub.iloc[j]["ITAE"]) for j in range(min(4, len(sub)))]
        axes[1].bar(x + (idx - (len(ctrls) - 1) / 2.0) * bw, vals, width=bw, color=c_map.get(c, "#2563eb"), label=c)
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(SCEN_SHORT)
    axes[1].set_title("Perbandingan ITAE per Gangguan", fontweight="bold", fontsize=9.5)
    axes[1].set_ylabel("ITAE")
    axes[1].legend(fontsize=8)
    axes[1].grid(axis="y", alpha=0.3)
    fig.tight_layout()
    p_smr_bar = img_dir / "fig4_kontrol_smr_itae.png"
    fig.savefig(p_smr_bar, dpi=dpi)
    plt.close(fig)

    return {
        "wind_rotor": p_wind_rotor,
        "clim_dur": p_clim_dur,
        "freq_resp": p_freq,
        "smr_bar": p_smr_bar,
    }


def _collect_summary_data(
    cfg: dict[str, Any],
    m1: dict[str, Any],
    m2: dict[str, Any],
    m3: dict[str, Any],
) -> dict[str, Any]:
    main = cfg["main_scenario"]
    scen_row = m1["df_scen"][m1["df_scen"]["Skenario"] == main].iloc[0]
    hyb = m2["hyb_summary"]
    fop = m3["fopid_params"]
    comp = m3["comp"]

    ctrl_summary: list[dict[str, str]] = []
    for cname in ["PID konvensional", "FOPID", "ZOA-PID"]:
        sub = comp[comp["Pengendali"] == cname]
        if sub.empty:
            continue
        ctrl_summary.append(
            {
                "Pengendali": cname,
                "ITAE Total": f"{sub['ITAE'].sum():.4f}",
                "Overshoot Maks (Hz)": f"{sub['Overshoot_Hz'].max():.4f}",
                "Undershoot Maks (Hz)": f"{sub['Undershoot_Hz'].max():.4f}",
                "Settling Maks (s)": f"{sub['Settling_time_s'].max():.2f}",
                "Std dPm (pu)": f"{sub['Std_dPm_pu'].mean():.5f}",
            }
        )

    return {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "title": cfg.get("reporting", {}).get("title", "Laporan Simulasi PLTB Semau & Kendali Frekuensi FOPID"),
        "main_scenario": main,
        "scen_row": scen_row,
        "hyb": hyb,
        "fop": fop,
        "ctrl_summary": ctrl_summary,
    }


def export_pdf(
    cfg: dict[str, Any],
    m1: dict[str, Any],
    m2: dict[str, Any],
    m3: dict[str, Any],
    charts: dict[str, Path],
    out_path: Path,
) -> Path:
    """Bangun file laporan PDF menggunakan library fpdf2."""
    try:
        from fpdf import FPDF
    except ImportError as exc:
        raise ImportError("Library 'fpdf2' belum terpasang. Jalankan: pip install fpdf2") from exc

    info = _collect_summary_data(cfg, m1, m2, m3)
    scen = info["scen_row"]
    fop = info["fop"]
    hyb = info["hyb"]
    t = cfg["turbine"]
    F = cfg["frequency"]

    class _ReportPDF(FPDF):
        def header(self) -> None:
            self.set_font("Helvetica", "B", 9)
            self.set_text_color(71, 85, 105)
            self.cell(0, 6, _safe_ascii(info["title"]), align="L")
            self.cell(0, 6, f"Hal. {self.page_no()}", align="R", new_x="LMARGIN", new_y="NEXT")
            self.set_draw_color(203, 213, 225)
            self.line(10, 17, 200, 17)
            self.ln(3)

    pdf = _ReportPDF()
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_page()

    # 1. Header & Identitas Simulasi
    pdf.set_font("Helvetica", "B", 15)
    pdf.set_text_color(15, 23, 42)
    pdf.multi_cell(0, 8, _safe_ascii(info["title"]))
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(51, 65, 85)
    pdf.cell(0, 6, f"Waktu Pengujian : {info['timestamp']}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(
        0, 6,
        f"Skenario Utama  : {info['main_scenario']} (Tinggi Hub {int(scen['Tinggi_hub_m'])} m, Permukaan {scen['Permukaan']})",
        new_x="LMARGIN", new_y="NEXT",
    )
    pdf.ln(3)

    def _section_title(txt: str) -> None:
        pdf.set_font("Helvetica", "B", 11.5)
        pdf.set_text_color(13, 148, 136)
        pdf.cell(0, 7, _safe_ascii(txt), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(15, 23, 42)

    def _table(headers: list[str], rows: list[list[str]], widths: list[int]) -> None:
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_fill_color(226, 232, 240)
        for h_txt, w_col in zip(headers, widths):
            pdf.cell(w_col, 6.5, _safe_ascii(h_txt), border=1, fill=True)
        pdf.ln()
        pdf.set_font("Helvetica", "", 8.2)
        for row in rows:
            for val, w_col in zip(row, widths):
                pdf.cell(w_col, 6, _safe_ascii(val), border=1)
            pdf.ln()
        pdf.ln(3)

    # 2. Tabel Parameter Input & Tuning Kontroler
    _section_title("1. Parameter Input Sistem & Tuning Kontroler FOPID")
    param_rows = [
        ["Turbin Angin", f"{t['name']} ({t['units']} unit)", "Daya Nominal", f"{t['rated_kw']:.1f} kW"],
        ["Kecepatan Cut-in / Rated / Cut-out", f"{t['cut_in_ms']} / {t['rated_speed_ms']} / {t['cut_out_ms']} m/s", "Diameter Rotor", f"{t['rotor_diameter_m']} m"],
        ["Beban Rata-rata / Puncak", f"{cfg['load']['mean_kw']:.2f} / {cfg['load']['peak_kw']:.2f} kW", "Frekuensi Nominal", f"{F['f0_hz']:.2f} Hz (H={F['H_s']} s)"],
        ["Rentang SMR (Min / Op / Maks)", f"{F['smr']['min_kw']:.0f} / {F['smr']['op_kw']:.0f} / {F['smr']['max_kw']:.0f} kW", "Droop R / Pita", f"{F['droop_R_pu']} pu / +/-{F['settling_band_hz']} Hz"],
        ["PID Konvensional (Kp, Ki, Kd)", f"{F['pid_conventional']['Kp']}, {F['pid_conventional']['Ki']}, {F['pid_conventional']['Kd']}", "ZOA-PID (Kp, Ki, Kd)", f"{m3['zoa_best'][0]:.3f}, {m3['zoa_best'][1]:.3f}, {m3['zoa_best'][2]:.3f}"],
        ["FOPID (Kp, Ki, Kd, lambda, mu)", f"{fop.Kp:.3f}, {fop.Ki:.3f}, {fop.Kd:.3f}, {fop.lam:.3f}, {fop.mu:.3f}", "Metode FOPID", fop.method],
    ]
    _table(["Parameter", "Nilai", "Parameter", "Nilai"], param_rows, [50, 45, 48, 47])

    # 3. Ringkasan Analisis & Tabel Data Numerik
    _section_title("2. Ringkasan Kinerja Energi & Perbandingan Kontroler")
    energi_rows = [
        ["Kecepatan Angin Rata-rata", f"{fmt_id(scen['Kecepatan_angin_rata2_m_s'], 3)} m/s"],
        ["Daya Rata-rata / Maksimum PLTB", f"{fmt_id(scen['Daya_rata2_kW'], 2)} kW / {fmt_id(scen['Daya_maks_kW'], 2)} kW"],
        ["Capacity Factor (Efisiensi Kapasitas)", f"{fmt_id(scen['Capacity_factor_persen'], 2)} %"],
        ["Energi Tahunan PLTB / Beban", f"{fmt_id(scen['Energi_tahunan_rata2_MWh'], 1)} MWh / {fmt_id(hyb['energi_beban_MWh_per_tahun'], 1)} MWh"],
        ["Beban Terlayani Hibrida (PLTB+SMR)", f"{fmt_id(hyb['beban_terlayani_persen'], 2)} %"],
    ]
    _table(["Indikator Sistem PLTB-SMR", "Hasil Simulasi"], energi_rows, [95, 95])

    ctrl_headers = ["Pengendali", "ITAE Total", "Overshoot (Hz)", "Undershoot (Hz)", "Settling (s)", "Std dPm (pu)"]
    ctrl_rows = [[r[h] for h in ["Pengendali", "ITAE Total", "Overshoot Maks (Hz)", "Undershoot Maks (Hz)", "Settling Maks (s)", "Std dPm (pu)"]] for r in info["ctrl_summary"]]
    _table(ctrl_headers, ctrl_rows, [38, 28, 32, 33, 28, 31])

    detail_headers = ["Pengendali", "Gangguan", "Dev. Maks (Hz)", "Settling (s)", "ITAE", "dPm Maks (pu)"]
    detail_rows = [
        [
            str(r["Pengendali"]),
            str(r["Gangguan"])[:18],
            f"{r['Deviasi_maks_Hz']:.4f}",
            f"{r['Settling_time_s']:.2f}",
            f"{r['ITAE']:.3f}",
            f"{r['dPm_maks_pu']:.4f}",
        ]
        for _, r in m3["comp"].iterrows()
    ]
    _table(detail_headers, detail_rows, [36, 42, 30, 26, 26, 30])

    # 4. Grafik Hasil Simulasi
    pdf.add_page()
    _section_title("3. Grafik Hasil Simulasi PLTB & Kendali Frekuensi FOPID")
    for caption, key in [
        ("Gambar 1. Profil Kecepatan Angin, Kecepatan Putar Rotor, dan Daya Listrik PLTB", "wind_rotor"),
        ("Gambar 2. Klimatologi Energi Bulanan dan Kurva Durasi Daya", "clim_dur"),
    ]:
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(0, 6, caption, new_x="LMARGIN", new_y="NEXT")
        pdf.image(str(charts[key]), w=186)
        pdf.ln(3)

    pdf.add_page()
    for caption, key in [
        ("Gambar 3. Perbandingan Respons Frekuensi pada Gangguan G1-G4", "freq_resp"),
        ("Gambar 4. Respons Daya Kendali SMR dan Perbandingan ITAE", "smr_bar"),
    ]:
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(0, 6, caption, new_x="LMARGIN", new_y="NEXT")
        pdf.image(str(charts[key]), w=186)
        pdf.ln(3)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(out_path))
    return out_path


def export_docx(
    cfg: dict[str, Any],
    m1: dict[str, Any],
    m2: dict[str, Any],
    m3: dict[str, Any],
    charts: dict[str, Path],
    out_path: Path,
) -> Path:
    """Bangun file laporan Word (.docx) menggunakan python-docx."""
    try:
        from docx import Document
        from docx.shared import Inches
    except ImportError as exc:
        raise ImportError("Library 'python-docx' belum terpasang. Jalankan: pip install python-docx") from exc

    info = _collect_summary_data(cfg, m1, m2, m3)
    scen = info["scen_row"]
    fop = info["fop"]
    hyb = info["hyb"]
    t = cfg["turbine"]
    F = cfg["frequency"]

    doc = Document()
    doc.add_heading(info["title"], level=0)
    doc.add_paragraph(
        f"Waktu Pengujian: {info['timestamp']}\n"
        f"Skenario Utama: {info['main_scenario']} (Tinggi Hub {int(scen['Tinggi_hub_m'])} m, Permukaan {scen['Permukaan']})"
    )

    doc.add_heading("1. Parameter Input & Tuning Kontroler FOPID", level=1)
    p_rows = [
        ("Turbin Angin", f"{t['name']} ({t['units']} unit) - {t['rated_kw']:.1f} kW"),
        ("Kecepatan Cut-in / Rated / Cut-out", f"{t['cut_in_ms']} / {t['rated_speed_ms']} / {t['cut_out_ms']} m/s (Diameter {t['rotor_diameter_m']} m)"),
        ("Beban Rata-rata / Puncak", f"{cfg['load']['mean_kw']:.2f} kW / {cfg['load']['peak_kw']:.2f} kW"),
        ("Parameter Sistem Frekuensi", f"f0={F['f0_hz']} Hz, H={F['H_s']} s, D={F['D_pu']} pu, Droop R={F['droop_R_pu']} pu"),
        ("Rentang SMR", f"Min {F['smr']['min_kw']} kW | Operasi {F['smr']['op_kw']} kW | Maks {F['smr']['max_kw']} kW"),
        ("PID Konvensional (Kp, Ki, Kd)", f"{F['pid_conventional']['Kp']}, {F['pid_conventional']['Ki']}, {F['pid_conventional']['Kd']}"),
        ("FOPID (Kp, Ki, Kd, lambda, mu)", f"{fop.Kp:.3f}, {fop.Ki:.3f}, {fop.Kd:.3f}, lambda={fop.lam:.3f}, mu={fop.mu:.3f} ({fop.method})"),
        ("ZOA-PID (Kp, Ki, Kd)", f"{m3['zoa_best'][0]:.4f}, {m3['zoa_best'][1]:.4f}, {m3['zoa_best'][2]:.4f}"),
    ]
    tbl_p = doc.add_table(rows=1, cols=2)
    tbl_p.style = "Table Grid"
    tbl_p.rows[0].cells[0].text = "Parameter"
    tbl_p.rows[0].cells[1].text = "Nilai Konfigurasi"
    for k, v in p_rows:
        rc = tbl_p.add_row().cells
        rc[0].text = k
        rc[1].text = v

    doc.add_heading("2. Ringkasan Analisis Kinerja & Statistik Sistem", level=1)
    doc.add_paragraph(
        f"Kecepatan angin rata-rata pada skenario {info['main_scenario']} adalah {fmt_id(scen['Kecepatan_angin_rata2_m_s'], 3)} m/s "
        f"dengan daya rata-rata PLTB {fmt_id(scen['Daya_rata2_kW'], 2)} kW (maksimum {fmt_id(scen['Daya_maks_kW'], 2)} kW) "
        f"dan Capacity Factor {fmt_id(scen['Capacity_factor_persen'], 2)}%. Operasi hibrida PLTB+SMR melayani "
        f"{fmt_id(hyb['beban_terlayani_persen'], 2)}% total energi beban tahunan."
    )

    c_cols = ["Pengendali", "ITAE Total", "Overshoot Maks (Hz)", "Undershoot Maks (Hz)", "Settling Maks (s)", "Std dPm (pu)"]
    tbl_c = doc.add_table(rows=1, cols=len(c_cols))
    tbl_c.style = "Table Grid"
    for i, col in enumerate(c_cols):
        tbl_c.rows[0].cells[i].text = col
    for row in info["ctrl_summary"]:
        rc = tbl_c.add_row().cells
        for i, col in enumerate(c_cols):
            rc[i].text = row[col]

    doc.add_heading("3. Tabel Detail Metrik per Gangguan (G1-G4)", level=1)
    d_cols = ["Pengendali", "Gangguan", "Deviasi Maks (Hz)", "Settling Time (s)", "ITAE", "Std dPm (pu)"]
    tbl_d = doc.add_table(rows=1, cols=len(d_cols))
    tbl_d.style = "Table Grid"
    for i, col in enumerate(d_cols):
        tbl_d.rows[0].cells[i].text = col
    for _, r in m3["comp"].iterrows():
        rc = tbl_d.add_row().cells
        rc[0].text = str(r["Pengendali"])
        rc[1].text = str(r["Gangguan"])
        rc[2].text = f"{r['Deviasi_maks_Hz']:.4f}"
        rc[3].text = f"{r['Settling_time_s']:.2f}"
        rc[4].text = f"{r['ITAE']:.4f}"
        rc[5].text = f"{r['Std_dPm_pu']:.5f}"

    doc.add_heading("4. Grafik Hasil Simulasi Resolusi Tinggi", level=1)
    for caption, key in [
        ("Gambar 1. Profil Kecepatan Angin, Kecepatan Putar Rotor, dan Daya Listrik PLTB", "wind_rotor"),
        ("Gambar 2. Klimatologi Energi Bulanan dan Kurva Durasi Daya", "clim_dur"),
        ("Gambar 3. Perbandingan Respons Frekuensi pada Gangguan G1-G4", "freq_resp"),
        ("Gambar 4. Respons Daya Kendali SMR dan Perbandingan ITAE", "smr_bar"),
    ]:
        doc.add_paragraph(caption)
        doc.add_picture(str(charts[key]), width=Inches(6.2))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path


def export_reports(
    cfg: dict[str, Any],
    m1: dict[str, Any],
    m2: dict[str, Any],
    m3: dict[str, Any],
    out_dir: Path | str | None = None,
    formats: Sequence[str] = ("pdf", "docx"),
    on_log: Any = None,
) -> dict[str, Path]:
    """Render grafik resolusi tinggi lalu ekspor laporan PDF dan/atau DOCX."""
    ensure_dirs()
    target_dir = Path(out_dir) if out_dir is not None else Path(cfg.get("reporting", {}).get("output_dir", LAPORAN_DIR))
    target_dir.mkdir(parents=True, exist_ok=True)
    dpi = int(cfg.get("reporting", {}).get("dpi", 220))
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if on_log:
        on_log(f"Menyiapkan grafik resolusi tinggi ({dpi} DPI) untuk laporan ...")
    charts = render_report_charts(cfg, m1, m2, m3, target_dir / f"grafik_{stamp}", dpi=dpi)

    produced: dict[str, Path] = {}
    fmt_set = {f.lower().strip(".") for f in formats}
    if "pdf" in fmt_set:
        pdf_path = export_pdf(cfg, m1, m2, m3, charts, target_dir / f"Laporan_Simulasi_PLTB_{stamp}.pdf")
        produced["pdf"] = pdf_path
        if on_log:
            on_log(f"Laporan PDF berhasil diekspor: {pdf_path}")
    if "docx" in fmt_set:
        docx_path = export_docx(cfg, m1, m2, m3, charts, target_dir / f"Laporan_Simulasi_PLTB_{stamp}.docx")
        produced["docx"] = docx_path
        if on_log:
            on_log(f"Laporan DOCX berhasil diekspor: {docx_path}")
    return produced
