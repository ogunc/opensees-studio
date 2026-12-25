"""ASCE 10-15 design of latticed steel transmission structures (chapters 3 and 4).

Read from the text of ASCE/SEI 10-15 and pinned by its Appendix B examples. The
standard gives *design* stresses (no resistance factor) to compare with the
member forces of the design-factored loads (chapter 2).

The formulas are dimensionally consistent except those the standard writes with
``Ψ`` (1 for ksi, 2.62 for MPa): pass ``ksi``, one ksi in the stress unit you
use (1.0 with ksi, 6.894757 with MPa…), and for :func:`min_edge_distance`
``inch``, one inch in the length unit.

* :func:`column_stress` is ``Fa`` of 3.6 (Eqs. 3.6-1 to 3.6-3, the SSRC curve
  up to ``Cc`` and Euler beyond).
* :func:`angle_flat_width_ratio`, :func:`angle_local_stress` and
  :func:`angle_compression_stress` are 3.7.1 to 3.7.3: ``w/t`` of a 90° angle
  leg (``w = b - t - r``, Fig. 3-1), ``Fcr`` (Eqs. 3.7-1 to 3.7-3) and ``Fa``
  with ``Fcr`` in place of ``Fy`` in Eqs. 3.6-1 *and* 3.6-3 (as the text and
  Example 10 do).
* :func:`bracing_klr` is ``KL/r`` of 3.7.4.2 and 3.7.4.3 (Eqs. 3.7-5 to
  3.7-13) from the eccentricity at the ends (``L/r`` up to 120) and the
  rotational restraint of the ends (beyond 120); :func:`staggered_leg_l_over_r`
  is Fig. 3-2 and :func:`varying_force_k` ``K'`` of Eq. 3.7-14.
* :func:`slenderness_limit` is 3.4.
* :func:`tension_stress`, :func:`hole_diameter`, :func:`block_shear`,
  :func:`threaded_area` and :data:`GUY_FACTOR` are 3.10.
* :func:`moment_factor`, :func:`compression_interaction` and
  :func:`tension_interaction` are 3.12 and 3.13; :func:`cb_factor` Eq. 3.14-2.
* :func:`angle_section_moduli`, :func:`angle_elastic_moment` and
  :func:`angle_buckling_moment` are 3.14.8 (equal-leg angle beams).
* :func:`redundant_force` is ``Pr`` of 3.16.
* Bolts (chapter 4): :func:`bolt_shear_stress`, :func:`bolt_tension_stress`,
  :func:`combined_tension_stress`, :func:`bearing_strength`,
  :func:`min_end_distance`, :func:`min_spacing`, :func:`min_edge_distance` and
  :func:`attachment_hole_strength`.

Note: Example 1 of Appendix B gives ``Fa = 35.6 ksi`` for its 50 ksi L8×8×9/16
at ``L/r = 76``, which is ``Cc`` from ``Fy``; Eq. 3.6-3 with ``Fcr`` (what the
text of 3.7.3 says, and Example 10 does) gives 36.2 ksi. This module follows the
text.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from typing import Literal

#: Largest ``w/t`` of a 90° angle leg (3.7.1).
MAX_ANGLE_WT = 25.0
#: Design tension of a guy over its specified minimum breaking strength (3.10.5).
GUY_FACTOR = 0.65
#: Punched holes count this much larger than the nominal hole for net areas (3.10.1).
PUNCHED_HOLE_ALLOWANCE_IN = 1.0 / 16.0

EndEccentricity = Literal["concentric", "one_end", "both_ends"]
"""Normal framing eccentricity at none, one or both ends of the panel (``L/r`` ≤ 120)."""
EndRestraint = Literal["none", "one_end", "both_ends"]
"""Ends partially restrained against rotation (``L/r`` > 120, 3.7.4.5)."""
Role = Literal["leg", "other", "redundant", "tension_only"]


def _check_positive(**values: float) -> None:
    for name, value in values.items():
        if not math.isfinite(value) or value <= 0.0:
            raise ValueError(f"{name} must be positive, got {value!r}")


def column_slenderness(fy: float, e: float) -> float:
    """``Cc = π √(2E/Fy)`` (Eq. 3.6-3)."""
    _check_positive(fy=fy, e=e)
    return math.pi * math.sqrt(2.0 * e / fy)


def column_stress(klr: float, fy: float, e: float) -> float:
    """``Fa`` on the gross (or reduced) area of an axially loaded member (3.6)."""
    _check_positive(klr=klr, fy=fy, e=e)
    cc = column_slenderness(fy, e)
    if klr <= cc:
        return (1.0 - 0.5 * (klr / cc) ** 2) * fy
    return math.pi**2 * e / klr**2


def angle_flat_width_ratio(b: float, t: float, r: float = 0.0) -> float:
    """``w/t`` of a leg of width ``b``: ``w = b - t - r`` (Fig. 3-1).

    ``r`` is the fillet radius of a hot-rolled angle or the inside bend radius
    of a cold-formed one (at most ``2t`` for design). Leaving it at 0 gives the
    larger, safe ``w/t``.
    """
    _check_positive(b=b, t=t)
    if r < 0.0 or b - t - r <= 0.0:
        raise ValueError("the flat width b - t - r must be positive")
    return (b - t - r) / t


def limiting_wt(fy: float, *, ksi: float = 1.0) -> float:
    """``(w/t)lim = 80Ψ/√Fy`` (Eq. 3.7-1)."""
    _check_positive(fy=fy, ksi=ksi)
    return 80.0 / math.sqrt(fy / ksi)


def angle_local_stress(wt: float, fy: float, e: float, *, ksi: float = 1.0) -> float:
    """``Fcr`` of an angle leg (Eqs. 3.7-2 and 3.7-3), ``Fy`` up to ``(w/t)lim``."""
    _check_positive(wt=wt, fy=fy, e=e, ksi=ksi)
    lim = limiting_wt(fy, ksi=ksi)
    if wt <= lim:
        return fy
    if wt <= 144.0 / math.sqrt(fy / ksi):
        return (1.677 - 0.677 * wt / lim) * fy
    return 0.0332 * math.pi**2 * e / wt**2


def angle_compression_stress(
    klr: float, wt: float, fy: float, e: float, *, ksi: float = 1.0
) -> float:
    """``Fa`` of a 90° angle (3.7.2, 3.7.3): Eq. 3.6 with ``Fcr`` for ``Fy``."""
    return column_stress(klr, angle_local_stress(wt, fy, e, ksi=ksi), e)


def bracing_klr(
    l_over_r: float,
    *,
    eccentricity: EndEccentricity = "both_ends",
    restraint: EndRestraint = "none",
    redundant: bool = False,
) -> float:
    """``KL/r`` of a compression member other than a leg (3.7.4.2, 3.7.4.3).

    Up to ``L/r = 120`` the eccentricity at the ends decides (Eqs. 3.7-5 to
    3.7-7); beyond, the rotational restraint (3.7-8 to 3.7-10, or 3.7-11 to
    3.7-13 for a redundant member). The ranges each equation holds for are the
    slenderness limits of 3.4, which :func:`slenderness_limit` checks.
    """
    _check_positive(l_over_r=l_over_r)
    if l_over_r <= 120.0:
        if eccentricity == "concentric":
            return l_over_r
        if eccentricity == "one_end":
            return 30.0 + 0.75 * l_over_r
        return 60.0 + 0.5 * l_over_r
    if restraint == "one_end":
        return 28.6 + 0.762 * l_over_r
    if restraint == "both_ends":
        return 46.2 + 0.615 * l_over_r
    return l_over_r


def staggered_leg_l_over_r(length: float, rz: float, rx: float, *, case: str) -> float:
    """Controlling ``L/r`` of an equal-leg angle leg with staggered bracing (Fig. 3-2).

    ``case`` ``"a"`` is ``(2/3 L)/rz``; ``"b"`` and ``"c"`` are ``1.2 L/rx``,
    used with ``K = 1`` (Eq. 3.7-4).
    """
    _check_positive(length=length, rz=rz, rx=rx)
    if case == "a":
        return 2.0 / 3.0 * length / rz
    if case in ("b", "c"):
        return 1.2 * length / rx
    raise ValueError(f"case must be 'a', 'b' or 'c', got {case!r}")


def varying_force_k(p1: float, p2: float) -> float:
    """``K'`` out of the plane of a truss whose force changes over ``L`` (Eq. 3.7-14).

    ``p1`` is the larger compression, positive; ``p2`` the other force,
    positive in compression (Eq. 3.7-14a) and negative in tension (3.7-14b).
    """
    _check_positive(p1=p1)
    if p2 > p1:
        raise ValueError("p1 must be the larger compression")
    return 0.75 + 0.25 * p2 / p1


def slenderness_limit(role: Role) -> float:
    """Largest slenderness of 3.4.

    ``L/r`` 150 for a leg, ``KL/r`` 200 for other members carrying compression
    and 250 for redundant ones; ``L/r`` 500 for tension-only members (which must
    also exceed 300, :data:`TENSION_ONLY_MIN`).
    """
    return {"leg": 150.0, "other": 200.0, "redundant": 250.0, "tension_only": 500.0}[role]


#: A tension-only member detailed with draw needs ``L/r`` over this (3.4).
TENSION_ONLY_MIN = 300.0


def tension_stress(fy: float, *, one_leg: bool = False) -> float:
    """``Ft`` on the net area (3.10.1), ``0.9 Fy`` for an angle connected by one leg (3.10.2)."""
    _check_positive(fy=fy)
    return 0.9 * fy if one_leg else fy


def hole_diameter(nominal: float, *, punched: bool = True, inch: float = 1.0) -> float:
    """Hole diameter for net areas: ``1/16 in.`` more when punched (3.10.1)."""
    _check_positive(nominal=nominal, inch=inch)
    return nominal + (PUNCHED_HOLE_ALLOWANCE_IN * inch if punched else 0.0)


def block_shear(av: float, at: float, fy: float, fu: float) -> float:
    """Rupture of an angle's connected leg ``P = 0.60 Av Fu + At Fy`` (Eq. 3.10-1)."""
    _check_positive(fy=fy, fu=fu)
    if av < 0.0 or at < 0.0:
        raise ValueError("areas must not be negative")
    return 0.60 * av * fu + at * fy


def threaded_area(d: float, threads_per_length: float) -> float:
    """Stress area ``As = π/4 (d - 0.974/n)²`` (Eqs. 3.10-2 and 4.3-1)."""
    _check_positive(d=d, threads_per_length=threads_per_length)
    return math.pi / 4.0 * (d - 0.974 / threads_per_length) ** 2


def cb_factor(m1_over_m2: float) -> float:
    """``Cb = 1.75 + 1.05 M1/M2 + 0.3 (M1/M2)²``, at most 2.3 (Eq. 3.14-2).

    ``M1/M2`` is positive in reverse curvature.
    """
    return min(1.75 + 1.05 * m1_over_m2 + 0.3 * m1_over_m2**2, 2.3)


def moment_factor(m1_over_m2: float | None = None, *, restrained_ends: bool = True) -> float:
    """``Cm`` of 3.12: ``0.6 - 0.4 M1/M2`` without transverse load (``M1/M2``
    positive in reverse curvature); with transverse load (``None``) 0.85 with
    restrained ends, 1 otherwise."""
    if m1_over_m2 is None:
        return 0.85 if restrained_ends else 1.0
    return 0.6 - 0.4 * m1_over_m2


def compression_interaction(
    p: float,
    pa: float,
    py: float,
    mx: float = 0.0,
    max_: float = 1.0,
    my: float = 0.0,
    may: float = 1.0,
    *,
    pex: float = math.inf,
    pey: float = math.inf,
    cmx: float = 1.0,
    cmy: float = 1.0,
) -> float:
    """The larger left side of Eqs. 3.12-1 and 3.12-2 (axial compression and bending)."""
    _check_positive(pa=pa, py=py, max_=max_, may=may)
    if not (pex > 0.0 and pey > 0.0):
        raise ValueError("pex and pey must be positive")
    if p >= min(pex, pey):
        return math.inf
    eq1 = (
        p / pa + cmx * abs(mx) / (max_ * (1.0 - p / pex)) + cmy * abs(my) / (may * (1.0 - p / pey))
    )
    eq2 = p / py + abs(mx) / max_ + abs(my) / may
    return max(eq1, eq2)


def tension_interaction(
    p: float, pa: float, mx: float = 0.0, max_: float = 1.0, my: float = 0.0, may: float = 1.0
) -> float:
    """Left side of Eq. 3.13-1 (axial tension and bending)."""
    _check_positive(pa=pa, max_=max_, may=may)
    return p / pa + abs(mx) / max_ + abs(my) / may


def angle_section_moduli(b: float, t: float) -> tuple[float, float]:
    """``(Su, Sz) = (b²t/(1.5√2), b²t/(3√2))`` from centreline dimensions (Eq. 3.14-11).

    ``b`` is the leg width less ``t/2``.
    """
    _check_positive(b=b, t=t)
    return b * b * t / (1.5 * math.sqrt(2.0)), b * b * t / (3.0 * math.sqrt(2.0))


def angle_elastic_moment(
    kl: float, b: float, t: float, e: float, *, theta: float | None = None, plus: bool = True
) -> float:
    """``Me`` of a laterally unsupported equal-leg angle (Eqs. 3.14-7, 3.14-8).

    ``b`` is the leg width less ``t/2``; ``theta`` the angle of the load with
    the z-axis in radians, ``None`` for a load perpendicular to a leg; ``plus``
    the sign of the last term (load in the direction of Fig. 3-6).
    """
    _check_positive(kl=kl, b=b, t=t, e=e)
    sign = 1.0 if plus else -1.0
    if theta is None:
        root = math.sqrt(1.0 + 0.78 * kl**2 * t**2 / b**4)
        return 0.66 * e * b**4 * t / kl**2 * (root + sign)
    c2 = 1.0 + 3.0 * math.cos(theta) ** 2
    root = math.sqrt(math.sin(theta) ** 2 + 0.156 * c2 * kl**2 * t**2 / b**4)
    return 2.33 * e * b**4 * t / (c2 * kl**2) * (root + sign * math.sin(theta))


def angle_buckling_moment(me: float, myc: float) -> float:
    """``Mb`` of Eqs. 3.14-5 and 3.14-6 from ``Me`` and the compressive yield moment."""
    _check_positive(me=me, myc=myc)
    if me <= 0.5 * myc:
        return me
    return myc * (1.0 - myc / (4.0 * me))


def redundant_force(p: float, l_over_r: float) -> float:
    """``Pr`` a redundant bracing system must resist (Eq. 3.16-1), ``0.015P`` to ``0.025P``.

    ``p`` is the largest compression of the supported primary member and
    ``l_over_r`` its slenderness.
    """
    _check_positive(p=p, l_over_r=l_over_r)
    factor = 0.015 + 0.008 * (l_over_r - 60.0) / 60.0
    return min(max(factor, 0.015), 0.025) * p


def bolt_shear_stress(fu: float) -> float:
    """``Fv = 0.62 Fu`` of a bolt without an ASTM shear strength (4.3.2)."""
    _check_positive(fu=fu)
    return 0.62 * fu


def bolt_tension_stress(fu: float, proof: float | None = None) -> float:
    """``Ft``: the ASTM proof-load stress when specified, else ``0.6 Fu`` (4.3.3)."""
    _check_positive(fu=fu)
    return proof if proof is not None else 0.6 * fu


def combined_tension_stress(ft: float, fv: float, fv_applied: float) -> float:
    """``Ft(v) = Ft √(1 - (fv/Fv)²)`` (Eq. 4.3-2); 0 once ``fv`` reaches ``Fv``."""
    _check_positive(ft=ft, fv=fv)
    ratio = abs(fv_applied) / fv
    return ft * math.sqrt(1.0 - ratio**2) if ratio < 1.0 else 0.0


def bearing_strength(d: float, t: float, fu: float) -> float:
    """Largest bolt force for bearing: ``1.5 Fu d t`` (4.4), ``Fu`` the lesser of part and bolt."""
    _check_positive(d=d, t=t, fu=fu)
    return 1.5 * fu * d * t


def min_end_distance(
    p: float, fu: float, t: float, d: float, *, redundant: bool = False, drilled: bool = False
) -> float:
    """``emin`` of 4.5.1: the largest of Eqs. 4.5-1 to 4.5-3 (4.5-3 and 4.5-4 when redundant).

    Eq. 4.5-3 (``t + d/2``) does not apply to drilled holes.
    """
    _check_positive(fu=fu, t=t, d=d)
    candidates = [1.2 * d] if redundant else [1.2 * p / (fu * t), 1.3 * d]
    if not drilled:
        candidates.append(t + d / 2.0)
    return max(candidates)


def min_spacing(p: float, fu: float, t: float, d: float) -> float:
    """``smin = 1.2 P/(Fu t) + 0.6 d`` between hole centres (Eq. 4.5-5)."""
    _check_positive(fu=fu, t=t, d=d)
    return 1.2 * p / (fu * t) + 0.6 * d


def min_edge_distance(e_min: float, *, sheared: bool = False, inch: float = 1.0) -> float:
    """``fmin``: ``0.85 emin`` at a rolled edge (Eq. 4.5-6), ``+ 1/16 in.`` at a
    sheared or flame-cut one (Eq. 4.5-7)."""
    _check_positive(e_min=e_min, inch=inch)
    return 0.85 * e_min + (0.0625 * inch if sheared else 0.0)


def attachment_hole_strength(edge: float, hole: float, d: float, t: float, fu: float) -> float:
    """Largest bolt force at an attachment hole: the lesser of Eqs. 4.6-1 and 4.6-2.

    ``edge`` is the least distance from the hole centre to a member edge,
    ``hole`` the hole diameter (at most ``2d``).
    """
    _check_positive(edge=edge, hole=hole, d=d, t=t, fu=fu)
    if hole > 2.0 * d + 1e-12:
        raise ValueError("4.6 holds for holes up to twice the bolt diameter")
    return min(0.75 * (edge - 0.5 * hole) * t * fu, 1.35 * d * t * fu)
