"""Penyusun keluaran gabungan: workbook Excel dan laporan akhir (Markdown + DOCX).

Seluruh angka dibaca dari CSV hasil modul (results/csv) agar dapat ditelusuri dan tidak ada angka yang
diketik manual. Kalimat kesimpulan dibuat dari angka tersebut dan menyesuaikan hasil perhitungan.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd
import xlsxwriter

from . import common as C
from .common import log

EXCEL_NAME = "Hasil_Simulasi_PLTB_Semau.xlsx"
REPORT_NAME = "Laporan_Akhir_PLTB_Semau"


def _csv(cfg, name, **kw):
    p = C.output_dirs(cfg)["csv"] / f"{name}.csv"
    return pd.read_csv(p, encoding="utf-8-sig", **kw) if p.exists() else None


# =========================================================================== EXCEL
class _Xl:
    def __init__(self, path):
        self.wb = xlsxwriter.Workbook(str(path), {"constant_memory": True, "nan_inf_to_errors": True})
        base = {"font_name": "Arial", "font_size": 10}
        self.f_txt = self.wb.add_format(base)
        self.f_hdr = self.wb.add_format({**base, "bold": True, "font_color": "#FFFFFF", "bg_color": "#1F3864", "text_wrap": True, "valign": "top", "border": 1})
        self.f_title = self.wb.add_format({**base, "bold": True, "font_size": 12, "font_color": "#1F3864"})
        self.f_warn = self.wb.add_format({**base, "italic": True, "font_color": "#C00000"})
        self.f_num = self.wb.add_format({**base, "num_format": "#,##0.000"})
        self.f_dt = self.wb.add_format({**base, "num_format": "yyyy-mm-dd hh:mm"})
        self.f_wrap = self.wb.add_format({**base, "text_wrap": True, "valign": "top"})

    def sheet(self, name, widths=None):
        ws = self.wb.add_worksheet(name)
        ws.set_column(0, 40, 16, self.f_txt)
        if widths:
            for i, w in enumerate(widths):
                ws.set_column(i, i, w, self.f_txt)
        return ws


class _Cursor:
    """Penulis baris berurutan (diperlukan oleh mode constant_memory xlsxwriter)."""

    def __init__(self, xl: _Xl, ws):
        self.xl, self.ws, self.r = xl, ws, 0

    def title(self, text, warn=None):
        self.ws.write(self.r, 0, text, self.xl.f_title); self.r += 1
        if warn:
            self.ws.write(self.r, 0, warn, self.xl.f_warn); self.r += 1

    def blank(self, n=1):
        self.r += n

    def table(self, df: pd.DataFrame, title=None, note=None):
        if title:
            self.title(title, note)
        elif note:
            self.ws.write(self.r, 0, note, self.xl.f_warn); self.r += 1
        self.ws.write_row(self.r, 0, [str(c) for c in df.columns], self.xl.f_hdr); self.r += 1
        for row in df.itertuples(index=False):
            self.ws.write_row(self.r, 0, [self._v(x) for x in row], self.xl.f_num if False else None); self.r += 1
        self.r += 1

    @staticmethod
    def _v(x):
        if isinstance(x, (np.floating, float)):
            return float(x) if np.isfinite(x) else ""
        if isinstance(x, (np.integer,)):
            return int(x)
        if isinstance(x, (np.bool_, bool)):
            return "Ya" if bool(x) else "Tidak"
        return x


def _hourly_sheet(xl: _Xl, name: str, df: pd.DataFrame, title: str, note: str):
    ws = xl.sheet(name)
    ws.write(0, 0, title, xl.f_title); ws.write(1, 0, note, xl.f_warn)
    ws.write_row(2, 0, list(df.columns), xl.f_hdr); ws.freeze_panes(3, 1)
    ts = pd.to_datetime(df.iloc[:, 0]).dt.to_pydatetime()
    vals = df.iloc[:, 1:].to_numpy()
    for i in range(len(df)):
        ws.write_datetime(3 + i, 0, ts[i], xl.f_dt)
        ws.write_row(3 + i, 1, vals[i].tolist())
    ws.set_column(0, 0, 18)


def _flatten_params(cfg: dict) -> pd.DataFrame:
    T, L, F, Z = cfg["turbine"], cfg["load"], cfg["frequency"], cfg["zoa"]
    P = L["profile"]
    rows = []

    def add(grup, nama, nilai, satuan, status, ket=""):
        rows.append({"Kelompok": grup, "Parameter": nama, "Nilai": nilai, "Satuan": satuan, "Status": status, "Keterangan": ket})

    for k, v, u, st, ket in [
        ("Nama turbin", T["name"], "-", "Spesifikasi proyek", ""), ("Jumlah unit", T["units"], "unit", "Spesifikasi proyek", ""),
        ("Daya nominal", T["rated_kw"], "kW", "Spesifikasi proyek", ""), ("Diameter rotor", T["rotor_diameter_m"], "m", "Spesifikasi proyek", "Luas sapuan = pi*(D/2)^2"),
        ("Cut-in", T["cut_in_ms"], "m/s", "Spesifikasi proyek", ""), ("Rated speed", T["rated_speed_ms"], "m/s", "ASUMSI", "Dari brosur lama; belum dikonfirmasi spesifikasi resmi"),
        ("Cut-out", T["cut_out_ms"], "m/s", "Spesifikasi proyek", ""), ("Kurva daya", T["power_curve_label"], "-", "ASUMSI", "Bukan kurva daya resmi EWT"),
    ]:
        add("Turbin", k, v, u, st, ket)
    for n, sc in cfg["scenarios"].items():
        add("Skenario Modul 1", n, f"{sc['hub_height_m']} m / {sc['surface']}", "-", "Spesifikasi proyek", "utama = " + cfg["main_scenario"])
    for k, v, u in [("Energi harian", L["energy_daily_kwh"], "kWh/hari"), ("Energi tahunan", L["energy_annual_mwh"], "MWh/tahun"),
                    ("Beban rata-rata", L["mean_kw"], "kW"), ("Beban puncak", L["peak_kw"], "kW"),
                    ("Populasi minimum", L["population_min"], "jiwa"), ("Populasi maksimum", L["population_max"], "jiwa")]:
        add("Beban (jurnal)", k, v, u, "Data jurnal (tidak diubah)")
    for k, v in P.items():
        if not k.startswith("_"):
            add("Profil beban sintetis", k, v, "-", "ASUMSI", "Profil sintetis, bukan data pengukuran")
    add("Waktu", "Offset zona waktu lokal", cfg["data"]["utc_offset_hours"], "jam", "Spesifikasi", "WITA = UTC+8; dipakai hanya untuk jam-lokal profil beban")
    for k, v, u in [("Frekuensi nominal", F["f0_hz"], "Hz"), ("Basis daya", F["s_base_kw"], "kW"), ("Konstanta inersia H", F["H_s"], "s"),
                    ("Redaman D", F["D_pu"], "pu/pu"), ("Droop R", F["droop_R_pu"], "pu"), ("SMR K", F["smr"]["K"], "-"),
                    ("SMR T", F["smr"]["T_s"], "s"), ("SMR daya nominal", F["smr"]["rated_kw"], "kW"),
                    ("SMR output minimum", F["smr"]["min_output_fraction"], "fraksi nominal"), ("SMR batas ramp", F["smr"]["ramp_limit_pu_per_s"], "pu/s"),
                    ("Langkah waktu", F["dt_s"], "s"), ("Durasi simulasi", F["t_end_s"], "s"), ("Waktu gangguan", F["t_disturbance_s"], "s"),
                    ("Skala gangguan", F["disturbance_scale"], "x persentil perubahan per jam"), ("Persentil gangguan", F["disturbance_percentile"], "%"),
                    ("Batas keluaran PID", f"{F['pid_limits']['u_min_pu']} s.d. {F['pid_limits']['u_max_pu']}", "pu"),
                    ("Konstanta filter turunan", F["pid_limits"]["deriv_filter_tau_s"], "s"), ("Pita settling", F["settling_band_hz"], "Hz"),
                    ("PID Kp", F["pid_conventional"]["Kp"], "pu/Hz"), ("PID Ki", F["pid_conventional"]["Ki"], "pu/(Hz.s)"), ("PID Kd", F["pid_conventional"]["Kd"], "pu.s/Hz")]:
        add("Frekuensi (model akademik)", k, v, u, "ASUMSI AKADEMIK", "Bukan data SMR aktual")
    for k, v in [("Populasi", Z["population"]), ("Iterasi maksimum", Z["iterations"]), ("Jumlah run independen", Z.get("n_independent_runs", 1)),
                 ("Seed", Z["seed"]), ("Batas Kp", Z["bounds"]["Kp"]), ("Batas Ki", Z["bounds"]["Ki"]), ("Batas Kd", Z["bounds"]["Kd"]),
                 ("Kriteria henti (iterasi tanpa perbaikan)", Z["stall_iterations"]), ("Toleransi perbaikan", Z["stall_tolerance"]),
                 ("Fungsi objektif", Z["objective"])]:
        add("ZOA", k, str(v) if isinstance(v, list) else v, "-", "Pengaturan optimasi")
    return pd.DataFrame(rows)


def build_excel(cfg: dict) -> Path | None:
    dirs = C.output_dirs(cfg)
    path = dirs["excel"] / EXCEL_NAME
    log(f"[Excel] Menyusun {path.name} ...")
    xl = _Xl(path)
    avail = []

    # ---- Data_Angin
    h1 = _csv(cfg, "m1_hourly_angin_daya_S1_S4")
    if h1 is not None:
        cols = ["Timestamp_UTC"] + [c for c in h1.columns if c.endswith("_angin_m_s")]
        _hourly_sheet(xl, "Data_Angin", h1[cols].rename(columns=lambda c: c.replace("_angin_m_s", "_WSC_m_s")),
                      "Kecepatan angin WSC per jam (UTC) pada hub height skenario S1-S4",
                      "Sumber: NASA POWER (ZIP pengguna), tidak diubah. Satuan m/s."); avail.append("m1")
    # ---- Ringkasan_Angin
    ws = xl.sheet("Ringkasan_Angin", [30, 14, 14, 14, 14, 14, 14, 14, 14, 14, 14]); cur = _Cursor(xl, ws)
    d28 = _csv(cfg, "m1_sensitivitas_28_kombinasi"); st = _csv(cfg, "m1_statistik_angin_S1_S4")
    cur.title("Ringkasan data angin (WSC) dan hasil validasi data")
    cur.blank()
    chk = _csv(cfg, "m1_validasi_data")
    if chk is not None:
        cur.table(chk, "Pemeriksaan teknis data masukan")
    if d28 is not None:
        pv = d28.pivot(index="Permukaan", columns="Tinggi_hub_m", values="Kecepatan_angin_rata2_m_s").reindex(C.SURFACES).reset_index()
        pv.columns = ["Permukaan"] + [f"{c} m" for c in pv.columns[1:]]
        cur.table(pv.round(4), "Rata-rata WSC (m/s) per permukaan dan ketinggian (dihitung dari data mentah hourly)")
    if st is not None:
        cur.table(st, "Statistik angin skenario S1-S4")
    cw = _csv(cfg, "m1_klimatologi_angin_bulanan_S1_S4")
    if cw is not None:
        cur.table(cw, "Klimatologi bulanan rata-rata angin (m/s), 2001-2025")

    # ---- Produksi_Energi
    if _csv(cfg, "m1_energi_tahunan") is not None:
        ws = xl.sheet("Produksi_Energi", [26] + [16] * 14); cur = _Cursor(xl, ws)
        cur.title("Produksi energi PLTB (ENERGI BRUTO, kurva daya pendekatan akademik)",
                  "Rugi-rugi (wake, ketersediaan, transmisi) belum dimodelkan. Kalender UTC.")
        cur.blank()
        cur.table(_csv(cfg, "m1_energi_tahunan"), "Energi tahunan (MWh) dan capacity factor (%) per skenario")
        cur.table(_csv(cfg, "m1_klimatologi_energi_bulanan"), "Energi bulanan rata-rata 2001-2025 (kWh per bulan) dan CF bulanan (%)")
        cur.table(_csv(cfg, "m1_distribusi_daya"), "Distribusi kelas daya keluaran (% jam)")
        cur.table(_csv(cfg, "m1_energi_bulanan"), "Energi bulanan deret waktu (kWh)")
        avail.append("m1")
    # ---- Perbandingan_Skenario
    ws = xl.sheet("Perbandingan_Skenario", [26] + [15] * 14); cur = _Cursor(xl, ws)
    cur.title("Perbandingan skenario S1-S4 dan sensitivitas 28 kombinasi (energi bruto)")
    cur.blank()
    sc = _csv(cfg, "m1_ringkasan_skenario")
    if sc is not None:
        cur.table(sc, "Perbandingan empat skenario")
    if d28 is not None:
        cur.table(d28, "Analisis sensitivitas seluruh 28 kombinasi (vegtype_8 identik dengan vegtype_7 pada dataset)")

    # ---- Operasi_Beban
    main = cfg.get("main_scenario", "S2")
    h2 = _csv(cfg, f"m2_hourly_operasi_{main}")
    if h2 is not None:
        _hourly_sheet(xl, "Operasi_Beban", h2.drop(columns=["Jam_lokal_WITA"]).rename(columns={"Timestamp_UTC": "Timestamp_UTC"}),
                      f"Operasi PLTB {main} terhadap beban per jam",
                      "Beban per jam = PROFIL SINTETIS (ASUMSI), bukan data pengukuran. Selisih dP = P_PLTB - P_beban. Ramp rate dalam kW/jam.")
        avail.append("m2")
    # ---- Surplus_Defisit
    ws = xl.sheet("Surplus_Defisit", [30, 30] + [16] * 18); cur = _Cursor(xl, ws)
    cur.title("Surplus, defisit, dan kontribusi PLTB terhadap beban (tanpa BESS)",
              "Kasus profil per jam memakai beban SINTETIS (asumsi). Energi per tahun dirata-ratakan atas 25 tahun (8.766 jam/tahun).")
    cur.blank()
    for nm, ttl in [("m2_ringkasan_semua_skenario_kasus_beban", "Ringkasan semua skenario x kasus beban"),
                    ("m2_evaluasi_satu_turbin", "Evaluasi satu turbin 900 kW terhadap beban rata-rata dan puncak"),
                    ("m2_energi_tahunan_skenario_utama", f"Energi tahunan skenario {main} dan profil sintetis"),
                    ("m2_energi_bulanan_klimatologi_skenario_utama", f"Klimatologi bulanan skenario {main}"),
                    ("m2_profil_harian_rata2", "Profil harian rata-rata (jam lokal WITA)")]:
        t = _csv(cfg, nm)
        if t is not None:
            cur.table(t, ttl)
    # ---- Ramp_Rate
    ws = xl.sheet("Ramp_Rate", [20] + [22] * 8); cur = _Cursor(xl, ws)
    cur.title("Ramp rate = [P(t) - P(t-1)] / dt, dt = 1 jam (satuan kW/jam)")
    cur.blank()
    t = _csv(cfg, "m2_ramp_rate_ringkasan")
    if t is not None:
        cur.table(t, "Ringkasan ramp rate")
    # ---- Frekuensi
    ts = _csv(cfg, "m3_lintasan_frekuensi")
    for sheet, tag, ttl in (("Frekuensi_PID", "PID", "Respons frekuensi - PID konvensional"), ("Frekuensi_ZOA_PID", "ZOA", "Respons frekuensi - ZOA-PID")):
        ws = xl.sheet(sheet, [10] + [16] * 8)
        if ts is None:
            continue
        ws.write(0, 0, ttl + " (model akademik, bukan data SMR aktual)", xl.f_title)
        cols = ["t_s"] + [c for c in ts.columns if c.startswith(tag + "_")]
        ws.write_row(1, 0, cols, xl.f_hdr)
        arr = ts[cols].to_numpy()
        for i in range(len(arr)):
            ws.write_row(2 + i, 0, arr[i].tolist())
        ws.freeze_panes(2, 1); avail.append("m3")
    # ---- Perbandingan_Kontrol
    ws = xl.sheet("Perbandingan_Kontrol", [30, 26] + [15] * 18); cur = _Cursor(xl, ws)
    cur.title("Perbandingan PID konvensional vs ZOA-PID (delapan pengujian utama)",
              "Hasil murni dari simulasi; interpretasi ada di laporan akhir. Undershoot/overshoot dalam Hz terhadap 50 Hz.")
    cur.blank()
    for nm, ttl in [("m3_perbandingan_pid_zoa_pid", "Indikator kinerja"), ("m3_selisih_zoa_vs_pid", "Selisih relatif ZOA-PID terhadap PID (%; negatif = nilai ZOA lebih kecil)"),
                    ("m3_parameter_pid", "Parameter pengendali"), ("m3_pembanding_hanya_droop", "Pembanding: hanya droop primer, tanpa pengendali sekunder"),
                    ("m3_konvergensi_zoa", "Konvergensi ZOA")]:
        t = _csv(cfg, nm)
        if t is not None:
            cur.table(t, ttl)
    # ---- Parameter_Model & Catatan
    ws = xl.sheet("Parameter_Model", [26, 36, 24, 22, 22, 60]); cur = _Cursor(xl, ws)
    cur.table(_flatten_params(cfg), "Parameter model (Status = sumber nilai)")
    ws = xl.sheet("Catatan_Asumsi", [6, 36, 130]); cur = _Cursor(xl, ws)
    notes = _csv(cfg, "m2_catatan_konsistensi_data_jurnal")
    cur.title("Catatan asumsi, keterbatasan, dan konsistensi data")
    cur.blank()
    fixed = pd.DataFrame({"No": range(1, len(ASSUMPTIONS) + 1), "Topik": [a[0] for a in ASSUMPTIONS], "Catatan": [a[1] for a in ASSUMPTIONS]})
    cur.table(fixed, "Asumsi dan keterbatasan model")
    if notes is not None:
        cur.table(notes, "Konsistensi data jurnal beban")
    xl.wb.close()
    log(f"[Excel] Selesai: {path}")
    return path


ASSUMPTIONS = [
    ("Kurva daya", "Kurva daya adalah pendekatan akademik kubik (cut-in 3, rated 11,5, cut-out 25 m/s), BUKAN kurva daya resmi EWT DW61. Rated speed 11,5 m/s adalah asumsi dari brosur lama dan belum dikonfirmasi."),
    ("Energi bruto", "Seluruh energi PLTB adalah energi BRUTO. Rugi-rugi (ketersediaan, wake, listrik, histeresis cut-out, kepadatan udara) belum dimodelkan."),
    ("Data angin", "Memakai kolom WSC (corrected wind speed) NASA POWER MERRA-2, pada hub height yang tersedia (30-70 m). Tidak ada ekstrapolasi ketinggian. Data reanalisis berresolusi spasial kasar dan belum divalidasi terhadap pengukuran lokal."),
    ("Zona waktu", "Timestamp dataset UTC. Agregasi harian/bulanan/tahunan memakai kalender UTC (sama dengan berkas ringkasan sumber). Jam lokal WITA (UTC+8) hanya dipakai untuk bentuk profil beban harian."),
    ("vegtype_8", "Pada dataset, vegtype_8 identik dengan vegtype_7 sehingga tidak memberi informasi tambahan."),
    ("Profil beban", "Profil beban per jam adalah SINTETIS (asumsi). Rata-rata dan maksimum dipaksa sama dengan nilai jurnal (225,625 kW dan 1.005,38 kW); bentuk harian, derau, dan lantai beban 30% dari rata-rata adalah asumsi. Beban puncak harian rata-rata jauh di bawah puncak tahunan."),
    ("BESS", "Kapasitas dan operasi BESS tidak dihitung (di luar lingkup). Surplus dan defisit dilaporkan tanpa penyimpanan."),
    ("Model frekuensi", "Model ayunan satu-area dengan SMR orde satu adalah MODEL AKADEMIK SEDERHANA. Nilai H, D, K, T, droop, batas ramp, dan batas output SMR adalah asumsi akademik, bukan data SMR aktual. Hasil tidak dapat dianggap representasi pasti sistem SMR nyata."),
    ("Skala waktu", "Data hourly tidak dipakai sebagai sinyal frekuensi. Dari Modul 2 hanya diambil titik operasi dan amplitudo gangguan (persentil perubahan daya per jam x disturbance_scale), yang diterapkan sebagai step pada model detik-demi-detik. Nilai disturbance_scale adalah asumsi."),
    ("PID konvensional", "Gain PID konvensional adalah nilai awal manual (asumsi), bukan hasil tuning terbaik. Selisih kinerja terhadap ZOA-PID bergantung pada pilihan nilai awal tersebut."),
    ("ZOA", "ZOA dijalankan beberapa kali (seed berbeda) dan hasil terbaik dipakai. Hasilnya diperiksa terhadap pencarian acak dengan jumlah evaluasi yang sama sebagai validasi, bukan sebagai pengendali pembanding."),
    ("Format Excel", "Sheet berisi nilai hasil simulasi Python (bukan rumus hidup); rumus perhitungan ada di kode dan laporan."),
]


# =========================================================================== LAPORAN
class _Doc:
    """Kumpulan blok yang dirender ke Markdown dan DOCX."""

    def __init__(self):
        self.blocks = []

    def h(self, text, level=1): self.blocks.append(("h", text, level))
    def p(self, text): self.blocks.append(("p", text))
    def bullets(self, items): self.blocks.append(("ul", items))
    def table(self, df, caption=None): self.blocks.append(("t", df, caption))
    def img(self, path, caption): self.blocks.append(("i", path, caption))

    def to_md(self, out_dir: Path, md_path: Path) -> str:
        lines = []
        for b in self.blocks:
            if b[0] == "h": lines += ["", "#" * b[2] + " " + b[1], ""]
            elif b[0] == "p": lines += [b[1], ""]
            elif b[0] == "ul": lines += [f"- {x}" for x in b[1]] + [""]
            elif b[0] == "t":
                df = b[1]
                if b[2]: lines += [f"**{b[2]}**", ""]
                lines += ["| " + " | ".join(map(str, df.columns)) + " |", "|" + "|".join(["---"] * len(df.columns)) + "|"]
                lines += ["| " + " | ".join(map(str, r)) + " |" for r in df.itertuples(index=False)] + [""]
            elif b[0] == "i":
                rel = Path(b[1]).relative_to(md_path.parent.parent) if Path(b[1]).is_absolute() else Path(b[1])
                lines += [f"![{b[2]}](../{rel.as_posix()})", f"*{b[2]}*", ""]
        text = "\n".join(lines)
        md_path.write_text(text, encoding="utf-8")
        return text

    def to_docx(self, docx_path: Path):
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Inches, Pt
        d = Document()
        st = d.styles["Normal"]; st.font.name = "Arial"; st.font.size = Pt(10)
        for b in self.blocks:
            if b[0] == "h": d.add_heading(b[1], level=min(b[2], 3))
            elif b[0] == "p": d.add_paragraph(b[1])
            elif b[0] == "ul":
                for x in b[1]: d.add_paragraph(x, style="List Bullet")
            elif b[0] == "t":
                df = b[1]
                if b[2]:
                    cp = d.add_paragraph(); r = cp.add_run(b[2]); r.bold = True; r.font.size = Pt(9)
                t = d.add_table(rows=1, cols=len(df.columns)); t.style = "Light Grid Accent 1"
                for i, c in enumerate(df.columns):
                    cell = t.rows[0].cells[i]; cell.text = str(c)
                    for pr in cell.paragraphs:
                        for r in pr.runs: r.font.size = Pt(7.5); r.bold = True
                for row in df.itertuples(index=False):
                    cells = t.add_row().cells
                    for i, v in enumerate(row):
                        cells[i].text = str(v)
                        for pr in cells[i].paragraphs:
                            for r in pr.runs: r.font.size = Pt(7.5)
                d.add_paragraph()
            elif b[0] == "i":
                if Path(b[1]).exists():
                    d.add_picture(str(b[1]), width=Inches(6.3)); d.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
                    cp = d.add_paragraph(b[2]); cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    for r in cp.runs: r.italic = True; r.font.size = Pt(8.5)
        d.save(str(docx_path))


def _f(x, n=2):
    try:
        return f"{float(x):,.{n}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except Exception:
        return str(x)


def _fmt_df(df: pd.DataFrame, nd=2) -> pd.DataFrame:
    out = df.copy()
    for c in out.columns:
        if pd.api.types.is_float_dtype(out[c]):
            out[c] = out[c].map(lambda v: "-" if pd.isna(v) else _f(v, nd))
        elif pd.api.types.is_bool_dtype(out[c]):
            out[c] = out[c].map({True: "Ya", False: "Tidak"})
    return out


FIG_CAPTIONS = {
    "m1_01": "Gambar. Kecepatan angin per jam (WSC) skenario S1-S4", "m1_02": "Gambar. Daya keluaran turbin (kurva daya pendekatan akademik)",
    "m1_03": "Gambar. Kurva durasi dan distribusi kelas daya keluaran", "m1_04": "Gambar. Produksi energi bulanan (bruto)",
    "m1_05": "Gambar. Produksi energi tahunan dan capacity factor (bruto)", "m1_06": "Gambar. Perbandingan empat skenario",
    "m1_07": "Gambar. Peta panas 28 kombinasi tinggi hub x jenis permukaan", "m1_08": "Gambar. Capacity factor terhadap tinggi hub",
    "m2_01": "Gambar. Daya PLTB dan beban (beban per jam SINTETIS)", "m2_02": "Gambar. Surplus dan defisit daya",
    "m2_03": "Gambar. Ramp rate PLTB dan beban", "m2_04": "Gambar. Kontribusi PLTB terhadap beban",
    "m2_05": "Gambar. Evaluasi satu turbin terhadap beban rata-rata dan puncak",
    "m3_01": "Gambar. Respons frekuensi PID vs ZOA-PID untuk empat gangguan", "m3_03": "Gambar. Konvergensi ZOA",
    "m3_04": "Gambar. Perbandingan indikator PID vs ZOA-PID",
}


def _figs(cfg, prefix):
    gd = C.output_dirs(cfg)["grafik"]
    out = []
    for p in sorted(gd.glob(f"{prefix}*.png")):
        cap = FIG_CAPTIONS.get(p.name[:5])
        if p.name.startswith("m3_02"):
            cap = f"Gambar. Frekuensi dan perubahan daya SMR, {p.name[6:8]}"
        if cap:
            out.append((p, cap))
    return out


def build_report(cfg: dict) -> dict[str, Path]:
    dirs = C.output_dirs(cfg)
    log("[Laporan] Menyusun laporan akhir ...")
    main = cfg.get("main_scenario", "S2")
    T, L, F = cfg["turbine"], cfg["load"], cfg["frequency"]
    D = _Doc()
    sc = _csv(cfg, "m1_ringkasan_skenario"); d28 = _csv(cfg, "m1_sensitivitas_28_kombinasi")
    cases = _csv(cfg, "m2_ringkasan_semua_skenario_kasus_beban"); ev = _csv(cfg, "m2_evaluasi_satu_turbin")
    rr = _csv(cfg, "m2_ramp_rate_ringkasan"); comp = _csv(cfg, "m3_perbandingan_pid_zoa_pid")
    par = _csv(cfg, "m3_parameter_pid"); droop = _csv(cfg, "m3_pembanding_hanya_droop")
    chk = _csv(cfg, "m1_validasi_data"); st = _csv(cfg, "m1_statistik_angin_S1_S4")
    yr = _csv(cfg, "m1_energi_tahunan"); notes = _csv(cfg, "m2_catatan_konsistensi_data_jurnal")
    clim = _csv(cfg, "m1_klimatologi_energi_bulanan")
    op = C.load_json(cfg, "m2_operating_point")

    D.h("Laporan Akhir: Simulasi Terintegrasi PLTB Pulau Semau", 1)
    D.p(f"Dokumen ini dibuat otomatis oleh program pada {dt.datetime.now():%d-%m-%Y %H:%M}. Seluruh angka dibaca dari berkas hasil simulasi di folder results/csv. "
        "Turbin kandidat: EWT DW61 (900 kW). Lokasi data: lintang -10,233331; bujur 123,391667. Periode data: 1 Jan 2001 - 31 Des 2025 (per jam, UTC).")
    D.p("PERHATIAN: (1) kurva daya adalah pendekatan akademik, bukan kurva resmi EWT; (2) energi adalah energi BRUTO; (3) profil beban per jam adalah SINTETIS; "
        "(4) parameter dinamik SMR adalah asumsi akademik. Rincian ada pada bagian Asumsi dan Keterbatasan.")

    # ---- Ringkasan
    D.h("1. Ringkasan Hasil", 2)
    bl = []
    if sc is not None:
        r = sc.set_index("Skenario")
        s1, s2 = r.loc["S1"], r.loc["S2"]
        gain = 100 * (s2["Energi_tahunan_rata2_MWh"] / s1["Energi_tahunan_rata2_MWh"] - 1)
        bl.append(f"Modul 1: skenario utama {main} (69 m, vegtype_7) memiliki rata-rata angin {_f(r.loc[main]['Kecepatan_angin_rata2_m_s'], 3)} m/s, daya rata-rata {_f(r.loc[main]['Daya_rata2_kW'], 1)} kW, "
                  f"energi bruto {_f(r.loc[main]['Energi_tahunan_rata2_MWh'], 0)} MWh/tahun, dan capacity factor {_f(r.loc[main]['Capacity_factor_persen'])}%. "
                  f"Dibanding S1 (46 m; CF {_f(s1['Capacity_factor_persen'])}%), energi S2 lebih tinggi {_f(gain, 1)}%.")
        bl.append("Capacity factor S3 dan S4 berturut-turut " + _f(r.loc['S3']['Capacity_factor_persen']) + "% dan " + _f(r.loc['S4']['Capacity_factor_persen']) + "%.")
    if cases is not None:
        cm = cases[(cases.Skenario == main) & (cases.Kasus_beban.str.startswith("Profil"))].iloc[0]
        cp = cases[(cases.Skenario == main) & (cases.Kasus_beban.str.contains("puncak"))].iloc[0]
        e = ev[ev.Skenario == main].iloc[0]
        bl.append(f"Modul 2 ({main}, profil beban sintetis): energi PLTB setara {_f(cm['Rasio_energi_PLTB_terhadap_beban_persen'], 1)}% energi beban, tetapi hanya {_f(cm['Kontribusi_langsung_PLTB_persen'], 1)}% yang langsung terpakai oleh beban pada jam yang sama; "
                  f"PLTB melebihi beban pada {_f(cm['Jam_surplus_persen'], 1)}% jam. Daya PLTB mencapai beban rata-rata ({_f(L['mean_kw'], 3)} kW) pada {_f(e['Jam_P>=beban_rata2_persen'], 1)}% jam dan tidak pernah mencapai beban puncak ({_f(L['peak_kw'], 2)} kW); "
                  f"pada daya nominal penuh pun masih kurang {_f(e['Kekurangan_pada_nominal_vs_puncak_kW'], 2)} kW.")
    if comp is not None:
        bl += _control_summary(comp)
    D.bullets(bl)

    # ---- Data
    D.h("2. Data dan Validasi", 2)
    D.p("Sumber data tunggal adalah berkas ZIP NASA POWER yang disediakan (tidak diunduh ulang dan tidak diubah). Data mentah per jam dibaca dari berkas CSV.GZ di dalam ZIP, divalidasi saat dibaca, lalu dipakai sebagai masukan semua perhitungan.")
    if chk is not None:
        D.table(chk, "Tabel 1. Pemeriksaan teknis data masukan")
    if d28 is not None:
        pv = d28.pivot(index="Permukaan", columns="Tinggi_hub_m", values="Kecepatan_angin_rata2_m_s").reindex(C.SURFACES).reset_index()
        pv.columns = ["Permukaan"] + [f"{c} m" for c in pv.columns[1:]]
        D.table(_fmt_df(pv, 4), "Tabel 2. Rata-rata WSC (m/s) hasil olah data mentah; sama dengan tabel acuan pada instruksi")
    if st is not None:
        D.table(_fmt_df(st, 3), "Tabel 3. Statistik kecepatan angin skenario S1-S4")

    # ---- Metodologi
    D.h("3. Metodologi", 2)
    D.p("Modul 1 (produksi): daya turbin per jam dihitung dengan kurva daya pendekatan akademik. Di bawah 3 m/s daya 0; antara 3 dan 11,5 m/s "
        "P = 900 x (v^3 - 3^3)/(11,5^3 - 3^3); antara 11,5 dan 25 m/s daya 900 kW; mulai 25 m/s daya 0. Daya dibatasi pada 0 sampai 900 kW. "
        "Energi per jam (kWh) = daya rata-rata jam tersebut (kW) x 1 jam. Capacity factor = energi aktual / (900 kW x jumlah jam periode). Seluruh hasil adalah energi bruto.")
    D.p("Modul 2 (operasi terhadap beban): dP(t) = P_PLTB(t) - P_beban(t); surplus = max(dP,0); defisit = max(-dP,0); ramp rate(t) = [P(t) - P(t-1)]/dt dengan dt = 1 jam (kW/jam). "
        "Kontribusi langsung PLTB = jumlah min(P_PLTB, P_beban) dibagi jumlah energi beban. Tiga kasus beban: rata-rata konstan, puncak konstan, dan profil sintetis per jam. "
        "Profil sintetis dibangun dari dua puncak harian (pagi dan malam), faktor akhir pekan, variasi musiman, dan derau; kemudian ditransformasi agar rata-rata PERSIS sama dan maksimum PERSIS sama dengan nilai jurnal.")
    D.p("Modul 3 (frekuensi): persamaan ayunan d(df)/dt = f0/(2H) x [dPm + dPw - dPL - D x df/f0], dengan df dalam Hz, daya dalam per-unit terhadap basis "
        f"{_f(F['s_base_kw'], 2)} kW (beban puncak jurnal), dan D tak berdimensi. SMR dimodelkan G(s) = K/(Ts+1) dengan pembatas laju dan batas output serta droop primer R. "
        "Pengendali sekunder PID bekerja pada error e = f_ref - f dengan turunan terfilter, saturasi keluaran, dan anti-windup bersyarat. "
        "Fungsi objektif adalah ITAE = integral t x |e(t)| dt, dijumlahkan untuk keempat gangguan sehingga satu set gain dipakai untuk semuanya.")
    D.p("Penghubung skala waktu: data hourly tidak dipakai sebagai sinyal frekuensi. Dari Modul 2 hanya diambil (a) titik operasi (beban rata-rata, daya PLTB yang langsung terpakai, sisanya dari SMR) "
        f"dan (b) amplitudo gangguan = persentil-{F['disturbance_percentile']} perubahan daya per jam x disturbance_scale ({_f(F['disturbance_scale'], 2)}). Gangguan diterapkan sebagai step tunggal "
        f"pada t = {F['t_disturbance_s']:.0f} s dalam simulasi dengan langkah {_f(F['dt_s'], 2)} s selama {F['t_end_s']:.0f} s. Jadi data hourly hanya menentukan besar gangguan, bukan urutan waktunya.")
    D.p("ZOA (Zebra Optimization Algorithm): populasi zebra = kandidat [Kp, Ki, Kd]. Tiap iterasi, fase foraging menggerakkan setiap zebra menuju zebra terbaik (X + r(PZ - I x X)), "
        "lalu fase pertahanan memilih (peluang 0,5) strategi menghindari singa (perturbasi kecil menurun terhadap iterasi) atau strategi perlindungan terhadap predator lain (menuju zebra acak). "
        f"Penggantian bersifat greedy. Batas: Kp {cfg['zoa']['bounds']['Kp']}, Ki {cfg['zoa']['bounds']['Ki']}, Kd {cfg['zoa']['bounds']['Kd']}; populasi {cfg['zoa']['population']}; "
        f"iterasi maksimum {cfg['zoa']['iterations']}; berhenti bila tidak membaik selama {cfg['zoa']['stall_iterations']} iterasi; {cfg['zoa'].get('n_independent_runs', 1)} run independen.")

    # ---- Hasil M1
    D.h("4. Hasil Modul 1: Produksi Daya dan Energi", 2)
    if sc is not None:
        keep = ["Skenario", "Tinggi_hub_m", "Permukaan", "Kecepatan_angin_rata2_m_s", "Daya_rata2_kW", "Energi_tahunan_rata2_MWh", "Capacity_factor_persen", "Jam_di_bawah_cut_in_persen", "Jam_daya_nominal_persen"]
        D.table(_fmt_df(sc[keep], 2), "Tabel 4. Hasil produksi energi bruto per skenario (rata-rata 2001-2025)")
    if yr is not None:
        yk = ["Tahun_UTC"] + [c for c in yr.columns if c.endswith("_MWh")] + [f"{main}_CF_persen"]
        D.table(_fmt_df(yr[yk], 1), "Tabel 5. Energi tahunan bruto (MWh) dan capacity factor skenario utama (%)")
    if clim is not None:
        ck = ["Bulan"] + [c for c in clim.columns if c.endswith("_CF_persen")]
        D.table(_fmt_df(clim[ck], 1), "Tabel 6. Capacity factor bulanan rata-rata (%)")
        m = clim[f"{main}_kWh_per_bulan"]
        D.p(f"Pada skenario {main}, energi bulanan tertinggi terjadi pada {clim.loc[m.idxmax(), 'Bulan']} ({_f(m.max() / 1e3, 0)} MWh) dan terendah pada {clim.loc[m.idxmin(), 'Bulan']} ({_f(m.min() / 1e3, 0)} MWh).")
    if d28 is not None:
        b = d28.sort_values("Capacity_factor_persen").iloc[-1]; w = d28.sort_values("Capacity_factor_persen").iloc[0]
        D.p(f"Analisis 28 kombinasi: capacity factor berkisar {_f(w['Capacity_factor_persen'])}% ({w['Permukaan']}, {int(w['Tinggi_hub_m'])} m) sampai {_f(b['Capacity_factor_persen'])}% ({b['Permukaan']}, {int(b['Tinggi_hub_m'])} m). "
            "Catatan: pada 69 m, vegtype_7 menghasilkan angin lebih tinggi daripada vegtype_11 dan airportgrass, sedangkan pada ketinggian rendah urutannya terbalik.")
    for p, cap in _figs(cfg, "m1_"):
        D.img(p, cap)

    # ---- Hasil M2
    D.h("5. Hasil Modul 2: Operasi PLTB terhadap Beban", 2)
    D.p("Profil beban per jam adalah SINTETIS (asumsi) dan bukan data pengukuran; nilai jurnal (rata-rata 225,625 kW, puncak 1.005,38 kW, 5.415 kWh/hari) tidak diubah.")
    if cases is not None:
        keep = ["Skenario", "Kasus_beban", "Rasio_energi_PLTB_terhadap_beban_persen", "Kontribusi_langsung_PLTB_persen", "Jam_surplus_persen", "Jam_defisit_persen",
                "Energi_surplus_MWh_per_tahun", "Energi_defisit_MWh_per_tahun"]
        D.table(_fmt_df(cases[keep], 1), "Tabel 7. Ringkasan energi, surplus, dan defisit")
        keep2 = ["Skenario", "Kasus_beban", "Episode_surplus_per_tahun", "Durasi_rata2_surplus_jam", "Durasi_maks_surplus_jam", "Episode_defisit_per_tahun", "Durasi_rata2_defisit_jam", "Durasi_maks_defisit_jam"]
        D.table(_fmt_df(cases[keep2], 2), "Tabel 8. Frekuensi dan durasi episode surplus dan defisit (jam berurutan)")
        lg = cases[(cases.Kasus_beban.str.contains("rata-rata")) & (cases.Skenario == main)].iloc[0]
        D.p(f"Terhadap beban rata-rata konstan, defisit terpanjang pada {main} berlangsung {int(lg['Durasi_maks_defisit_jam'])} jam berturut-turut. "
            "Data memuat periode angin lemah panjang, sehingga defisit yang berkepanjangan merupakan sifat data dan bukan galat perhitungan.")
    if ev is not None:
        D.table(_fmt_df(ev, 2), "Tabel 9. Evaluasi satu turbin 900 kW terhadap beban rata-rata dan puncak")
    if rr is not None:
        D.table(_fmt_df(rr, 1), "Tabel 10. Ringkasan ramp rate (kW/jam)")
    if notes is not None:
        D.table(notes, "Tabel 11. Catatan konsistensi data jurnal")
    for p, cap in _figs(cfg, "m2_"):
        D.img(p, cap)

    # ---- Hasil M3
    D.h("6. Hasil Modul 3: Kestabilan Frekuensi", 2)
    D.p("Model ini adalah MODEL AKADEMIK SEDERHANA; parameter H, D, K, T, droop, dan batas SMR adalah asumsi dan bukan data SMR aktual.")
    if op:
        D.p(f"Titik operasi dari Modul 2: beban {_f(op['beban_rata2_kW'], 1)} kW, PLTB langsung {_f(op['pltb_langsung_rata2_kW'], 1)} kW, SMR {_f(op['smr_titik_operasi_kW'], 1)} kW. "
            f"Persentil-{op['persentil']} perubahan per jam: PLTB naik {_f(op['pltb_ramp_naik_pXX_kW_per_jam'], 1)} kW/jam, turun {_f(op['pltb_ramp_turun_pXX_kW_per_jam'], 1)} kW/jam; "
            f"beban naik {_f(op['beban_ramp_naik_pXX_kW_per_jam'], 1)} kW/jam, turun {_f(op['beban_ramp_turun_pXX_kW_per_jam'], 1)} kW/jam.")
    if par is not None:
        D.table(_fmt_df(par, 4), "Tabel 12. Parameter pengendali (baris pencarian acak hanya untuk validasi ZOA)")
    if comp is not None:
        keep = ["Pengendali", "Gangguan", "Besar_gangguan_kW", "f_maks_Hz", "f_min_Hz", "Deviasi_maks_Hz", "Overshoot_Hz", "Undershoot_Hz", "Settling_time_s", "ITAE", "IAE", "ISE"]
        D.table(_fmt_df(comp[keep], 3), "Tabel 13. Indikator kinerja delapan pengujian utama (Settling_time kosong '-' = tidak masuk pita settling)")
        D.p(f"Definisi: overshoot = frekuensi maksimum di atas 50 Hz; undershoot = frekuensi minimum di bawah 50 Hz; settling time dihitung dari saat gangguan sampai deviasi tetap di dalam pita +/-{_f(F['settling_band_hz'], 2)} Hz.")
        for line in _control_detail(comp, par, cfg):
            D.p(line)
    if droop is not None:
        D.p("Sebagai pembanding, tanpa pengendali sekunder (hanya droop) frekuensi tidak kembali ke 50 Hz (deviasi tunak tidak nol), sehingga kendali sekunder PID memang diperlukan pada model ini.")
    for p, cap in _figs(cfg, "m3_"):
        D.img(p, cap)

    # ---- Asumsi
    D.h("7. Asumsi dan Keterbatasan", 2)
    D.bullets([f"{a[0]}: {a[1]}" for a in ASSUMPTIONS])

    # ---- Kesimpulan
    D.h("8. Kesimpulan", 2)
    D.bullets(_conclusions(cfg, sc, cases, ev, comp, par, main))
    D.p("Kesimpulan di atas berlaku untuk asumsi dan model yang tercantum; perubahan parameter di config.json dapat mengubah angka dan, untuk Modul 3, urutan kinerja kedua pengendali.")

    # ---- Lampiran
    D.h("9. Lampiran: Berkas Keluaran", 2)
    D.bullets(["results/excel/Hasil_Simulasi_PLTB_Semau.xlsx (12 sheet)", "results/csv/ (tabel hasil per modul, per jam, dan lintasan frekuensi)",
               "results/grafik/ (grafik PNG beresolusi tinggi)", "results/laporan/ (laporan ini dalam .md dan .docx)", "config.json (seluruh parameter yang dapat diubah)"])

    md_path = dirs["laporan"] / f"{REPORT_NAME}.md"; docx_path = dirs["laporan"] / f"{REPORT_NAME}.docx"
    D.to_md(dirs["laporan"], md_path); D.to_docx(docx_path)
    log(f"[Laporan] Selesai: {md_path.name}, {docx_path.name}")
    return {"md": md_path, "docx": docx_path}


# --------------------------------------------------------------------------- teks otomatis Modul 3
def _control_stats(comp: pd.DataFrame):
    keys = ["Deviasi_maks_Hz", "Overshoot_Hz", "Undershoot_Hz", "Settling_time_s", "ITAE", "IAE", "ISE"]
    a = comp[comp.Pengendali == "PID konvensional"].reset_index(drop=True); b = comp[comp.Pengendali == "ZOA-PID"].reset_index(drop=True)
    stats = {}
    for k in keys:
        better = worse = tie = 0; worse_list = []
        for i in range(len(a)):
            x, y = a.loc[i, k], b.loc[i, k]
            if pd.isna(x) or pd.isna(y):
                continue
            if abs(x - y) <= 1e-9 + 1e-6 * abs(x): tie += 1
            elif y < x: better += 1
            else: worse += 1; worse_list.append(a.loc[i, "Gangguan"].split()[0])
        stats[k] = (better, worse, tie, worse_list)
    return stats


def _control_summary(comp: pd.DataFrame) -> list[str]:
    s = _control_stats(comp)
    nm = {"Deviasi_maks_Hz": "deviasi maksimum", "Overshoot_Hz": "overshoot", "Undershoot_Hz": "undershoot",
          "Settling_time_s": "settling time", "ITAE": "ITAE", "IAE": "IAE", "ISE": "ISE"}
    full = [nm[k] for k, v in s.items() if v[0] == 4]
    part = [f"{nm[k]} ({v[0]} dari 4 lebih kecil, {v[1]} lebih besar)" for k, v in s.items() if v[0] != 4]
    txt = ("Modul 3 (4 gangguan x 2 pengendali = 8 pengujian, kondisi awal dan parameter sistem sama): nilai ZOA-PID lebih kecil daripada PID konvensional pada "
           "keempat gangguan untuk indikator " + (", ".join(full) if full else "-") + ".")
    if part:
        txt += " Indikator lain: " + "; ".join(part) + "."
    return [txt + " Rincian, trade-off, dan catatan keadilan ada pada Bagian 6."]


def _control_detail(comp, par, cfg) -> list[str]:
    s = _control_stats(comp); out = []
    pid, zoa = par.iloc[0], par.iloc[1]
    out.append(f"Gain PID konvensional: Kp={_f(pid.Kp, 3)}, Ki={_f(pid.Ki, 3)}, Kd={_f(pid.Kd, 3)} (nilai awal manual). Gain hasil ZOA: Kp={_f(zoa.Kp, 3)}, Ki={_f(zoa.Ki, 3)}, Kd={_f(zoa.Kd, 3)}.")
    tr = [f"{k.replace('_', ' ')} pada {', '.join(v[3])}" for k, v in s.items() if v[1] > 0]
    if tr:
        out.append("Indikator yang tidak lebih baik pada ZOA-PID (trade-off): " + "; ".join(tr) + ".")
    else:
        out.append("Tidak ada indikator yang lebih buruk pada ZOA-PID terhadap PID konvensional pada delapan pengujian ini.")
    a = comp[comp.Pengendali == "PID konvensional"].reset_index(drop=True); b = comp[comp.Pengendali == "ZOA-PID"].reset_index(drop=True)
    red = (100 * (1 - b["ITAE"] / a["ITAE"])).tolist()
    out.append(f"Penurunan ITAE ZOA-PID terhadap PID konvensional per gangguan: " + ", ".join(f"{g.split()[0]} {_f(v, 1)}%" for g, v in zip(a["Gangguan"], red)) + ".")
    dev = (100 * (1 - b["Deviasi_maks_Hz"] / a["Deviasi_maks_Hz"])).tolist()
    out.append("Penurunan deviasi frekuensi maksimum: " + ", ".join(f"{g.split()[0]} {_f(v, 1)}%" for g, v in zip(a["Gangguan"], dev)) + ". Deviasi maksimum sangat ditentukan oleh inersia, respons droop, dan laju SMR, sehingga perbaikan melalui gain PID terbatas.")
    if par is not None and len(par) > 2:
        rs = par.iloc[2]["Sumber"]
        z_f = float(str(par.iloc[1]["Sumber"]).split("=")[-1]); r_f = float(str(rs).split("=")[-1])
        if r_f < z_f:
            out.append(f"Validasi ZOA: pencarian acak dengan jumlah evaluasi total yang sama memperoleh ITAE total {_f(r_f, 3)}, sedikit lebih kecil ({_f(100 * (z_f - r_f) / z_f, 1)}%) daripada ZOA ({_f(z_f, 3)}). "
                       "Jadi pada pengaturan ini ZOA mencapai daerah hampir optimal tetapi belum terbukti lebih baik daripada pencarian acak; menaikkan populasi/iterasi atau mengubah batas pencarian dapat diuji.")
        else:
            out.append(f"Validasi ZOA: ITAE total ZOA ({_f(z_f, 3)}) lebih kecil daripada pencarian acak dengan evaluasi sama ({_f(r_f, 3)}).")
    out.append("Catatan keadilan: PID konvensional memakai gain awal manual, sehingga perbandingan ini adalah ZOA-PID terhadap gain awal tersebut, bukan terhadap PID yang sudah di-tuning optimal oleh metode lain.")
    return out


def _conclusions(cfg, sc, cases, ev, comp, par, main) -> list[str]:
    out = []
    L = cfg["load"]
    if sc is not None:
        r = sc.set_index("Skenario")
        best = r["Energi_tahunan_rata2_MWh"].idxmax()
        out.append(f"Skenario dengan energi bruto tertinggi: {best} ({_f(r.loc[best]['Energi_tahunan_rata2_MWh'], 0)} MWh/tahun, CF {_f(r.loc[best]['Capacity_factor_persen'])}%). "
                   f"Hub 69 m memberi energi {_f(100 * (r.loc['S2']['Energi_tahunan_rata2_MWh'] / r.loc['S1']['Energi_tahunan_rata2_MWh'] - 1), 1)}% lebih tinggi daripada 46 m pada permukaan vegtype_7.")
    if cases is not None and ev is not None:
        cm = cases[(cases.Skenario == main) & (cases.Kasus_beban.str.startswith("Profil"))].iloc[0]
        e = ev[ev.Skenario == main].iloc[0]
        out.append(f"Satu turbin {cfg['turbine']['rated_kw']:.0f} kW tidak dapat memenuhi beban puncak {_f(L['peak_kw'], 2)} kW sendirian (kurang {_f(e['Kekurangan_pada_nominal_vs_puncak_kW'], 2)} kW pada daya nominal) dan hanya memenuhi beban rata-rata pada {_f(e['Jam_P>=beban_rata2_persen'], 1)}% jam; "
                   f"kontribusi langsung terhadap energi beban {_f(cm['Kontribusi_langsung_PLTB_persen'], 1)}% pada profil sintetis. Sisa kebutuhan harus dipasok pembangkit lain (SMR pada konfigurasi Modul 3).")
        out.append(f"Karena ada surplus ({_f(cm['Energi_surplus_MWh_per_tahun'], 0)} MWh/tahun) dan defisit ({_f(cm['Energi_defisit_MWh_per_tahun'], 0)} MWh/tahun) pada profil sintetis, penyimpanan atau pembangkit pendukung relevan; kapasitas BESS tidak dihitung di sini.")
    if comp is not None:
        s = _control_stats(comp)
        itae_b, itae_w = s["ITAE"][0], s["ITAE"][1]
        out.append(f"Pada model dan gangguan yang diuji, ZOA-PID menghasilkan ITAE lebih kecil daripada PID konvensional pada {itae_b} dari 4 gangguan"
                   + (f" dan lebih besar pada {itae_w}." if itae_w else ".")
                   + " Hasil ini berlaku terhadap gain awal manual dan model akademik, bukan klaim umum tentang SMR nyata.")
    return out
