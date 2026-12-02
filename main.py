"""Entry point CLI & peluncur GUI Simulasi PLTB Semau (dengan FOPID dan Ekspor Laporan)."""

from __future__ import annotations

import argparse
from modules import common as C
from modules import m1_wind_energy as M1
from modules import m2_load_operation as M2
from modules import m3_frequency as M3
from modules import report_exporter as RE


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulasi Hibrida PLTB Semau + SMR (PID, FOPID, ZOA-PID)")
    parser.add_argument(
        "--modul",
        choices=["all", "m1", "m2", "m3", "report"],
        default="all",
        help="Pilih modul simulasi yang dijalankan (default: all).",
    )
    parser.add_argument("--quick", action="store_true", help="Gunakan quick_eval pada Modul 3 tanpa optimasi penuh ZOA.")
    parser.add_argument("--export-pdf", action="store_true", help="Ekspor laporan otomatis format PDF.")
    parser.add_argument("--export-docx", action="store_true", help="Ekspor laporan otomatis format DOCX.")
    parser.add_argument("--gui", action="store_true", help="Buka antarmuka GUI Tkinter.")
    args = parser.parse_args()

    if args.gui:
        from PLTB_Semau_GUI import launch_gui
        launch_gui()
        return

    cfg = C.load_config()
    m1_res = M1.run(cfg, on_log=print)
    if args.modul == "m1":
        return

    m2_res = M2.run(cfg, m1_res, on_log=print)
    if args.modul == "m2":
        return

    if args.quick or args.modul == "report":
        m3_res = M3.quick_eval(cfg, m2_res["op"])
    else:
        m3_res = M3.run(cfg, m2_res["op"], on_log=print)

    formats: list[str] = []
    if args.export_pdf:
        formats.append("pdf")
    if args.export_docx:
        formats.append("docx")
    if args.modul in ("all", "report") and not formats:
        formats = ["pdf", "docx"]

    if formats:
        RE.export_reports(cfg, m1_res, m2_res, m3_res, formats=formats, on_log=print)


if __name__ == "__main__":
    main()
