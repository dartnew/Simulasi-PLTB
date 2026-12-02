"""Neraca daya per jam sistem hibrida: PLTB + SMR terhadap beban (tanpa BESS).

SMR dimodelkan mengikuti kebutuhan di dalam rentang [smr_min, smr_max] (ASUMSI model akademik, bukan karakteristik SMR nyata):
    kebutuhan_SMR = beban - P_PLTB
    P_SMR = clip(kebutuhan_SMR, smr_min, smr_max)
    pasokan = P_PLTB + P_SMR
    dP = pasokan - beban
    surplus = max(dP, 0)  (SMR di batas bawah dan angin cukup banyak, atau PLTB sendiri melebihi beban)
    defisit = max(-dP, 0) (SMR di batas atas dan masih kurang)
Pada modul ini energi PLTB adalah energi bruto dan BESS tidak dihitung.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def balance(p_pltb: np.ndarray, load: np.ndarray, smr_min: float, smr_max: float) -> dict:
    p = np.asarray(p_pltb, float)
    L = np.asarray(load, float)
    need = L - p
    smr = np.clip(need, smr_min, smr_max)
    supply = p + smr
    dP = supply - L
    return {"smr": smr, "supply": supply, "dP": dP, "surplus": np.clip(dP, 0, None), "deficit": np.clip(-dP, 0, None),
            "pltb_direct": np.minimum(p, L)}


def summary(p_pltb: np.ndarray, load: np.ndarray, smr_min: float, smr_max: float, index: pd.DatetimeIndex | None = None) -> dict:
    b = balance(p_pltb, load, smr_min, smr_max)
    n = len(load)
    yrs = (n / 8766.0)
    e_load = float(np.sum(load))
    out = {
        "jam_total": n,
        "jam_terlayani_penuh_persen": 100.0 * float(np.mean(b["deficit"] <= 1e-9)),
        "jam_defisit_persen": 100.0 * float(np.mean(b["deficit"] > 1e-9)),
        "jam_surplus_persen": 100.0 * float(np.mean(b["surplus"] > 1e-9)),
        "energi_beban_MWh_per_tahun": e_load / 1e3 / yrs,
        "energi_PLTB_MWh_per_tahun": float(np.sum(p_pltb)) / 1e3 / yrs,
        "energi_SMR_MWh_per_tahun": float(np.sum(b["smr"])) / 1e3 / yrs,
        "energi_defisit_MWh_per_tahun": float(np.sum(b["deficit"])) / 1e3 / yrs,
        "energi_surplus_MWh_per_tahun": float(np.sum(b["surplus"])) / 1e3 / yrs,
        "beban_terlayani_persen": 100.0 * (1.0 - float(np.sum(b["deficit"])) / e_load),
        "smr_di_batas_bawah_persen": 100.0 * float(np.mean(np.isclose(b["smr"], smr_min))),
        "smr_di_batas_atas_persen": 100.0 * float(np.mean(np.isclose(b["smr"], smr_max))),
        "defisit_maks_kW": float(b["deficit"].max()),
        "surplus_maks_kW": float(b["surplus"].max()),
    }
    # beban terlayani pada jam-jam beban puncak harian (persentil-95 beban)
    thr = np.percentile(load, 95)
    hi = load >= thr
    out["jam_beban_tinggi_terlayani_persen"] = 100.0 * float(np.mean(b["deficit"][hi] <= 1e-9))
    return out


def hourly_frame(index: pd.DatetimeIndex, p_pltb: np.ndarray, load: np.ndarray, smr_min: float, smr_max: float) -> pd.DataFrame:
    b = balance(p_pltb, load, smr_min, smr_max)
    return pd.DataFrame({"Timestamp_UTC": index, "P_PLTB_kW": p_pltb, "Beban_sintetis_kW": load, "P_SMR_kW": b["smr"],
                         "Pasokan_total_kW": b["supply"], "Delta_P_kW": b["dP"], "Surplus_kW": b["surplus"], "Defisit_kW": b["deficit"]})
