"""ASCE 7-16 Chapter 18: viscous damping of the dampers and their design responses.

:func:`viscous_damping` is Eqs. 18.7-50 and 18.7-51 for velocity-dependent
dampers placed in the storeys (one group per level, in the storey below it):
the work of each damper in one cycle of the mode at the amplitude given
(``λ C ω^α u0^(1+α)``, λ = π for a linear damper) over 4π times the strain
energy of the mode. :func:`device_responses` gives the axial drift, velocity
and force of one damper of each group at the design earthquake and the MCER
(18.7.2.3 and 18.7.4.5, stage of maximum velocity), and
:func:`force_coefficients` the C_mFD and C_mFV of Tables 18.7-2 and 18.7-3.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass

from opensees_studio.core.design.damper_model import DampedLevel

_ALPHAS = (0.25, 0.5, 0.75, 1.0)
_BETAS = (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
#: Table 18.7-2, C_mFD for μ ≤ 1.0, and the μ from which C_mFD = 1.0.
_CFD = (
    (1.00, 1.00, 1.00, 1.00),
    (1.00, 1.00, 1.00, 1.00),
    (1.00, 0.95, 0.94, 0.93),
    (1.00, 0.92, 0.88, 0.86),
    (1.00, 0.88, 0.81, 0.78),
    (1.00, 0.84, 0.73, 0.71),
    (1.00, 0.79, 0.64, 0.64),
    (1.00, 0.75, 0.55, 0.58),
    (1.00, 0.70, 0.50, 0.53),
    (1.00, 0.66, 0.50, 0.50),
    (1.00, 0.62, 0.50, 0.50),
)
_CFD_MU = (1.0, 1.0, 1.1, 1.2, 1.3, 1.4, 1.6, 1.7, 1.9, 2.1, 2.2)
#: Table 18.7-3, C_mFV.
_CFV = (
    (1.00, 0.35, 0.20, 0.10),
    (1.00, 0.44, 0.31, 0.20),
    (1.00, 0.56, 0.46, 0.37),
    (1.00, 0.64, 0.58, 0.51),
    (1.00, 0.70, 0.69, 0.62),
    (1.00, 0.75, 0.77, 0.71),
    (1.00, 0.80, 0.84, 0.77),
    (1.00, 0.83, 0.90, 0.81),
    (1.00, 0.90, 0.94, 0.90),
    (1.00, 1.00, 1.00, 1.00),
    (1.00, 1.00, 1.00, 1.00),
)


def _interp(xs: Sequence[float], ys: Sequence[float], x: float) -> float:
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    i = bisect.bisect_right(xs, x)
    x0, x1 = xs[i - 1], xs[i]
    return ys[i - 1] + (ys[i] - ys[i - 1]) * (x - x0) / (x1 - x0)


def _table(rows: Sequence[Sequence[float]], beta: float, alpha: float) -> float:
    by_beta = [_interp(_ALPHAS, row, alpha) for row in rows]
    return _interp(_BETAS, by_beta, beta)


def force_coefficients(beta: float, alpha: float, mu: float) -> tuple[float, float]:
    """C_mFD and C_mFV of Tables 18.7-2 and 18.7-3 (linear interpolation)."""
    cfd = _table(_CFD, beta, alpha)
    mu_one = _interp(_BETAS, _CFD_MU, beta)
    if mu >= mu_one:
        cfd = 1.0
    elif mu > 1.0:
        cfd += (1.0 - cfd) * (mu - 1.0) / (mu_one - 1.0)
    return cfd, _table(_CFV, beta, alpha)


def work_factor(alpha: float) -> float:
    """λ of the energy of one cycle of a damper F = C v^α: 2^(2+α) Γ(1+α/2)² / Γ(2+α)."""
    return float(
        2.0 ** (2.0 + alpha) * math.gamma(1.0 + alpha / 2.0) ** 2 / math.gamma(2.0 + alpha)
    )


def has_dampers(levels: Sequence[DampedLevel]) -> bool:
    return any(lv.damper_count > 0 and lv.damper_c > 0.0 for lv in levels)


def _bottom_up(levels: Sequence[DampedLevel]) -> list[int]:
    return sorted(range(len(levels)), key=lambda i: levels[i].height)


def viscous_damping(
    levels: Sequence[DampedLevel], shape: Sequence[float], period: float, amplitude: float, g: float
) -> float:
    """βVm of Eqs. 18.7-50 and 18.7-51 for the mode ``shape`` (1 at the roof) at roof
    displacement ``amplitude`` (only nonlinear dampers depend on it)."""
    omega = 2.0 * math.pi / period
    a = abs(amplitude)
    strain = 0.5 * sum(
        lv.weight / g * (omega * a * p) ** 2 for lv, p in zip(levels, shape, strict=True)
    )
    if strain <= 0.0:
        return 0.0
    work = 0.0
    below = 0.0
    for i in _bottom_up(levels):
        lv = levels[i]
        drift = shape[i] - below
        below = shape[i]
        if lv.damper_count <= 0 or lv.damper_c <= 0.0:
            continue
        u0 = abs(a * drift) * math.cos(math.radians(lv.damper_angle))
        work += (
            lv.damper_count
            * work_factor(lv.damper_alpha)
            * lv.damper_c
            * omega**lv.damper_alpha
            * u0 ** (1.0 + lv.damper_alpha)
        )
    return work / (4.0 * math.pi * strain)


@dataclass(frozen=True)
class DeviceResponse:
    """One damper of the group in the storey below ``name``."""

    name: str
    count: int
    drift_d: float
    velocity_d: float
    force_d: float
    drift_m: float
    velocity_m: float
    force_m: float


def device_responses(
    levels: Sequence[DampedLevel],
    drifts_d: Sequence[float],
    velocities_d: Sequence[float],
    drifts_m: Sequence[float],
    velocities_m: Sequence[float],
) -> list[DeviceResponse]:
    """Axial drift, velocity and force F = C v^α of one damper per group, at the design
    earthquake and the MCER, from the storey drifts and velocities (bottom up)."""
    out = []
    for k, i in enumerate(_bottom_up(levels)):
        lv = levels[i]
        if lv.damper_count <= 0 or lv.damper_c <= 0.0:
            continue
        c = math.cos(math.radians(lv.damper_angle))
        vd, vm = velocities_d[k] * c, velocities_m[k] * c
        out.append(
            DeviceResponse(
                lv.name,
                lv.damper_count,
                drifts_d[k] * c,
                vd,
                lv.damper_c * vd**lv.damper_alpha,
                drifts_m[k] * c,
                vm,
                lv.damper_c * vm**lv.damper_alpha,
            )
        )
    return out
