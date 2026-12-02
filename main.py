#!/usr/bin/env python3
"""Program utama simulasi terintegrasi PLTB Pulau Semau.

Contoh:
  python main.py --modul all                     # jalankan Modul 1 -> 2 -> 3 + Excel + laporan
  python main.py --modul 1                       # hanya Modul 1
  python main.py --modul 2                       # hanya Modul 2 (memakai hasil Modul 1 yang tersimpan)
  python main.py --modul 3                       # hanya Modul 3 (memakai hasil Modul 2 yang tersimpan)
  python main.py --modul all --hub-height 46 --surface vegtype_11 --rated-kw 900
  python main.py --modul all --set frequency.H_s=6 --set zoa.iterations=100
  python main.py --check                         # hanya periksa data masukan
  python main.py                                 # menu interaktif

Parameter utama ada di config.json; --set kunci.bertingkat=nilai menimpa nilai config tanpa mengubah berkas.
"""
from __future__ import annotations

import argparse
import sys
import time
import traceback

from modules import common as C
from modules import m1_wind_energy as M1
from modules import m2_load_operation as M2
from modules import m3_frequency as M3
from modules import reporting as R
from modules.common import log


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Simulasi terintegrasi PLTB Pulau Semau (3 modul)", formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--modul", choices=["1", "2", "3", "all", "report"], help="modul yang dijalankan ('report' = hanya Excel + laporan dari hasil tersimpan)")
    ap.add_argument("--config", default=None, help="path config.json (default: config.json di folder program)")
    ap.add_argument("--set", action="append", default=[], metavar="KUNCI=NILAI", help="timpa parameter config, mis. turbine.rated_kw=900")
    ap.add_argument("--hub-height", type=int, help="ganti tinggi hub skenario utama (m), mis. 46 atau 69")
    ap.add_argument("--surface", choices=C.SURFACES, help="ganti jenis permukaan skenario utama")
    ap.add_argument("--rated-kw", type=float, help="ganti daya nominal turbin (kW)")
    ap.add_argument("--zip", help="path ZIP data NASA POWER")
    ap.add_argument("--out", help="folder hasil")
    ap.add_argument("--no-excel", action="store_true", help="lewati pembuatan Excel")
    ap.add_argument("--no-report", action="store_true", help="lewati pembuatan laporan")
    ap.add_argument("--no-cache", action="store_true", help="baca ulang CSV mentah (abaikan cache)")
    ap.add_argument("--check", action="store_true", help="hanya periksa data masukan lalu keluar")
    return ap.parse_args(argv)


def build_cfg(args):
    cfg = C.load_config(args.config, args.set)
    if args.hub_height or args.surface:
        main = cfg["main_scenario"]
        if args.hub_height:
            cfg["scenarios"][main]["hub_height_m"] = args.hub_height
        if args.surface:
            cfg["scenarios"][main]["surface"] = args.surface
        log(f"[Config] Skenario utama {main} diubah: {cfg['scenarios'][main]}")
    if args.rated_kw:
        cfg["turbine"]["rated_kw"] = args.rated_kw
    if args.zip:
        cfg["paths"]["zip_path"] = args.zip
    if args.out:
        cfg["paths"]["output_dir"] = args.out
    for n, sc in cfg["scenarios"].items():
        if sc["hub_height_m"] not in C.HEIGHTS or sc["surface"] not in C.SURFACES:
            raise ValueError(f"Skenario {n} tidak valid: tinggi harus salah satu {C.HEIGHTS}, permukaan salah satu {C.SURFACES}.")
    if cfg["main_scenario"] not in cfg["scenarios"]:
        raise ValueError("main_scenario harus salah satu kunci di 'scenarios'.")
    return cfg


def run_modules(cfg, which: str, use_cache=True, excel=True, report=True):
    t0 = time.time()
    wind = None
    if which in ("1", "all"):
        wind = C.load_wind_data(cfg, use_cache=use_cache)
        M1.run(cfg, wind)
    if which in ("2", "all"):
        meta = C.load_json(cfg, "m1_meta")
        if C.load_state(cfg, "m1_state") is None or not meta or meta.get("signature") != C.input_signature(cfg, "m1"):
            log("[Info] Hasil Modul 1 belum ada atau usang (parameter berubah); menjalankan Modul 1 terlebih dulu.")
            M1.run(cfg, C.load_wind_data(cfg, use_cache=use_cache))
        M2.run(cfg)
    if which in ("3", "all"):
        op_ = C.load_json(cfg, "m2_operating_point")
        if op_ is None or op_.get("signature") != C.input_signature(cfg, "m2"):
            log("[Info] Hasil Modul 2 belum ada atau usang; menjalankan Modul 2 (dan Modul 1 bila perlu) terlebih dulu.")
            meta = C.load_json(cfg, "m1_meta")
            if C.load_state(cfg, "m1_state") is None or not meta or meta.get("signature") != C.input_signature(cfg, "m1"):
                M1.run(cfg, C.load_wind_data(cfg, use_cache=use_cache))
            M2.run(cfg)
        M3.run(cfg)
    if which in ("all", "report"):
        if excel:
            R.build_excel(cfg)
        if report:
            R.build_report(cfg)
    log(f"\nSelesai dalam {time.time() - t0:.1f} detik. Hasil ada di: {C.output_dirs(cfg)['base']}")


def interactive(cfg, args):
    menu = """
=== SIMULASI PLTB PULAU SEMAU ===
 1) Modul 1 - Produksi daya dan energi
 2) Modul 2 - Operasi PLTB terhadap beban
 3) Modul 3 - Kestabilan frekuensi (PID vs ZOA-PID)
 4) Jalankan semua modul berurutan + Excel + laporan
 5) Buat ulang Excel dan laporan dari hasil tersimpan
 6) Periksa data masukan saja
 0) Keluar
Pilih: """
    while True:
        ch = input(menu).strip()
        if ch == "0":
            return
        try:
            if ch in ("1", "2", "3"):
                run_modules(cfg, ch, excel=False, report=False)
            elif ch == "4":
                run_modules(cfg, "all")
            elif ch == "5":
                run_modules(cfg, "report")
            elif ch == "6":
                C.load_wind_data(cfg, use_cache=False)
            else:
                print("Pilihan tidak dikenal.")
        except Exception as exc:
            print(f"[GALAT] {exc}")


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        cfg = build_cfg(args)
        if args.check:
            C.load_wind_data(cfg, use_cache=False)
            log("Pemeriksaan data selesai.")
            return 0
        if not args.modul:
            if sys.stdin.isatty():
                interactive(cfg, args)
                return 0
            log("Tidak ada --modul; menjalankan semua modul.")
            args.modul = "all"
        run_modules(cfg, args.modul, use_cache=not args.no_cache, excel=not args.no_excel, report=not args.no_report)
        return 0
    except (FileNotFoundError, ValueError, KeyError) as exc:
        print(f"\n[GALAT] {exc}", file=sys.stderr)
        return 2
    except Exception:
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
