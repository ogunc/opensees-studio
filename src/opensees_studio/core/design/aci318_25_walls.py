"""What ACI 318-25 changes in special structural walls and their coupling beams (18.10).

The rest of 18.10 is that of :mod:`core.design.aci318_walls` and
:mod:`core.design.aci318_coupling`. Every function works in the project's units, with
``mpa`` (one MPa) and ``mm`` (one millimetre) in them. The constants are those of the
inch-pound edition, or their exact conversion.

- 18.10.3.3.2: only ``VuEh``, the shear of the horizontal earthquake, is amplified by
  Ωv ωv; there is no longer a limit of 3 Vu.
- Table 18.10.3.3.3: Ωv = 1.0 up to hwcs/lw = 1.0, 1.5 from 2.0, linear between; ωv =
  1.0 below hwcs/lw = 2.0, otherwise 0.8 + 0.09 hn^(1/3) ≥ 1.0 with hn in **feet** (the
  SI edition prints the same coefficient).
- 18.10.4.4: the limits of Vn are multiplied by αsh = 0.7 (1 + (bw + bcf) tcf / Acv)²,
  between 1.0 and 1.2, for the flange in compression.
- 18.10.4.1: f'c of the shear strength not above 12,000 psi.
- 21.2.4.1: φ = 0.60 does not apply to a wall with Ωv ≥ 1.5.
- Table 18.10.7.4: hoops of a coupling beam at 6, 5 or 4 db for bars of Grade 60, 80 or
  100, and 150 mm.

No Qt, no OpenSees.
"""

from __future__ import annotations

from opensees_studio.core.design.aci318_walls import Amplification, end_tie_spacing
from opensees_studio.core.units import UnitSystem, length_scale

#: 12,000 psi in MPa (18.10.4.1).
FC_LIMIT_MPA = 82.74


def overstrength_factor(hwcs_lw: float) -> float:
    """Ωv of Table 18.10.3.3.3."""
    return 1.0 + 0.5 * min(max(hwcs_lw - 1.0, 0.0), 1.0)


def dynamic_factor(hwcs_lw: float, hn_feet: float) -> float:
    """ωv of Table 18.10.3.3.3; ``hn_feet``: the structural height, in feet."""
    if hwcs_lw < 2.0:
        return 1.0
    return float(max(0.8 + 0.09 * hn_feet ** (1.0 / 3.0), 1.0))


def amplification(hwcs_lw: float, hn: float, units: UnitSystem) -> Amplification:
    """Ωv and ωv of a wall in a building of structural height ``hn``."""
    feet = hn * length_scale(units, UnitSystem.US_IN_KIP) / 12.0
    return Amplification(
        omega_v=overstrength_factor(hwcs_lw),
        omega_dyn=dynamic_factor(hwcs_lw, feet),
        earthquake_only=True,
    )


def shape_factor(width: float, thickness: float, acv: float) -> float:
    """αsh of Eq. (18.10.4.4): ``width`` is bw + bcf of the flange in compression and
    ``thickness`` its tcf; zeros without a flange."""
    return min(max(0.7 * (1.0 + width * thickness / acv) ** 2, 1.0), 1.2)


def shear_fc(fc: float, mpa: float) -> float:
    """The f'c that Eq. (18.10.4.1) and the limits of Vn take."""
    return min(fc, FC_LIMIT_MPA * mpa)


def coupling_tie_spacing(fy: float, db: float, mpa: float, mm: float) -> float:
    """Table 18.10.7.4: ``db`` and ``fy`` of the smallest diagonal or flexural bar.

    The same values as the rows of Table 18.10.6.5(b) next to the critical section.
    """
    return end_tie_spacing(fy, db, mpa, mm, near_critical=True)


__all__ = [
    "FC_LIMIT_MPA",
    "amplification",
    "coupling_tie_spacing",
    "dynamic_factor",
    "overstrength_factor",
    "shape_factor",
    "shear_fc",
]
