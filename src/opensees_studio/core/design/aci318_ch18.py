"""ACI 318-19 Chapter 18: special moment frames of reinforced concrete.

What a special moment frame needs beyond the strength design of Chapters 9, 10
and 22, for the members :mod:`core.design.rc_design` designs and Design →
Concrete Frame Check checks. Every function works in the project's units, with
``mpa`` (one MPa) and ``mm`` (one millimetre) in them.

Beams (18.6):

- 18.6.2.1: ln ≥ 4 d, bw ≥ min(0.3 h, 250 mm), the larger of the two in 318-25;
- 18.6.3.1: ρ ≤ 0.025 on each face, two bars continuous on each face;
- 18.6.3.2: at a joint face Mn+ ≥ Mn- / 2, and anywhere Mn of both senses ≥
  1/4 of the largest Mn at either face;
- 18.6.4: hoops over 2 h from each face, the first at 50 mm, s ≤ min(d/4, 6 db
  of the smallest longitudinal bar, 150 mm); elsewhere s ≤ d/2;
- 18.6.5: the design shear from the probable moments (1.25 fy, φ = 1) at both
  ends plus the gravity shear, with Vc = 0 when the earthquake part is at
  least half of it (18.6.5.2; beams carry no meaningful axial force here).

Columns (18.7):

- 18.7.2.1: least dimension ≥ 300 mm, ratio of the two ≥ 0.4;
- 18.7.3.2: strong column, ΣMnc ≥ 1.2 ΣMnb at each joint and direction;
- 18.7.4.1: 0.01 ≤ ρ ≤ 0.06;
- 18.7.5: over lo = max(h, lu / 6, 450 mm) from each end, hoops with every bar
  held by a hoop corner or a crosstie (so hx is the bar spacing, ≤ 350 mm),
  so ≤ min(least dimension / 4, 6 db, 100 + (350 - hx) / 3 within 100-150 mm)
  and Ash / (s bc) of Table 18.7.5.4; elsewhere s ≤ min(6 db, 150 mm);
- 18.7.6: the design shear from the probable moments of the column at its
  ends (the largest over the axial forces it sees), Vc = 0 when Pu < Ag f'c /
  20 and the earthquake part is at least half of Ve.

Joints (18.8): the shear from the beams' bars at 1.25 fy less the column
shear, against φ Vn = 0.85 γ λ √f'c Aj (Table 18.8.4.3: γ = 1.7 confined on
four faces, 1.2 on three or two opposite, 1.0 otherwise), and the column
depth ≥ 20 db of the beam bars through it (18.8.2.3).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from opensees_studio.core.design.aci318 import (
    Check,
    CurvePoint,
    RcSection,
    curve_paths,
    interaction_curve,
)


def probable_section(section: RcSection) -> RcSection:
    """The section with its bars at 1.25 fy (18.6.5.1, probable strength)."""
    return replace(section, fy=1.25 * section.fy)


def nominal_moment(curve: Sequence[CurvePoint], pn: float, sign: float) -> float:
    """``Mn`` (no φ) of the moments of ``sign`` at the axial force ``pn``; 0 outside."""
    best = 0.0
    for path in curve_paths(curve):
        for a, b in itertools.pairwise(path):
            if (a.pn - pn) * (b.pn - pn) <= 0.0 and a.pn != b.pn:
                t = (pn - a.pn) / (b.pn - a.pn)
                best = max(best, sign * (a.mn + t * (b.mn - a.mn)))
    return best


def moment_strengths(
    section: RcSection, axis: str = "y", pn: float = 0.0, probable: bool = False
) -> tuple[float, float]:
    """``(Mn+, Mn-)`` (or the probable ``Mpr``) about ``axis`` at ``pn``."""
    used = probable_section(section) if probable else section
    curve = interaction_curve(used, axis)  # type: ignore[arg-type]
    return nominal_moment(curve, pn, 1.0), nominal_moment(curve, pn, -1.0)


def largest_moment_over(
    section: RcSection, axis: str, axial: Sequence[float], probable: bool
) -> float:
    """The largest Mn (or Mpr) of either sense over the axial forces ``axial``."""
    used = probable_section(section) if probable else section
    curve = interaction_curve(used, axis)  # type: ignore[arg-type]
    low, high = min(axial, default=0.0), max(axial, default=0.0)
    forces = [low + (high - low) * k / 10.0 for k in range(11)]
    return max(max(nominal_moment(curve, p, s) for s in (1.0, -1.0)) for p in forces)


def smallest_moment_over(section: RcSection, axis: str, axial: Sequence[float]) -> float:
    """The smallest Mn (both senses) over the axial forces ``axial`` (18.7.3.2: the
    factored axial force giving the lowest flexural strength)."""
    curve = interaction_curve(section, axis)  # type: ignore[arg-type]
    low, high = min(axial, default=0.0), max(axial, default=0.0)
    forces = [low + (high - low) * k / 10.0 for k in range(11)]
    return min(min(nominal_moment(curve, p, s) for s in (1.0, -1.0)) for p in forces)


# ── beams ────────────────────────────────────────────────────────────


def beam_hoop_spacing(d: float, smallest_bar: float, mm: float) -> float:
    """18.6.4.4 (Grade 420): s ≤ min(d/4, 6 db, 150 mm)."""
    return min(d / 4.0, 6.0 * smallest_bar, 150.0 * mm)


def beam_capacity_shear(
    mpr_i: tuple[float, float], mpr_j: tuple[float, float], clear_span: float, gravity: float
) -> float:
    """18.6.5.1: ``(Mpr at one end + Mpr of the other sense at the other end) / ln + Vg``.

    ``mpr_i`` and ``mpr_j`` are ``(Mpr+, Mpr-)`` at the two ends; the larger of
    the two sway directions.
    """
    sway = max(mpr_i[0] + mpr_j[1], mpr_i[1] + mpr_j[0]) / clear_span
    return sway + abs(gravity)


def beam_checks_ch18(
    *,
    clear_span: float,
    d: float,
    b: float,
    h: float,
    rho_faces: tuple[float, float],
    face_strengths: Sequence[tuple[float, float]],
    hoop_spacing_end: float,
    hoop_limit: float,
    mm: float,
    latest: bool = False,
) -> list[Check]:
    """Dimensions, steel ratio, the moment rules of 18.6.3.2 and the end hoop spacing.

    ``face_strengths`` is ``(Mn+, Mn-)`` at end i, the middle and end j. ``latest``: the
    width of ACI 318-25, the larger of the two limits and not the smaller.
    """
    least = (max if latest else min)(0.3 * h, 250.0 * mm)
    out = [
        Check("SMF beam: clear span ≥ 4 d", 4.0 * d / clear_span, "18.6.2.1(a)", "4 d / ln"),
        Check(
            "SMF beam: width",
            least / b,
            "18.6.2.1(b)",
            f"{'max' if latest else 'min'}(0.3 h, 250 mm) / bw",
        ),
        Check("SMF beam: ρ ≤ 0.025", max(rho_faces) / 0.025, "18.6.3.1", "ρ / 0.025"),
    ]
    faces = [face_strengths[0], face_strengths[2]]
    half = max((neg / 2.0) / pos if pos > 0 else math.inf for pos, neg in faces)
    out.append(Check("SMF beam: Mn+ ≥ Mn- / 2 at the faces", half, "18.6.3.2", "Mn- / (2 Mn+)"))
    largest = max(max(pair) for pair in faces)
    smallest = min(min(pair) for pair in face_strengths)
    quarter = (largest / 4.0) / smallest if smallest > 0 else math.inf
    out.append(Check("SMF beam: Mn ≥ Mn,max / 4 anywhere", quarter, "18.6.3.2", "Mn,max / (4 Mn)"))
    out.append(
        Check(
            "SMF beam: hoop spacing at the ends",
            hoop_spacing_end / hoop_limit,
            "18.6.4.4",
            "s / min(d/4, 6 db, 150 mm)",
        )
    )
    return out


# ── columns ──────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Confinement:
    """Hoops of a column end zone (18.7.5)."""

    length: float
    """lo."""
    spacing_limit: float
    """so of 18.7.5.3 with hx."""
    ash_per_s: tuple[float, float]
    """Ash / s required across each direction (legs parallel to y, legs parallel to z)."""


def high_axial_force(pu: float, ag: float, fc: float, mpa: float) -> bool:
    """Pu > 0.3 Ag f'c or f'c > 70 MPa: the stricter hoops of 18.7.5.2(f) and 18.7.5.4(c)."""
    return pu > 0.3 * ag * fc or fc > 70.0 * mpa


def hx_limit(pu: float, ag: float, fc: float, *, mpa: float, mm: float) -> float:
    """Largest spacing of the supported bars of a special column (18.7.5.2(e), (f))."""
    return (200.0 if high_axial_force(pu, ag, fc, mpa) else 350.0) * mm


def confinement(
    *,
    b: float,
    h: float,
    cover: float,
    tie: float,
    bar: float,
    hx: float,
    clear_height: float,
    fc: float,
    fyt: float,
    pu: float,
    supported: int,
    mpa: float,
    mm: float,
) -> Confinement:
    """lo, so and Ash/s of a rectangular column of width ``b`` (z) and depth ``h`` (y).

    ``cover`` is to the outside of the longitudinal bars, so the hoop's outside
    is ``cover - tie`` from the face; bc is measured to the outside of the hoop.
    ``supported`` is nl, the bars around the core that a hoop or a crosstie holds.
    """
    length = max(h, b, clear_height / 6.0, 450.0 * mm)
    so = min(150.0 * mm, max(100.0 * mm, 100.0 * mm + (350.0 * mm - hx) / 3.0))
    spacing = min(min(b, h) / 4.0, 6.0 * bar, so)
    to_hoop = cover - tie
    bc_y, bc_z = h - 2.0 * to_hoop, b - 2.0 * to_hoop  # core across y and across z
    ag, ach = b * h, bc_y * bc_z
    factors = [0.3 * (ag / ach - 1.0) * fc / fyt, 0.09 * fc / fyt]
    if high_axial_force(pu, ag, fc, mpa):
        # Table 18.7.5.4 (c): kf = f'c/175 + 0.6 ≥ 1, kn = nl / (nl - 2).
        kf = max(1.0, fc / (175.0 * mpa) + 0.6)
        kn = supported / (supported - 2.0)
        factors.append(0.2 * kf * kn * pu / (fyt * ach))
    ratio = max(factors)
    # Ash across y (legs along y resist the shear along y) uses bc perpendicular: bc_z.
    return Confinement(length, spacing, (ratio * bc_z, ratio * bc_y))


def column_checks_ch18(
    *,
    b: float,
    h: float,
    rho: float,
    hx: float,
    hx_max: float,
    mm: float,
) -> list[Check]:
    """18.7.2.1, 18.7.4.1 and the bar support spacing hx of 18.7.5.2(f)."""
    least, other = min(b, h), max(b, h)
    return [
        Check("SMF column: least dimension ≥ 300 mm", 300.0 * mm / least, "18.7.2.1(a)", "300 / b"),
        Check("SMF column: aspect ≥ 0.4", 0.4 * other / least, "18.7.2.1(b)", "0.4 h / b"),
        Check("SMF column: ρ ≥ 0.01", 0.01 / rho if rho > 0 else math.inf, "18.7.4.1", "0.01 / ρ"),
        Check("SMF column: ρ ≤ 0.06", rho / 0.06, "18.7.4.1", "ρ / 0.06"),
        Check("SMF column: hx", hx / hx_max, "18.7.5.2", "hx / 350 mm, or 200 mm at high Pu"),
    ]


def column_capacity_shear(mpr: float, clear_height: float) -> float:
    """18.7.6.1: both ends at Mpr (the largest over the column's axial forces)."""
    return 2.0 * mpr / clear_height


def strong_column_ratio(columns: float, beams: float) -> float:
    """18.7.3.2: ``1.2 ΣMnb / ΣMnc`` (≤ 1 passes)."""
    if beams <= 0.0:
        return 0.0
    return 1.2 * beams / columns if columns > 0 else math.inf


# ── joints ───────────────────────────────────────────────────────────


def joint_gamma(column_continues: bool, beam_continues: bool, confined: bool) -> float:
    """Table 18.8.4.3 (γ, MPa units).

    ``beam_continues``: beams at both faces in the direction of the shear.
    ``confined``: transverse beams at both faces, at least 3/4 of the column's width (15.2.8).
    """
    missing = [column_continues, beam_continues, confined].count(False)
    return (1.7, 1.3, 1.0, 0.7)[missing]


def joint_shear_ratio(
    *,
    tension_forces: float,
    column_shear: float,
    gamma: float,
    fc: float,
    aj: float,
    mpa: float,
    lam: float = 1.0,
) -> float:
    """18.8.4: ``Vj / φVn`` with Vj = ΣT (1.25 fy As) - Vcol and φ = 0.85."""
    vn = gamma * lam * math.sqrt(fc / mpa) * mpa * aj
    vj = max(0.0, tension_forces - abs(column_shear))
    return vj / (0.85 * vn) if vn > 0 else math.inf
