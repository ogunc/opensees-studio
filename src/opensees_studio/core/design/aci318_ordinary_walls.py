"""ACI 318-19 Chapter 11: ordinary structural walls and the beams that couple them.

The in-plane flexure with axial force is that of 22.4 on the wall's fibres, as for a
special wall (:mod:`core.design.aci318_walls`). Every function works in the
project's units, with ``mpa`` (one MPa) and ``mm`` (one millimetre) in them; the
equations are the SI ones of the code.

- 11.5.3.1: Pn = 0.55 f'c Ag (1 - (k lc / 32h)²) where the resultant is within the
  middle third of the thickness (e ≤ h/6), φ = 0.65; k = 1.0 for a wall braced at
  each floor and free to rotate there (Table 11.5.3.2). Its walls are at least
  100 mm and 1/25 of the lesser of the unsupported length and height thick (11.3.1.1).
- 11.5.4.2 and 11.5.4.3: Vn = (αc λ√f'c + ρt fyt) Acv ≤ 0.66√f'c Acv, αc of 18.10.4.1;
  11.5.4.4: αc = 0.17 (1 + Nu / (3.5 Ag)) ≥ 0 in net axial tension; φ = 0.75.
- 11.6.1: where Vu ≤ 0.5 φ αc λ√f'c Acv, ρl ≥ 0.0012 and ρt ≥ 0.0020 with bars up to
  16 mm of fy ≥ 420 MPa, otherwise 0.0015 and 0.0025. The SI edition of ACI 318-19
  prints 0.04 instead of 0.5, a conversion applied twice (αc is already in SI
  units): the inch-pound edition and both of ACI 318-25 have 0.5.
- 11.6.2: above it, ρt ≥ 0.0025 and ρl ≥ 0.0025 + 0.5 (2.5 - hw/lw)(ρt - 0.0025), not
  less than 0.0025 and not more than the ρt the strength needs.
- 11.7.2, 11.7.3: spacing ≤ 3h and 450 mm; where the strength needs shear
  reinforcement, also lw/3 (vertical bars) and lw/5 (horizontal bars); two curtains
  where h > 250 mm. 11.7.4.1: ties where Ast > 0.01 Ag.
- Beams without diagonal bars, 22.5.5.1: Vc = 0.17λ√f'c bw d with stirrups, Vs = Av fyt
  d / s ≤ 0.66√f'c bw d. Where ln/h < 4 the beam is deep (9.9.1.1): Vu ≤ φ 0.83√f'c bw d
  (9.9.2.1), Av ≥ 0.0025 bw s and s ≤ min(d/5, 300 mm) (9.9.3.1, 9.9.4.3).

No Qt, no OpenSees.
"""

from __future__ import annotations

from dataclasses import dataclass

from opensees_studio.core.design.aci318 import EPS_CU
from opensees_studio.core.design.aci318_walls import alpha_c, shear_cap, sqrt_fc

PHI_SHEAR = 0.75
PHI_AXIAL = 0.65


def alpha_with_axial(hw_lw: float, pu: float, ag: float, mpa: float) -> float:
    """αc of 11.5.4.3, or of 11.5.4.4 where ``pu`` (compression positive) is tension."""
    if pu >= 0.0:
        return alpha_c(hw_lw)
    return max(0.17 * (1.0 + pu / mpa / (3.5 * ag)), 0.0)


def shear_strength(
    *, alpha: float, acv: float, fc: float, rho_t: float, fyt: float, lam: float, mpa: float
) -> float:
    """Vn of 11.5.4.3, at most that of 11.5.4.2."""
    vn = (alpha * lam * sqrt_fc(fc, mpa) + rho_t * fyt) * acv
    return min(vn, shear_cap(acv, fc, mpa))


def required_rho_t(
    *,
    vu: float,
    phi: float,
    alpha: float,
    acv: float,
    fc: float,
    fyt: float,
    lam: float,
    mpa: float,
) -> float:
    """The ρt Vu needs beyond the concrete's share (0 when it needs none)."""
    return max((abs(vu) / (phi * acv) - alpha * lam * sqrt_fc(fc, mpa)) / fyt, 0.0)


def low_shear(vu: float, alpha: float, acv: float, fc: float, lam: float, mpa: float) -> bool:
    """Whether 11.6.1 (and not 11.6.2) gives the least reinforcement."""
    return abs(vu) <= 0.5 * PHI_SHEAR * alpha * lam * sqrt_fc(fc, mpa) * acv


def minimum_ratios(
    *, low: bool, small_bars: bool, hw_lw: float, rho_t: float, rho_t_required: float
) -> tuple[float, float]:
    """The least ``(ρl, ρt)`` of Table 11.6.1 (``low``) or 11.6.2."""
    if low:
        return (0.0012, 0.0020) if small_bars else (0.0015, 0.0025)
    slope = 0.0025 + 0.5 * (2.5 - hw_lw) * (rho_t - 0.0025)
    # "Need not exceed the ρt required for strength" cuts Eq. (11.6.2), not the 0.0025.
    return max(min(slope, rho_t_required), 0.0025), 0.0025


def spacing_limits(
    h: float, lw: float, mm: float, *, shear_steel_needed: bool
) -> tuple[float, float]:
    """The largest spacing of the vertical and of the horizontal bars (11.7.2.1, 11.7.3.1)."""
    limit = min(3.0 * h, 450.0 * mm)
    if not shear_steel_needed:
        return limit, limit
    return min(limit, lw / 3.0), min(limit, lw / 5.0)


def simplified_axial(*, fc: float, ag: float, k: float, lc: float, h: float) -> float:
    """Pn of Eq. (11.5.3.1); 0 for a wall so slender that it would be negative."""
    return 0.55 * fc * ag * max(1.0 - (k * lc / (32.0 * h)) ** 2, 0.0)


def simplified_thickness(lu: float, lw: float, mm: float) -> float:
    """The least thickness of a bearing wall of the simplified method (11.3.1.1)."""
    return max(100.0 * mm, min(lu, lw) / 25.0)


@dataclass(frozen=True)
class BeamFlexure:
    """A rectangular beam bent about its strong axis, tension steel only."""

    phi_mn: float
    phi: float
    a: float


def beam_flexure(
    *, steel: float, fy: float, fc: float, bw: float, d: float, es: float, mpa: float
) -> BeamFlexure:
    """φMn = φ As fy (d - a/2), φ of Table 21.2.2; 0 when the steel does not yield."""
    a = steel * fy / (0.85 * fc * bw)
    beta1 = min(0.85, max(0.65, 0.85 - 0.05 * (fc / mpa - 28.0) / 7.0))
    c = a / beta1
    if c >= d:
        return BeamFlexure(0.0, 0.65, a)
    eps_t, eps_ty = EPS_CU * (d - c) / c, fy / es
    if eps_t < eps_ty:
        return BeamFlexure(0.0, 0.65, a)
    phi = min(0.65 + 0.25 * (eps_t - eps_ty) / 0.003, 0.90)
    return BeamFlexure(phi * steel * fy * (d - a / 2.0), phi, a)


@dataclass(frozen=True)
class BeamShear:
    """Vc, Vs (as provided, capped) and whether Vs passed its cap."""

    vc: float
    vs: float

    @property
    def vn(self) -> float:
        return self.vc + self.vs


def beam_shear(
    *,
    av: float,
    fyt: float,
    s: float | None,
    d: float,
    bw: float,
    fc: float,
    lam: float,
    mpa: float,
) -> BeamShear:
    """22.5.5.1 and 22.5.8.5.3, with the cap of 22.5.1.2 (and of 9.9.2.1, the same sum)."""
    root = sqrt_fc(fc, mpa)
    vs = av * fyt * d / s if s else 0.0
    return BeamShear(vc=0.17 * lam * root * bw * d, vs=min(vs, 0.66 * root * bw * d))


def deep_beam_spacing(d: float, mm: float) -> float:
    """9.9.4.3: the largest spacing of the distributed bars of a deep beam."""
    return min(d / 5.0, 300.0 * mm)


__all__ = [
    "PHI_AXIAL",
    "PHI_SHEAR",
    "BeamFlexure",
    "BeamShear",
    "alpha_with_axial",
    "beam_flexure",
    "beam_shear",
    "deep_beam_spacing",
    "low_shear",
    "minimum_ratios",
    "required_rho_t",
    "shear_strength",
    "simplified_axial",
    "simplified_thickness",
    "spacing_limits",
]
