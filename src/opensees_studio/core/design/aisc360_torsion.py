"""AISC 360-22 H3: torsion of round and rectangular HSS, alone and combined.

H3.1 gives the torsional strength ``Tn = Fcr C`` (H3-1, φT = 0.90, ΩT = 1.67)
with ``Fcr`` of torsional yielding or buckling (H3-2a/b for round HSS, H3-3
to H3-5 for rectangular HSS, on the flat width ``h`` of the longer side) and
``C`` the conservative torsional constant of the User Note. H3.2 neglects
torsion while ``Tr ≤ 0.2 Tc``; above it the member is limited by H3-6,

    Pr/Pc + Mrx/Mcx + Mry/Mcy + (Vr/Vc + Tr/Tc)² ≤ 1.0,

with ``Vr/Vc`` the larger of the two axes, every term positive. The 2022
edition writes both bending axes and both shears into H3-6; the check uses it
only when the design settings pick AISC 360-22, so a 360-16 project keeps the
ratios it had.

Pure: shapes are read by their dimensions (``D`` and ``t`` for a round HSS,
``H``, ``B`` and ``t`` for a rectangular one).
"""

from __future__ import annotations

import math
from typing import Any

#: φT (LRFD) and ΩT (ASD) of H3.1.
PHI_T, OMEGA_T = 0.90, 1.67


def is_hss(shape: Any) -> bool:
    """True for the round and rectangular HSS H3.1 covers."""
    return type(shape).__name__ in ("RectHSS", "RoundHSS")


def torsional_constant(shape: Any) -> float:
    """``C`` of the User Note to H3.1 (conservative)."""
    t = float(shape.t)
    if type(shape).__name__ == "RoundHSS":
        return math.pi * (float(shape.D) - t) ** 2 * t / 2.0
    return 2.0 * (float(shape.B) - t) * (float(shape.H) - t) * t - 4.5 * (4.0 - math.pi) * t**3


def critical_stress(shape: Any, fy: float, e: float, length: float) -> tuple[float, str]:
    """``Fcr`` of H3.1 and the equation that gives it."""
    t = shape.t
    if type(shape).__name__ == "RoundHSS":
        ratio = shape.D / t
        long = 1.23 * e / (math.sqrt(length / shape.D) * ratio**1.25) if length > 0 else math.inf
        short = 0.60 * e / ratio**1.5
        fcr, eq = (long, "H3-2a") if long >= short else (short, "H3-2b")
        if fcr >= 0.6 * fy:
            return 0.6 * fy, f"{eq} (0.6 Fy)"
        return fcr, eq
    h = max(shape.H, shape.B) - 3.0 * t
    ratio = h / t
    root = math.sqrt(e / fy)
    if ratio <= 2.45 * root:
        return 0.6 * fy, "H3-3"
    if ratio <= 3.07 * root:
        return 0.6 * fy * 2.45 * root / ratio, "H3-4"
    return 0.458 * math.pi**2 * e / ratio**2, "H3-5"


def torsional_strength(
    shape: Any, fy: float, e: float, length: float, method: str
) -> tuple[float, float, str, float]:
    """``(Tn, Tc, equation, Fcr)``: nominal and available torsional strength (H3-1)."""
    fcr, eq = critical_stress(shape, fy, e, length)
    nominal = fcr * torsional_constant(shape)
    available = PHI_T * nominal if method == "LRFD" else nominal / OMEGA_T
    return nominal, available, f"H3-1 / {eq}", fcr


def combined_ratio(
    p: float, mx: float, my: float, vx: float, vy: float, t: float
) -> tuple[float, str]:
    """H3-6 from the ratios of each force to its available strength (all taken positive)."""
    v = max(abs(vx), abs(vy))
    return abs(p) + abs(mx) + abs(my) + (v + abs(t)) ** 2, "H3-6"
