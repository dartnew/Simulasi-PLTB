"""Utilitas umum: pembacaan konfigurasi, pemuatan data angin, cache, dan ekspor CSV."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
CSV_DIR = RESULTS / "csv"
GRAFIK_DIR = RESULTS / "grafik"
CACHE_DIR = RESULTS / "cache"
LAPORAN_DIR = RESULTS / "laporan"
CONFIG_PATH = ROOT / "config.json"

SURFACES = ["vegtype_7", "vegtype_8", "vegtype_11", "airportgrass"]
HEIGHTS = [30, 40, 46, 50, 60, 69, 70]
MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def ensure_dirs() -> None:
    for d in (RESULTS, CSV_DIR, GRAFIK_DIR, CACHE_DIR, LAPORAN_DIR):
        d.mkdir(parents=True, exist_ok=True)


def load_config(path: Path | str | None = None) -> dict[str, Any]:
    p = Path(path) if path is not None else CONFIG_PATH
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_config(cfg: dict[str, Any], path: Path | str | None = None) -> None:
    p = Path(path) if path is not None else CONFIG_PATH
    with p.open("w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def save_csv(df: pd.DataFrame, path: Path | str) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(p, index=False)
    return p


def fmt_id(x: float | int | None, nd: int = 1) -> str:
    if x is None:
        return "-"
    try:
        v = float(x)
    except (TypeError, ValueError):
        return str(x)
    if not np.isfinite(v):
        return "-"
    s = f"{v:,.{nd}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def _resolve_wind_file(cfg: dict[str, Any]) -> Path:
    fname = cfg.get("data", {}).get("wind_file", "Wind_Semau_2001_2025_28kombinasi.csv")
    candidates = [
        ROOT / fname,
        ROOT / "data" / fname,
        ROOT / "public" / "data" / fname,
    ]
    for c in candidates:
        if c.exists():
            return c
    raise FileNotFoundError(
        f"File data angin '{fname}' tidak ditemukan di {ROOT} atau folder data/."
    )


def load_wind_dataset(
    cfg: dict[str, Any],
    on_log: Any = None,
) -> tuple[pd.DataFrame, dict[tuple[str, int], np.ndarray], list[dict[str, str]]]:
    """Muat dataset angin 28 kombinasi (format long CSV atau fallback zbin/cache)."""
    ensure_dirs()
    gz_bin = ROOT / "public" / "data" / "wind_28_u16.zbin"
    csv_path: Path | None = None
    try:
        csv_path = _resolve_wind_file(cfg)
    except FileNotFoundError:
        if not gz_bin.exists():
            raise

    if csv_path is not None:
        h = hashlib.md5(str(csv_path.resolve()).encode("utf-8")).hexdigest()[:12]
        cache_npz = CACHE_DIR / f"wind_{h}.npz"
        if cache_npz.exists():
            if on_log:
                on_log(f"   Memuat cache data angin: {cache_npz.name}")
            z = np.load(cache_npz, allow_pickle=False)
            ts = pd.to_datetime(z["timestamps"], utc=True)
            mat = z["wsc"]
            series_map: dict[tuple[str, int], np.ndarray] = {}
            for s_idx, surf in enumerate(SURFACES):
                for h_idx, hm in enumerate(HEIGHTS):
                    series_map[(surf, hm)] = mat[:, s_idx * len(HEIGHTS) + h_idx].astype(np.float32)
            checks = json.loads(str(z["checks_json"])) if "checks_json" in z else []
            df_idx = pd.DataFrame({"timestamp_utc": ts})
            return df_idx, series_map, checks

        if on_log:
            on_log(f"   Membaca CSV angin: {csv_path.name} ...")
        df = pd.read_csv(csv_path)
        cols_lower = {c.lower(): c for c in df.columns}
        ts_col = cols_lower.get("timestamp") or cols_lower.get("time") or cols_lower.get("datetime") or df.columns[0]
        h_col = cols_lower.get("height") or cols_lower.get("tinggi") or cols_lower.get("height_m")
        s_col = cols_lower.get("surface") or cols_lower.get("permukaan")
        v_col = cols_lower.get("wsc") or cols_lower.get("wind_speed") or cols_lower.get("ws")

        series_map = {}
        if h_col and s_col and v_col:
            df[ts_col] = pd.to_datetime(df[ts_col], utc=True)
            ts_unique = np.sort(df[ts_col].unique())
            mat = np.zeros((len(ts_unique), len(SURFACES) * len(HEIGHTS)), dtype=np.float32)
            for s_idx, surf in enumerate(SURFACES):
                for h_idx, hm in enumerate(HEIGHTS):
                    sub = df[(df[s_col] == surf) & (df[h_col] == hm)].sort_values(ts_col)
                    arr = sub[v_col].to_numpy(dtype=np.float32)
                    series_map[(surf, hm)] = arr
                    if len(arr) == len(ts_unique):
                        mat[:, s_idx * len(HEIGHTS) + h_idx] = arr
            ts_pd = pd.to_datetime(ts_unique, utc=True)
        else:
            raise ValueError("Format kolom CSV angin tidak dikenali (butuh timestamp, surface, height, wsc).")

        checks = [
            {"Pemeriksaan": "Sumber data angin", "Status": "OK", "Rincian": csv_path.name},
            {"Pemeriksaan": "Jumlah jam per kombinasi", "Status": "OK", "Rincian": f"{len(ts_pd)} jam"},
        ]
        np.savez_compressed(
            cache_npz,
            timestamps=ts_pd.astype("datetime64[s]").astype(np.int64),
            wsc=mat,
            checks_json=json.dumps(checks),
        )
        return pd.DataFrame({"timestamp_utc": ts_pd}), series_map, checks

    # Fallback: muat dari public/data/wind_28_u16.zbin (kompresi gzip)
    import gzip

    if on_log:
        on_log("   Memuat data angin terkompresi: public/data/wind_28_u16.zbin")
    with gzip.open(gz_bin, "rb") as f:
        raw = f.read()
    arr = np.frombuffer(raw, dtype="<u2").reshape((-1, 28)).astype(np.float32) * 0.01
    n_hours = arr.shape[0]
    ts_pd = pd.date_range("2001-01-01 00:00:00", periods=n_hours, freq="h", tz="UTC")
    series_map = {}
    for s_idx, surf in enumerate(SURFACES):
        for h_idx, hm in enumerate(HEIGHTS):
            series_map[(surf, hm)] = arr[:, s_idx * len(HEIGHTS) + h_idx]
    checks_path = ROOT / "public" / "data" / "wind_checks.json"
    checks = json.loads(checks_path.read_text(encoding="utf-8")) if checks_path.exists() else []
    return pd.DataFrame({"timestamp_utc": ts_pd}), series_map, checks
