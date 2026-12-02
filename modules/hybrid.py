"""Fungsi operasi hibrida PLTB + SMR dan neraca daya."""

from __future__ import annotations

from typing import Any
import numpy as np


def hybrid_dispatch(
    p_pltb: np.ndarray,
    load: np.ndarray,
    smr_min: float,
    smr_max: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Hitung daya SMR, surplus, dan defisit per jam."""
    need = load - p_pltb
    smr = np.clip(need, smr_min, smr_max)
    net = p_pltb + smr - load
    surplus = np.maximum(net, 0.0)
    defisit = np.maximum(-net, 0.0)
    return smr, surplus, defisit


def hybrid_summary(
    p_pltb: np.ndarray,
    load: np.ndarray,
    smr_min: float,
    smr_max: float,
) -> dict[str, Any]:
    """Ringkasan performa operasi hibrida PLTB + SMR selama seluruh periode."""
    n = int(len(load))
    yrs = n / 8766.0
    smr, surplus, defisit = hybrid_dispatch(p_pltb, load, smr_min, smr_max)

    e_load = float(np.sum(load))
    e_pltb = float(np.sum(p_pltb))
    e_smr = float(np.sum(smr))
    e_sur = float(np.sum(surplus))
    e_def = float(np.sum(defisit))

    thr_p95 = float(np.percentile(load, 95))
    hi_mask = load >= thr_p95
    hi_full = float(np.mean(defisit[hi_mask] <= 1e-6) * 100.0) if np.any(hi_mask) else 100.0

    return {
        "jam_total": n,
        "jam_terlayani_penuh_persen": float(np.mean(defisit <= 1e-6) * 100.0),
        "jam_defisit_persen": float(np.mean(defisit > 1e-6) * 100.0),
        "jam_surplus_persen": float(np.mean(surplus > 1e-6) * 100.0),
        "energi_beban_MWh_per_tahun": e_load / 1000.0 / yrs,
        "energi_PLTB_MWh_per_tahun": e_pltb / 1000.0 / yrs,
        "energi_SMR_MWh_per_tahun": e_smr / 1000.0 / yrs,
        "energi_defisit_MWh_per_tahun": e_def / 1000.0 / yrs,
        "energi_surplus_MWh_per_tahun": e_sur / 1000.0 / yrs,
        "beban_terlayani_persen": 100.0 * (1.0 - e_def / max(e_load, 1e-9)),
        "smr_di_batas_bawah_persen": float(np.mean(np.abs(smr - smr_min) < 1e-4) * 100.0),
        "smr_di_batas_atas_persen": float(np.mean(np.abs(smr - smr_max) < 1e-4) * 100.0),
        "defisit_maks_kW": float(np.max(defisit)),
        "surplus_maks_kW": float(np.max(surplus)),
        "jam_beban_tinggi_terlayani_persen": hi_full,
    }
