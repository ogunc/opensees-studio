"""Torsion of solid reinforced concrete members after ACI 318-19 22.7 (SI expressions).

* **Threshold** (22.7.4.1): below ``φ 0.083 λ √f'c Acp²/pcp`` torsion is neglected
  (22.7.1.1). **Cracking** (22.7.5.1) is four times that. Both grow with the axial
  compression by ``√(1 + Nu / (0.33 Ag λ √f'c))``.
* **Compatibility torsion** (22.7.3.2): in a statically indeterminate structure where
  the member can shed its torsion, ``Tu`` may be reduced to ``φ Tcr``.
* **Section** (22.7.7.1a): ``√((Vu/bw d)² + (Tu ph / 1.7 Aoh²)²) ≤ φ (Vc/(bw d) + 0.66 √f'c)``.
* **Closed stirrups** (22.7.6.1a): ``At/s = Tu / (φ 2 Ao fyt cot θ)`` with ``Ao = 0.85
  Aoh`` and θ = 45° (22.7.6.1.1, 22.7.6.1.2), one leg, on top of the leg's share of the
  shear steel (R9.5.4.3); spacing up to ``ph/8`` and 300 mm (9.7.6.3.3).
* **Longitudinal steel** (22.7.6.1b): ``Al = Tu ph / (φ 2 Ao fy)``, no less than 9.6.4.3,
  besides the flexural steel (9.5.4.3).

``√f'c`` is at most 8.3 MPa (22.7.2.1) and ``fy``, ``fyt`` at most 420 MPa (20.2.2.4).
``mpa`` and ``mm`` are one MPa and one millimetre in the units of the inputs. No Qt,
no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from opensees_studio.core.design.rc_shapes import RcGeometry

PHI = 0.75


def _root(fc: float, mpa: float) -> float:
    return min(math.sqrt(fc / mpa), 8.3) * mpa


def cracking_torsion(
    geometry: RcGeometry, fc: float, mpa: float, *, lam: float = 1.0, nu: float = 0.0
) -> float:
    """``Tcr`` (Table 22.7.5.1), ``nu`` positive in compression. ``Tth`` is a quarter of it."""
    acp, pcp = geometry.torsion_outline()
    stress = 0.33 * lam * _root(fc, mpa)
    axial = max(0.0, 1.0 + nu / (geometry.gross_area * stress))
    return stress * acp**2 / pcp * math.sqrt(axial)


def design_torsion(
    tu: float,
    geometry: RcGeometry,
    fc: float,
    mpa: float,
    *,
    lam: float = 1.0,
    nu: float = 0.0,
    compatibility: bool = False,
) -> float:
    """The torsion to design for: 0 below ``φ Tth``, at most ``φ Tcr`` when it can redistribute."""
    phi_tcr = PHI * cracking_torsion(geometry, fc, mpa, lam=lam, nu=nu)
    tu = abs(tu)
    # Table 22.7.4.1 writes 0.083 for the threshold and Table 22.7.5.1 0.33 for cracking.
    if tu <= phi_tcr * 0.083 / 0.33:
        return 0.0
    return min(tu, phi_tcr) if compatibility else tu


@dataclass(frozen=True)
class TorsionSteel:
    """What a design torsion needs, with θ = 45°."""

    tu: float
    aoh: float
    ph: float
    at_s: float
    """One leg of the closed stirrup, area per length."""
    al: float
    """Longitudinal steel, the minimum of 9.6.4.3 included."""
    al_min: float
    spacing_limit: float
    """9.7.6.3.3."""


def torsion_steel(
    tu: float,
    geometry: RcGeometry,
    *,
    tie: float,
    fc: float,
    fy: float,
    fyt: float,
    mpa: float,
    mm: float,
) -> TorsionSteel:
    """Stirrups and longitudinal bars for the design torsion ``tu`` (of :func:`design_torsion`)."""
    fy, fyt = min(fy, 420.0 * mpa), min(fyt, 420.0 * mpa)
    aoh, ph = geometry.stirrup_outline(tie)
    acp, _pcp = geometry.torsion_outline()
    ao = 0.85 * aoh
    at_s = tu / (PHI * 2.0 * ao * fyt)
    least = max(at_s, 0.175 * mpa * geometry.b / fyt)
    al_min = max(0.0, 0.42 * _root(fc, mpa) * acp / fy - least * ph * fyt / fy)
    al = max(tu * ph / (PHI * 2.0 * ao * fy), al_min) if tu > 0.0 else 0.0
    return TorsionSteel(tu, aoh, ph, at_s, al, al_min, min(ph / 8.0, 300.0 * mm))


def section_ratio(
    vu: float, vc: float, bw: float, d: float, steel: TorsionSteel, fc: float, mpa: float
) -> float:
    """Demand over capacity of Eq. (22.7.7.1a)."""
    stress = math.hypot(vu / (bw * d), steel.tu * steel.ph / (1.7 * steel.aoh**2))
    return stress / (PHI * (vc / (bw * d) + 0.66 * math.sqrt(fc / mpa) * mpa))


def stirrup_ratio(
    vu: float, vc: float, d: float, fyt: float, legs: int, steel: TorsionSteel, provided: float
) -> float:
    """What an outer leg needs, shear share plus torsion, over ``provided`` (its area / s)."""
    av_s = max(0.0, abs(vu) / PHI - vc) / (fyt * d)
    return (av_s / legs + steel.at_s) / provided if provided > 0.0 else math.inf


__all__ = [
    "PHI",
    "TorsionSteel",
    "cracking_torsion",
    "design_torsion",
    "section_ratio",
    "stirrup_ratio",
    "torsion_steel",
]
