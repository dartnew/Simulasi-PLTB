"""Utilitas bersama: konfigurasi, pembacaan & validasi data NASA POWER, penyimpanan hasil.

Prinsip:
  * File sumber (ZIP) dibaca langsung, TIDAK diekstrak dan TIDAK diubah.
  * Timestamp dataset adalah UTC. Seluruh agregasi energi (harian/bulanan/tahunan)
    memakai kalender UTC agar sama dengan berkas ringkasan sumber. Jam-lokal (WITA)
    hanya dipakai untuk membangun profil beban harian.
"""
from __future__ import annotations

import copy
import gzip
import hashlib
import io
import json
import os
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parent.parent
SURFACES = ["vegtype_7", "vegtype_8", "vegtype_11", "airportgrass"]
HEIGHTS = [30, 40, 46, 50, 60, 69, 70]
EXPECTED_ROWS_PER_COMBO = 219_144
MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


# --------------------------------------------------------------------------- konfigurasi
def load_config(path: str | os.PathLike | None = None, overrides: list[str] | None = None) -> dict:
    """Baca config.json lalu terapkan override berbentuk 'a.b.c=nilai' (nilai di-parse sebagai JSON)."""
    cfg_path = Path(path) if path else PROJECT_DIR / "config.json"
    if not cfg_path.is_absolute() and not cfg_path.exists():
        cfg_path = PROJECT_DIR / cfg_path
    with open(cfg_path, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    for item in overrides or []:
        if "=" not in item:
            raise ValueError(f"Override tidak valid (harus kunci=nilai): {item}")
        key, raw = item.split("=", 1)
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            value = raw  # dianggap string biasa
        node = cfg
        parts = key.split(".")
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = value
    cfg["_config_path"] = str(cfg_path)
    return cfg


def resolve(cfg: dict, rel: str) -> Path:
    p = Path(rel)
    return p if p.is_absolute() else PROJECT_DIR / p


def output_dirs(cfg: dict) -> dict[str, Path]:
    base = resolve(cfg, cfg["paths"]["output_dir"])
    dirs = {k: base / k for k in ["csv", "grafik", "cache", "excel", "laporan"]}
    dirs["base"] = base
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    return dirs


def log(msg: str) -> None:
    print(msg, flush=True)


# --------------------------------------------------------------------------- data angin
class WindData:
    """Matriks WSC per jam: shape (n_jam, 28) dengan indeks waktu UTC dan kolom (surface, tinggi)."""

    def __init__(self, index: pd.DatetimeIndex, wsc: np.ndarray, columns: list[tuple[str, int]], checks: list[dict]):
        self.index = index
        self.wsc = wsc
        self.columns = columns
        self.checks = checks
        self._col_pos = {c: i for i, c in enumerate(columns)}

    def series(self, surface: str, height_m: int) -> np.ndarray:
        key = (surface, int(height_m))
        if key not in self._col_pos:
            raise KeyError(f"Kombinasi tidak ada di dataset: {surface}, {height_m} m")
        return self.wsc[:, self._col_pos[key]]


def _zip_signature(zip_path: Path) -> str:
    st = zip_path.stat()
    return hashlib.md5(f"{zip_path.name}-{st.st_size}-{int(st.st_mtime)}".encode()).hexdigest()[:12]


def _find_member(zf: zipfile.ZipFile, suffix: str) -> str:
    names = [n for n in zf.namelist() if n.endswith(suffix)]
    if not names:
        raise FileNotFoundError(f"Berkas berakhiran '{suffix}' tidak ada di dalam ZIP.")
    return names[0]


def read_csv_from_zip(zip_path: Path, suffix: str, **kw) -> pd.DataFrame:
    with zipfile.ZipFile(zip_path) as zf:
        member = _find_member(zf, suffix)
        with zf.open(member) as fh:
            raw = fh.read()
    return pd.read_csv(io.BytesIO(raw), encoding="utf-8-sig", **kw)


def load_wind_data(cfg: dict, use_cache: bool = True) -> WindData:
    """Baca CSV.GZ mentah dari ZIP, validasi, susun menjadi matriks (jam x 28 kombinasi)."""
    zip_path = resolve(cfg, cfg["paths"]["zip_path"])
    if not zip_path.exists():
        raise FileNotFoundError(f"ZIP data tidak ditemukan: {zip_path}\nPeriksa 'paths.zip_path' di config.json.")
    if not zipfile.is_zipfile(zip_path):
        raise ValueError(f"Berkas bukan ZIP yang valid: {zip_path}")

    dirs = output_dirs(cfg)
    cache = dirs["cache"] / f"wind_{_zip_signature(zip_path)}.npz"
    if use_cache and cache.exists():
        z = np.load(cache, allow_pickle=True)
        idx = pd.DatetimeIndex(pd.to_datetime(z["timestamps"]))
        cols = [(str(s), int(h)) for s, h in z["columns"]]
        checks = json.loads(str(z["checks"]))
        log(f"[Data] Memakai cache data angin: {cache.name}")
        return WindData(idx, z["wsc"], cols, checks)

    log("[Data] Membaca CSV.GZ mentah dari ZIP (sekitar 6,1 juta baris)...")
    with zipfile.ZipFile(zip_path) as zf:
        member = _find_member(zf, "Hourly_WSC_Raw_2001_2025.csv.gz")
        with zf.open(member) as fh, gzip.open(fh) as gz:
            try:
                df = pd.read_csv(gz, usecols=["Timestamp_UTC", "Ketinggian_m", "Surface_alias", "WSC_m_s"],
                                 dtype={"Surface_alias": "category"})
            except Exception as exc:  # pembacaan rusak
                raise ValueError(f"Gagal membaca CSV mentah di dalam ZIP: {exc}") from exc
    if df.empty:
        raise ValueError("CSV mentah kosong.")

    checks: list[dict] = []

    def add(name, ok, detail):
        checks.append({"Pemeriksaan": name, "Status": "OK" if ok else "GAGAL", "Rincian": detail})

    n_nan = int(df["WSC_m_s"].isna().sum())
    add("Nilai WSC kosong", n_nan == 0, f"{n_nan} baris kosong")
    if n_nan:
        raise ValueError(f"Ditemukan {n_nan} nilai WSC kosong; hentikan agar tidak ada hasil keliru.")

    n_dup = int(df.duplicated(["Timestamp_UTC", "Ketinggian_m", "Surface_alias"]).sum())
    add("Duplikasi (timestamp, tinggi, permukaan)", n_dup == 0, f"{n_dup} duplikat")

    counts = df.groupby(["Surface_alias", "Ketinggian_m"], observed=True).size()
    combos_ok = len(counts) == 28 and bool((counts == EXPECTED_ROWS_PER_COMBO).all())
    add("Jumlah kombinasi & baris", combos_ok,
        f"{len(counts)} kombinasi; baris per kombinasi min={counts.min()} maks={counts.max()} (ekspektasi {EXPECTED_ROWS_PER_COMBO})")
    if not combos_ok:
        raise ValueError("Jumlah kombinasi/baris tidak sesuai ekspektasi (28 x 219.144).")

    neg = int((df["WSC_m_s"] < 0).sum())
    add("Kecepatan angin negatif", neg == 0, f"{neg} nilai negatif")

    cols = [(s, h) for s in SURFACES for h in HEIGHTS]
    ts_ref = None
    mats = []
    for s, h in cols:
        sub = df[(df["Surface_alias"] == s) & (df["Ketinggian_m"] == h)]
        ts = pd.to_datetime(sub["Timestamp_UTC"].values)
        if ts_ref is None:
            ts_ref = ts
        elif not np.array_equal(ts.values, ts_ref.values):
            sub = sub.assign(_t=ts).sort_values("_t")
            if not np.array_equal(sub["_t"].values, ts_ref.values):
                raise ValueError(f"Timestamp {s}/{h} m tidak sama dengan kombinasi acuan.")
        mats.append(sub["WSC_m_s"].to_numpy(dtype=np.float64))
    wsc = np.column_stack(mats)
    idx = pd.DatetimeIndex(ts_ref)
    step_ok = bool((np.diff(idx.values).astype("timedelta64[h]").astype(int) == 1).all())
    add("Interval waktu seragam 1 jam", step_ok, f"{idx[0]} s.d. {idx[-1]} (UTC), {len(idx)} jam")
    add("Rentang periode", str(idx[0].date()) == "2001-01-01" and str(idx[-1].date()) == "2025-12-31",
        f"{idx[0]} s.d. {idx[-1]}")

    # validasi silang terhadap berkas ringkasan 28 kombinasi di dalam ZIP
    try:
        summ = read_csv_from_zip(zip_path, "Ringkasan_28_Kombinasi_WSC.csv")
        maxdiff = 0.0
        for _, r in summ.iterrows():
            key = (r["Surface_alias"], int(r["Ketinggian_m"]))
            if key in cols:
                maxdiff = max(maxdiff, abs(wsc[:, cols.index(key)].mean() - float(r["Rata_rata_WSC_m_s"])))
        add("Validasi rata-rata vs Ringkasan_28_Kombinasi", maxdiff < 5e-4,
            f"selisih maksimum rata-rata = {maxdiff:.6f} m/s")
    except Exception as exc:
        add("Validasi rata-rata vs Ringkasan_28_Kombinasi", False, f"tidak dapat dibaca: {exc}")

    for c in checks:
        log(f"   [{c['Status']}] {c['Pemeriksaan']}: {c['Rincian']}")
    if any(c["Status"] == "GAGAL" for c in checks if "Duplikasi" in c["Pemeriksaan"] or "Interval" in c["Pemeriksaan"]):
        raise ValueError("Pemeriksaan data gagal (duplikasi atau interval waktu).")

    np.savez_compressed(cache, timestamps=idx.values.astype("datetime64[ns]"), wsc=wsc,
                        columns=np.array(cols, dtype=object), checks=json.dumps(checks))
    return WindData(idx, wsc, cols, checks)


# --------------------------------------------------------------------------- simpan hasil
def save_state(cfg: dict, name: str, **arrays) -> Path:
    path = output_dirs(cfg)["cache"] / f"{name}.npz"
    np.savez_compressed(path, **arrays)
    return path


def load_state(cfg: dict, name: str) -> dict | None:
    path = output_dirs(cfg)["cache"] / f"{name}.npz"
    if not path.exists():
        return None
    z = np.load(path, allow_pickle=True)
    return {k: z[k] for k in z.files}


def save_json(cfg: dict, name: str, obj: dict) -> Path:
    path = output_dirs(cfg)["cache"] / f"{name}.json"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2, ensure_ascii=False, default=float)
    return path


def load_json(cfg: dict, name: str) -> dict | None:
    path = output_dirs(cfg)["cache"] / f"{name}.json"
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def save_table(cfg: dict, df: pd.DataFrame, name: str) -> Path:
    """Simpan tabel hasil ke results/csv (UTF-8 dengan BOM agar terbuka rapi di Excel)."""
    path = output_dirs(cfg)["csv"] / f"{name}.csv"
    df.to_csv(path, index=False, encoding="utf-8-sig", float_format="%.10g")
    return path


def deep_copy_cfg(cfg: dict) -> dict:
    return copy.deepcopy(cfg)


def input_signature(cfg: dict, part: str) -> str:
    """Tanda tangan parameter yang memengaruhi hasil modul; dipakai untuk mendeteksi hasil modul sebelumnya yang usang."""
    keys = {"m1": ["scenarios", "turbine", "paths"], "m2": ["scenarios", "turbine", "paths", "load", "data", "operation", "main_scenario"]}[part]
    blob = json.dumps({k: cfg.get(k) for k in keys}, sort_keys=True, default=str)
    return hashlib.md5(blob.encode()).hexdigest()
