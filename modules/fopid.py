"""Kontroler Fractional-Order PID (PI^lambda D^mu / FOPID) waktu diskrit.

Menyediakan dua metode aproksimasi numerik yang stabil untuk simulasi iteratif maupun real-time:
1. Grunwald-Letnikov (GL) diskrit dengan filter derivatif dan anti-windup kondisional.
2. Oustaloup Recursive Filter (kaskade biquad/orde-1 Tustin) dengan dukungan SciPy/NumPy.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
import numpy as np

try:
    from scipy import signal as _scipy_signal
except ImportError:
    _scipy_signal = None


@dataclass
class FOPIDParams:
    Kp: float = 8.5
    Ki: float = 0.45
    Kd: float = 4.6
    lam: float = 0.99
    mu: float = 0.97
    method: Literal["grunwald_letnikov", "oustaloup"] = "grunwald_letnikov"
    gl_memory: int = 2401
    oustaloup_order: int = 5
    w_low: float = 0.001
    w_high: float = 100.0
    u_min: float = -0.5
    u_max: float = 0.5
    tau_d: float = 0.5
    dt: float = 0.05


def gl_weights(alpha: float, length: int) -> np.ndarray:
    """Hitung koefisien rekursif Grunwald-Letnikov w_k^(alpha)."""
    m = max(1, int(length))
    w = np.empty(m, dtype=np.float64)
    w[0] = 1.0
    for k in range(1, m):
        w[k] = w[k - 1] * (1.0 - (alpha + 1.0) / k)
    return w


def oustaloup_zp_sections(
    gamma: float,
    order: int = 5,
    w_low: float = 0.001,
    w_high: float = 100.0,
) -> tuple[float, np.ndarray, np.ndarray]:
    """Bangun pasangan zero-pole kontinu Oustaloup untuk s^gamma, |gamma| < 1."""
    n = max(1, int(order))
    count = 2 * n + 1
    w_b = float(w_low)
    w_h = float(w_high)
    k_idx = np.arange(-n, n + 1, dtype=np.float64)
    w_z = w_b * (w_h / w_b) ** ((k_idx + n + 0.5 * (1.0 - gamma)) / count)
    w_p = w_b * (w_h / w_b) ** ((k_idx + n + 0.5 * (1.0 + gamma)) / count)
    gain = w_h ** gamma
    return float(gain), w_z, w_p


class _TustinCascade:
    """Filter IIR orde-1 kaskade hasil diskretisasi Tustin dari zero-pole kontinu (s + wz)/(s + wp)."""

    def __init__(self, gain: float, w_z: np.ndarray, w_p: np.ndarray, dt: float) -> None:
        self.gain = float(gain)
        self.dt = float(dt)
        self.use_scipy = _scipy_signal is not None
        if self.use_scipy:
            z_c = -np.asarray(w_z, dtype=np.float64)
            p_c = -np.asarray(w_p, dtype=np.float64)
            # Gunakan bentuk SOS lewat bilinear per bagian agar stabil secara numerik
            self.b0: list[float] = []
            self.b1: list[float] = []
            self.a1: list[float] = []
            c = 2.0 / self.dt
            overall = self.gain
            for wz_i, wp_i in zip(w_z, w_p):
                b, a, _ = _scipy_signal.bilinear([1.0, float(wz_i)], [1.0, float(wp_i)], fs=1.0 / self.dt) if False else (None, None, None)
                # Rumus eksak Tustin untuk (s + wz)/(s + wp):
                den = c + wp_i
                b0 = (c + wz_i) / den
                b1 = (-c + wz_i) / den
                a1 = (-c + wp_i) / den
                self.b0.append(float(b0))
                self.b1.append(float(b1))
                self.a1.append(float(a1))
            self.gain = overall
        else:
            c = 2.0 / self.dt
            self.b0 = []
            self.b1 = []
            self.a1 = []
            for wz_i, wp_i in zip(w_z, w_p):
                den = c + wp_i
                self.b0.append(float((c + wz_i) / den))
                self.b1.append(float((-c + wz_i) / den))
                self.a1.append(float((-c + wp_i) / den))
        self.n_sec = len(self.b0)
        self.x_prev = np.zeros(self.n_sec, dtype=np.float64)
        self.y_prev = np.zeros(self.n_sec, dtype=np.float64)

    def reset(self) -> None:
        self.x_prev.fill(0.0)
        self.y_prev.fill(0.0)

    def step(self, x: float) -> float:
        val = float(x) * self.gain
        for i in range(self.n_sec):
            y = self.b0[i] * val + self.b1[i] * self.x_prev[i] - self.a1[i] * self.y_prev[i]
            self.x_prev[i] = val
            self.y_prev[i] = y
            val = y
        return val


class FOPIDController:
    """Kontroler PI^lambda D^mu waktu diskrit (kompatibel batch & step-by-step real-time)."""

    def __init__(self, params: FOPIDParams) -> None:
        if not (0.0 < params.lam < 2.0):
            raise ValueError(f"Orde integral lambda harus berada pada (0, 2), diterima {params.lam}.")
        if not (0.0 < params.mu < 2.0):
            raise ValueError(f"Orde derivatif mu harus berada pada (0, 2), diterima {params.mu}.")
        self.p = params
        self.dt = float(params.dt)
        self.alpha_f = self.dt / (float(params.tau_d) + self.dt)

        self.ef = 0.0
        self.last_u_pid = 0.0

        # Komponen GL
        self.mem_i = max(64, int(params.gl_memory))
        self.mem_d = min(250, self.mem_i)
        self.w_i = gl_weights(-float(params.lam), self.mem_i)
        self.w_d = gl_weights(float(params.mu), self.mem_d)
        self.scale_i = self.dt ** float(params.lam)
        self.scale_d = self.dt ** (-float(params.mu))
        self.e_hist: list[float] = []
        self.ef_hist: list[float] = []

        # Komponen Oustaloup:
        # s^(-lam) = (1/s) * s^(1 - lam) agar integral memiliki gain DC tak terhingga (galat tunak nol)
        self.int_state = 0.0
        self.frac_int_filter: _TustinCascade | None = None
        self.frac_diff_filter: _TustinCascade | None = None
        self.diff_extra = 0.0
        self.prev_df_in = 0.0

        if params.method == "oustaloup":
            gamma_i = 1.0 - float(params.lam)
            if abs(gamma_i) > 1e-6:
                g_i, wz_i, wp_i = oustaloup_zp_sections(gamma_i, params.oustaloup_order, params.w_low, params.w_high)
                self.frac_int_filter = _TustinCascade(g_i, wz_i, wp_i, self.dt)

            if float(params.mu) <= 1.0:
                gamma_d = float(params.mu)
                self._diff_extra_order = False
            else:
                gamma_d = float(params.mu) - 1.0
                self._diff_extra_order = True
            if abs(gamma_d) > 1e-6:
                g_d, wz_d, wp_d = oustaloup_zp_sections(gamma_d, params.oustaloup_order, params.w_low, params.w_high)
                self.frac_diff_filter = _TustinCascade(g_d, wz_d, wp_d, self.dt)
        else:
            self._diff_extra_order = False

    def reset(self) -> None:
        self.ef = 0.0
        self.last_u_pid = 0.0
        self.e_hist.clear()
        self.ef_hist.clear()
        self.int_state = 0.0
        self.prev_df_in = 0.0
        if self.frac_int_filter is not None:
            self.frac_int_filter.reset()
        if self.frac_diff_filter is not None:
            self.frac_diff_filter.reset()

    def step(self, error: float) -> float:
        """Hitung satu langkah kendali u_fopid(n) dengan anti-windup dan saturasi."""
        e = float(error)
        self.ef = self.ef + self.alpha_f * (e - self.ef)

        if self.p.method == "oustaloup":
            d_base = self.ef
            if self._diff_extra_order:
                d_step = (self.ef - self.prev_df_in) / self.dt
                self.prev_df_in = self.ef
                d_base = d_step
            d_term = self.frac_diff_filter.step(d_base) if self.frac_diff_filter is not None else d_base

            e_frac = self.frac_int_filter.step(e) if self.frac_int_filter is not None else e
            i_cand = self.int_state + e_frac * self.dt
            u_unsat = self.p.Kp * e + self.p.Ki * i_cand + self.p.Kd * d_term
            u_sat = max(self.p.u_min, min(self.p.u_max, u_unsat))
            windup = (u_unsat > self.p.u_max and e > 0.0) or (u_unsat < self.p.u_min and e < 0.0)
            if not windup:
                self.int_state = i_cand
            self.last_u_pid = u_sat
            return u_sat

        # Metode Grunwald-Letnikov waktu diskrit
        self.ef_hist.append(self.ef)
        if len(self.ef_hist) > self.mem_d:
            self.ef_hist.pop(0)
        ef_vec = np.asarray(self.ef_hist[::-1], dtype=np.float64)
        d_term = self.scale_d * float(np.dot(self.w_d[: len(ef_vec)], ef_vec))

        e_cand = self.e_hist + [e]
        if len(e_cand) > self.mem_i:
            e_cand = e_cand[-self.mem_i :]
        e_vec = np.asarray(e_cand[::-1], dtype=np.float64)
        i_term = self.scale_i * float(np.dot(self.w_i[: len(e_vec)], e_vec))

        u_unsat = self.p.Kp * e + self.p.Ki * i_term + self.p.Kd * d_term
        u_sat = max(self.p.u_min, min(self.p.u_max, u_unsat))
        windup = (u_unsat > self.p.u_max and e > 0.0) or (u_unsat < self.p.u_min and e < 0.0)
        self.e_hist.append(0.0 if windup else e)
        if len(self.e_hist) > self.mem_i:
            self.e_hist.pop(0)

        self.last_u_pid = u_sat
        return u_sat
