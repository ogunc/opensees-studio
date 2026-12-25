"""ACI 318-19 18.10.7: coupling beams of special structural walls.

Every function works in the project's units, with ``mpa`` (one MPa) and ``mm``
(one millimetre) in them; the equations are the SI ones of the code.

- 18.10.7.1: ln/h ≥ 4, a beam of a special moment frame (18.6).
- 18.10.7.2: ln/h < 2 and Vu ≥ 0.33λ√f'c Acw: two intersecting groups of
  diagonal bars, unless the beam is shown not to weaken the gravity system.
- 18.10.7.4(a): Vn = 2 Avd fy sin α ≤ 0.83√f'c Acw, φ = 0.85 (21.2.4.4);
  (b) at least four bars per group.
- 18.10.7.4(c), each group confined: outside dimensions ≥ bw/2 across the
  width and bw/5 in the plane; Ash ≥ max(0.09 s bc f'c/fyt,
  0.3 s bc (Ag/Ach - 1) f'c/fyt) with the cover of 20.5.1 assumed on all four
  sides of the group; spacing along the diagonal ≤ 6 db and 18.7.5.3(d); legs
  ≤ 350 mm apart.
- 18.10.7.4(d), the whole section confined: the same Ash on the section, spacing
  ≤ min(150 mm, 6 db of the diagonal), legs ≤ 200 mm apart both ways.
- Without diagonals (18.10.7.3 or ln/h ≥ 2 at low shear): shear as a beam of
  18.6.5 with Vc = 0, Vn = Av fyt d / s ≤ 0.83√f'c Acw (18.10.4.4), φ = 0.75.

ACI 318-25 limits the spacing by the grade of the bars (Table 18.10.7.4), also in the
beams without diagonals: :func:`core.design.aci318_25_walls.coupling_tie_spacing`.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math

from opensees_studio.core.design.aci318_walls import ash_ratio, sqrt_fc

#: φ for shear of diagonally reinforced coupling beams (21.2.4.4).
PHI_DIAGONAL = 0.85
#: φ for shear of a coupling beam reinforced as a beam.
PHI_BEAM = 0.75


def diagonals_required(
    *, ln: float, h: float, vu: float, fc: float, acw: float, lam: float, mpa: float
) -> bool:
    """18.10.7.2: ``ln/h < 2`` and ``Vu ≥ 0.33λ√f'c Acw``."""
    return ln / h < 2.0 and abs(vu) >= 0.33 * lam * sqrt_fc(fc, mpa) * acw


def diagonal_angle(h: float, ln: float, offset: float) -> float:
    """α in radians, from the depth between the groups' centroids at the faces."""
    return math.atan2(h - 2.0 * offset, ln)


def shear_cap(fc: float, acw: float, mpa: float) -> float:
    """0.83√f'c Acw (18.10.7.4(a), 18.10.4.4)."""
    return 0.83 * sqrt_fc(fc, mpa) * acw


def diagonal_strength(
    *, avd: float, fy: float, alpha: float, fc: float, acw: float, mpa: float
) -> float:
    """Vn of Eq. (18.10.7.4): ``2 Avd fy sin α`` up to ``0.83√f'c Acw``."""
    return min(2.0 * avd * fy * math.sin(alpha), shear_cap(fc, acw, mpa))


def beam_strength(
    *, av: float, fyt: float, d: float, s: float, fc: float, acw: float, mpa: float
) -> float:
    """Vn of a coupling beam reinforced as a beam: ``Av fyt d / s`` (Vc = 0), capped."""
    return min(av * fyt * d / s, shear_cap(fc, acw, mpa))


def required_ash(*, s: float, bc: float, ag: float, ach: float, fc: float, fyt: float) -> float:
    """Ash of 18.10.7.4(c)(i)-(ii) and (d)(i)-(ii) for one direction."""
    return ash_ratio(ag, ach, fc, fyt) * s * bc


def section_tie_spacing(db_diagonal: float, mm: float) -> float:
    """18.10.7.4(d): the largest spacing of the hoops along the beam."""
    return min(150.0 * mm, 6.0 * db_diagonal)


def group_tie_spacing(db_diagonal: float, hx: float, mm: float) -> float:
    """18.10.7.4(c): 6 db of the diagonal and so of 18.7.5.3(d)."""
    so = min(max(100.0 + (350.0 - hx / mm) / 3.0, 100.0), 150.0) * mm
    return min(6.0 * db_diagonal, so)


def leg_spacing(core: float, legs: int) -> float:
    """The distance between legs spread evenly across ``core``."""
    return core / (legs - 1) if legs > 1 else core


__all__ = [
    "PHI_BEAM",
    "PHI_DIAGONAL",
    "beam_strength",
    "diagonal_angle",
    "diagonal_strength",
    "diagonals_required",
    "group_tie_spacing",
    "leg_spacing",
    "required_ash",
    "section_tie_spacing",
    "shear_cap",
]
