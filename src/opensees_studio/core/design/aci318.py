"""Reinforced concrete members after ACI 318-19 (SI expressions, consistent units).

The section is a cloud of fibres — concrete (``fc``) and reinforcing bars
(``fy``, ``Es``) — so any shape the Concrete Section Wizard or the Section
Designer draws is checked the same way.

* **Axial force and bending** (22.2, 22.4, 21.2): strain compatibility with
  ``εcu = 0.003`` and the equivalent rectangular stress block ``0.85 f'c`` over
  ``a = β1 c`` (β1 of 22.2.2.4.3), bars elastic-perfectly plastic. The nominal
  axial force and moment for a sweep of neutral-axis depths about one axis give
  the interaction curve; φ goes from 0.65 (tied) or 0.75 (spiral) to 0.90 as the
  net tensile strain of the extreme bar goes from ``εty`` to ``εty + 0.003``
  (Table 21.2.2), and ``φPn,max = 0.80 φP0`` tied, ``0.85 φP0`` spiral
  (22.4.2.1). Biaxial bending: Bresler's reciprocal load method above
  ``0.1 f'c Ag``, the linear load contour below.
* **Shear** (22.5): ``Vc = (0.17 λ √f'c + Nu / (6 Ag)) bw d`` with
  Av ≥ Av,min (9.6.3.4), ``(0.66 λ λs ρw^(1/3) √f'c + Nu / (6 Ag)) bw d``
  below it (Table 22.5.5.1 (a) and (c)), ``Vs = Av fyt d / s``,
  ``Nu / (6 Ag) ≤ 0.05 f'c``, ``Vs ≤ 0.66 √f'c bw d`` (22.5.1.2), ``φ = 0.75``.
  ``√f'c ≤ 8.3 MPa`` in Vc below Av,min (22.5.3.1) and in torsion (22.7.2.1).
  ``fyt ≤ 420 MPa`` in Vs (22.5.3.3).
* **Torsion threshold** (22.7.4.1): ``φ 0.083 λ √f'c Acp² / pcp`` times
  ``√(1 + Nu / (0.33 Ag λ √f'c))`` with an axial force; above it the
  member needs torsion design, which is reported, not done.
* **Beams** (Pu < 0.1 f'c Ag): ``As,min = max(0.25 √f'c / fy, 1.4 / fy) bw d``
  (9.6.1.2) and ``εt ≥ 0.004`` (9.3.3.1).
* **Columns** (Pu ≥ 0.1 f'c Ag in some load set): ``0.01 Ag ≤ Ast ≤ 0.08 Ag``
  (10.6.1.1).

``mpa`` is the size of one MPa in the stresses' unit: the √f'c expressions are
written in MPa. No Qt, no OpenSees.
"""

from __future__ import annotations

import functools
import itertools
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from opensees_studio.core.design.concrete_outline import ConcreteOutline

EPS_CU = 0.003

#: Said by the concrete and footing checks, their report and their help: one set of
#: formulas, so a ratio never depends on the unit system (the owner's ruling, slice 26).
SI_FORMULAS_NOTE = (
    "ACI limits are evaluated with the code's SI formulas in every unit system, so a "
    "result never depends on the unit system; the inch-pound formulas of the code give "
    "values that differ by a percent or two."
)


@dataclass(frozen=True)
class RcSection:
    """Fibres of one section: concrete ``(y, z, area)`` and bars ``(y, z, area)``."""

    concrete: np.ndarray
    bars: np.ndarray
    fc: float
    fy: float
    es: float
    mpa: float = 1e6
    transverse: Literal["tied", "spiral"] = "tied"
    mm: float = 1e-3
    """The size of one millimetre in the lengths' unit (the size effect λs)."""
    outline: ConcreteOutline | None = None
    """The concrete's real shape (the patches the fibres come from). Without it the
    concrete is its fibres: depths from the outermost fibre centroids, whole fibres
    in the stress block."""

    @property
    def gross_area(self) -> float:
        """``Ag``: the concrete, which (as in OpenSees) also covers the bars."""
        if self.outline is not None:
            return self.outline.area
        return float(self.concrete[:, 2].sum())

    def top(self, column: int, sign: float) -> float:
        """The compressed face: the largest ``sign × coordinate`` of the concrete."""
        if self.outline is not None:
            return self.outline.top(column, sign)
        values = self.concrete[:, column]
        return float(values.max()) if sign > 0 else float(-values.min())

    def height(self, column: int) -> float:
        """The overall depth of the concrete along ``column`` (0: y, 1: z)."""
        return self.top(column, 1.0) + self.top(column, -1.0)

    def centroid(self, column: int) -> float:
        """The concrete's centroid along ``column``."""
        if self.outline is not None:
            return self.outline.centroid(column)
        conc = self.concrete
        return float((conc[:, column] * conc[:, 2]).sum()) / self.gross_area

    @property
    def steel_area(self) -> float:
        return float(self.bars[:, 2].sum())

    @property
    def beta1(self) -> float:
        """β1 of ACI 318-19 22.2.2.4.3."""
        fc = self.fc / self.mpa
        return float(min(0.85, max(0.65, 0.85 - 0.05 * (fc - 28.0) / 7.0)))

    @functools.cached_property
    def p0(self) -> float:
        """Nominal axial strength without bending, ``0.85 f'c (Ag - Ast) + fy Ast``."""
        return 0.85 * self.fc * (self.gross_area - self.steel_area) + self.fy * self.steel_area

    @property
    def phi_compression(self) -> float:
        return 0.75 if self.transverse == "spiral" else 0.65

    @property
    def pn_max(self) -> float:
        """``φPn,max`` (22.4.2.1)."""
        factor = 0.85 if self.transverse == "spiral" else 0.80
        return factor * self.phi_compression * self.p0

    def phi(self, eps_t: float) -> float:
        """Strength reduction of Table 21.2.2 for the net tensile strain ``eps_t``."""
        eps_ty = self.fy / self.es
        low = self.phi_compression
        if eps_t <= eps_ty:
            return low
        if eps_t >= eps_ty + 0.003:
            return 0.90
        return low + (0.90 - low) * (eps_t - eps_ty) / 0.003


@dataclass(frozen=True)
class CurvePoint:
    """One neutral-axis depth: nominal forces and the strength reduction."""

    pn: float
    """Axial force, compression positive."""
    mn: float
    """Moment about the section centroid, positive for compression on the +side."""
    phi: float
    eps_t: float
    c: float | None = None
    """The neutral-axis depth (None for pure tension or a point given by hand)."""
    axis: str = ""
    sign: float = 0.0


#: The most steps :func:`_refine` takes; a bracketed secant (Illinois) on the
#: neutral-axis depth meets :data:`REFINE_TOLERANCE` in five to ten.
REFINE_STEPS = 60
#: Relative precision of the value :func:`_refine` matches, and of ``c`` itself.
REFINE_TOLERANCE = 1e-10


def nominal_point(section: RcSection, axis: Literal["y", "z"], sign: float, c: float) -> CurvePoint:
    """Nominal forces for the neutral-axis depth ``c`` from the compressed face.

    ``sign`` +1 compresses the +``axis`` side, -1 the other. Depths are measured
    from the compressed face (:meth:`RcSection.top`); with an outline the stress
    block covers exactly the concrete within ``a`` of it.
    """
    column = 0 if axis == "y" else 1
    bars = section.bars
    centroid = section.centroid(column)
    top = section.top(column, sign)
    depth_s = top - sign * bars[:, column]
    a = section.beta1 * c
    if section.outline is not None:
        area, first = section.outline.profile(column, sign).above(a)
        block = 0.85 * section.fc * area
        # Σ force × arm with arm = top - depth - sign × centroid.
        block_moment = 0.85 * section.fc * ((top - sign * centroid) * area - first)
    else:
        conc = section.concrete
        depth_c = top - sign * conc[:, column]
        forces = 0.85 * section.fc * conc[:, 2] * (depth_c <= a)
        block = float(forces.sum())
        block_moment = float((forces * sign * (conc[:, column] - centroid)).sum())
    strain = EPS_CU * (c - depth_s) / c
    stress = np.clip(strain * section.es, -section.fy, section.fy)
    # Displaced concrete: a bar in the compression block replaces concrete.
    displaced = 0.85 * section.fc * bars[:, 2] * (depth_s <= a)
    steel_force = stress * bars[:, 2] - displaced
    pn = float(block + steel_force.sum())
    arm_s = sign * (bars[:, column] - centroid)
    mn = sign * float(block_moment + (steel_force * arm_s).sum())
    eps_t = float(-strain.min()) if strain.size else 0.0
    return CurvePoint(pn=pn, mn=mn, phi=section.phi(eps_t), eps_t=eps_t, c=c, axis=axis, sign=sign)


def _design_axial(point: CurvePoint, section: RcSection) -> float:
    """``φPn`` of ``point``, held to ``φPn,max`` (22.4.2.1)."""
    return min(point.phi * point.pn, section.pn_max)


def _refine(
    section: RcSection,
    first: CurvePoint,
    second: CurvePoint,
    value: Callable[[CurvePoint], float],
    target: float,
    strength: Callable[[CurvePoint], float],
) -> CurvePoint:
    """The point between two sampled points of one sweep where ``value`` is ``target``:
    a bracketed secant on the neutral-axis depth (the curve between samples is not a
    chord). Where ``value`` jumps over ``target`` (a bar entering the stress block takes
    its concrete out at once) the side of the jump with the smaller ``strength``."""
    assert first.c is not None and second.c is not None
    axis: Literal["y", "z"] = "y" if first.axis == "y" else "z"
    c0, c1 = first.c, second.c
    f0, f1 = value(first) - target, value(second) - target
    best = first if abs(f0) <= abs(f1) else second
    scale = max(abs(target), abs(value(first)), abs(value(second)), 1e-300)
    side = 0
    for _ in range(REFINE_STEPS):
        if abs(c1 - c0) <= REFINE_TOLERANCE * max(c0, c1) or f0 == f1:
            if abs(value(best) - target) > REFINE_TOLERANCE * scale:
                ends = (nominal_point(section, axis, first.sign, c) for c in (c0, c1))
                return min(ends, key=strength)
            break
        c = c1 - f1 * (c1 - c0) / (f1 - f0)
        if not min(c0, c1) < c < max(c0, c1):
            c = 0.5 * (c0 + c1)
        point = nominal_point(section, axis, first.sign, c)
        f = value(point) - target
        if abs(f) < abs(value(best) - target):
            best = point
        if abs(f) <= REFINE_TOLERANCE * scale:
            break
        if f * f1 < 0.0:
            c0, f0 = c1, f1
            if side == 1:
                f0 *= 0.5  # Illinois: keep the stale end from stalling the secant
            side = 1
        else:
            if side == -1:
                f0 *= 0.5
            side = -1
        c1, f1 = c, f
    return best


def interaction_curve(
    section: RcSection, axis: Literal["y", "z"], points: int = 120
) -> list[CurvePoint]:
    """Nominal (Pn, Mn) about local ``axis`` (bending that puts ``axis`` coordinates in play).

    ``axis="y"`` bends about local z (the fibres' y is the lever arm, moment M3
    in a frame), ``axis="z"`` about local y. Both signs of curvature are swept,
    from pure tension to pure compression.
    """
    column = 0 if axis == "y" else 1
    height = section.height(column)
    out = []
    for sign in (1.0, -1.0):
        depths = [float(c) for c in np.geomspace(1e-4 * height, 50.0 * height, points)]
        # A bar entering the stress block takes its concrete out at once: the curve
        # jumps there, so a sample sits on each side of it and no two samples of a
        # smooth stretch straddle one (:func:`design_moment_capacity` refines between).
        bars = section.top(column, sign) - sign * section.bars[:, column]
        for depth in sorted({float(d) for d in bars if d > 0.0}):
            c = depth / section.beta1
            depths += [c * (1.0 - 1e-9), c * (1.0 + 1e-9)]
        out += [nominal_point(section, axis, sign, float(c)) for c in sorted(depths)]
    # Pure tension.
    out.append(CurvePoint(pn=-section.fy * section.steel_area, mn=0.0, phi=0.9, eps_t=1.0))
    return out


#: Design curves already sorted, by (id of the curve, sign, φPn,max). Each entry
#: holds its curve, so the id cannot be reused while the entry is there.
_DESIGN_CURVES: dict[
    tuple[int, float, float], tuple[list[CurvePoint], list[tuple[float, float, float]]]
] = {}


def _design_curve(
    curve: list[CurvePoint], section: RcSection, sign: float
) -> list[tuple[float, float, float]]:
    """``(φPn, φMn, φ)`` of the points of ``sign``, sorted by φPn; computed once per curve."""
    cap = section.pn_max
    key = (id(curve), sign, cap)
    found = _DESIGN_CURVES.get(key)
    if found is not None and found[0] is curve:
        return found[1]
    points = sorted((p for p in curve if p.mn * sign >= 0.0), key=lambda p: p.phi * p.pn)
    design = [(p.phi * min(p.pn, cap / p.phi), p.phi * abs(p.mn), p.phi) for p in points]
    if len(_DESIGN_CURVES) >= 512:
        _DESIGN_CURVES.clear()
    _DESIGN_CURVES[key] = (curve, design)
    return design


#: The swept points of a curve sorted by (sign, depth), by id of the curve. Each
#: entry holds its curve, so the id cannot be reused while the entry is there.
_SWEEPS: dict[int, tuple[list[CurvePoint], list[CurvePoint]]] = {}


def _sweeps(curve: list[CurvePoint]) -> list[CurvePoint]:
    """The points of ``curve`` with a neutral-axis depth, by sweep and depth; sorted once."""
    found = _SWEEPS.get(id(curve))
    if found is not None and found[0] is curve:
        return found[1]
    sweeps = sorted(
        (p for p in curve if p.c is not None and p.sign != 0.0), key=lambda p: (p.sign, p.c)
    )
    if len(_SWEEPS) >= 512:
        _SWEEPS.clear()
    _SWEEPS[id(curve)] = (curve, sweeps)
    return sweeps


def point_at_axial_force(
    section: RcSection, axis: Literal["y", "z"], sign: float, pn: float
) -> CurvePoint:
    """The nominal point whose axial force is ``pn`` (bisection on ``c``)."""
    column = 0 if axis == "y" else 1
    height = section.height(column)
    low, high = 1e-6 * height, 50.0 * height
    for _ in range(200):
        mid = 0.5 * (low + high)
        if nominal_point(section, axis, sign, mid).pn < pn:
            low = mid
        else:
            high = mid
        if high - low <= 1e-12 * height:
            break
    return nominal_point(section, axis, sign, 0.5 * (low + high))


def design_moment_capacity(
    curve: list[CurvePoint], pu: float, section: RcSection, sign: float, *, fast: bool = False
) -> tuple[float, float]:
    """``(φMn, φ)`` at the factored axial force ``pu`` (compression positive), for
    moments of ``sign``. ``(0, φ)`` when ``pu`` is outside the curve.

    Between two sampled neutral-axis depths of one sweep the point is found by
    bisection (:func:`_refine`), so the capacity is the section's, not a chord's;
    points without a depth (given by hand) are interpolated linearly. ``fast``
    interpolates every point linearly (a screen: within a few percent, never the
    value reported; ``services.concrete_design`` checks again what it keeps).
    """
    best: tuple[float, float] = (0.0, section.phi_compression)
    sweeps = [] if fast else _sweeps(curve)
    if sweeps:
        for p1, p2 in itertools.pairwise(sweeps):
            if p1.sign != p2.sign:
                continue
            d1, d2 = _design_axial(p1, section), _design_axial(p2, section)
            if (d1 - pu) * (d2 - pu) > 0.0 or d1 == d2:
                continue
            point = _refine(
                section,
                p1,
                p2,
                lambda p: _design_axial(p, section),
                pu,
                lambda p: p.phi * abs(p.mn),
            )
            if point.mn * sign < 0.0:
                continue
            if point.phi * abs(point.mn) > best[0]:
                best = (point.phi * abs(point.mn), point.phi)
        # Below the shallowest depth sampled: towards pure tension, the moment to zero.
        tension = -section.fy * section.steel_area * 0.9
        firsts = {p.sign: p for p in reversed(sweeps)}  # the shallowest depth of each sweep
        for first in firsts.values():
            d1 = _design_axial(first, section)
            if tension <= pu < d1 and first.mn * sign >= 0.0 and d1 > tension:
                moment = first.phi * abs(first.mn) * (pu - tension) / (d1 - tension)
                if moment > best[0]:
                    best = (moment, first.phi)
        return best
    design = _design_curve(curve, section, sign)
    for (a1, m1, f1), (a2, m2, _f2) in itertools.pairwise(design):
        if (a1 - pu) * (a2 - pu) <= 0.0 and a1 != a2:
            t = (pu - a1) / (a2 - a1)
            moment = m1 + t * (m2 - m1)
            if moment > best[0]:
                best = (moment, f1)
    return best


def axial_capacity_at(
    curve: list[CurvePoint], eccentricity: float, section: RcSection, *, fast: bool = False
) -> float:
    """``φPn`` where the design curve meets the eccentricity ``e = M / P`` (compression side),
    found by bisection between the sampled depths that bracket it (``fast``: linearly
    between the sampled points, a screen as in :func:`design_moment_capacity`)."""

    def eccentricity_of(p: CurvePoint) -> float:
        axial = _design_axial(p, section)
        return p.phi * abs(p.mn) / axial if axial > 0.0 else math.inf

    sweeps = [] if fast else [p for p in _sweeps(curve) if p.pn > 0.0]
    if sweeps:
        found = 0.0
        for p1, p2 in itertools.pairwise(sweeps):
            if p1.sign != p2.sign:
                continue
            e1, e2 = eccentricity_of(p1), eccentricity_of(p2)
            if not (math.isfinite(e1) and math.isfinite(e2)):
                continue
            if (e1 - eccentricity) * (e2 - eccentricity) > 0.0 or e1 == e2:
                continue
            point = _refine(
                section, p1, p2, eccentricity_of, eccentricity, lambda p: _design_axial(p, section)
            )
            found = max(found, _design_axial(point, section))
        if found == 0.0:
            # Inside the smallest eccentricity sampled (a moment that is round-off
            # next to the axial force): the capped plateau, φPn,max, not zero.
            inner = [p for p in sweeps if math.isfinite(eccentricity_of(p))]
            if inner:
                deepest = min(inner, key=eccentricity_of)
                if eccentricity <= eccentricity_of(deepest):
                    found = _design_axial(deepest, section)
        return found
    best = 0.0
    cap = section.pn_max
    design = [(p.phi * min(p.pn, cap / p.phi), p.phi * abs(p.mn)) for p in curve if p.pn > 0.0]
    design.sort(key=lambda pm: pm[1] / pm[0] if pm[0] > 0 else math.inf)
    if design and design[0][0] > 0.0 and eccentricity <= design[0][1] / design[0][0]:
        # Inside the smallest eccentricity of the sweep (a moment that is round-off
        # next to the axial force): the capped plateau, φPn,max, not zero.
        return design[0][0]
    for (a1, m1), (a2, m2) in itertools.pairwise(design):
        e1, e2 = m1 / a1, m2 / a2
        if (e1 - eccentricity) * (e2 - eccentricity) <= 0.0 and e1 != e2:
            t = (eccentricity - e1) / (e2 - e1)
            best = max(best, a1 + t * (a2 - a1))
    return best


@dataclass
class Check:
    name: str
    ratio: float
    clause: str
    detail: str = ""


@dataclass
class RcMemberCheck:
    """Every limit state at one station."""

    checks: list[Check] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def governing(self) -> Check | None:
        return max(self.checks, key=lambda c: c.ratio, default=None)


@dataclass(frozen=True)
class ShearReinforcement:
    av: float
    """Area of the legs of one stirrup set crossing the shear plane."""
    spacing: float
    fyt: float


def section_depths(section: RcSection, axis: Literal["y", "z"], sign: float) -> tuple[float, float]:
    """``(h, d)`` in the bending direction: overall depth and depth of the extreme bar."""
    column = 0 if axis == "y" else 1
    top = section.top(column, sign)
    h = section.height(column)
    depth_s = top - sign * section.bars[:, column]
    return h, float(depth_s.max()) if depth_s.size else h


def minimum_shear_steel(section: RcSection, bw: float, fyt: float) -> float:
    """``Av,min / s = max(0.062 √f'c, 0.35) bw / fyt`` (9.6.3.4, 10.6.2.2)."""
    sqrt_fc_mpa = math.sqrt(section.fc / section.mpa)
    return max(0.062 * sqrt_fc_mpa, 0.35) * section.mpa * bw / fyt


def concrete_shear(
    section: RcSection,
    axis: Literal["y", "z"],
    pu: float,
    shear: ShearReinforcement | None,
    lam: float = 1.0,
) -> float:
    """``Vc`` of Table 22.5.5.1 (nonprestressed), compression ``pu`` positive.

    With ``Av ≥ Av,min`` equation (a), ``(0.17 λ √f'c + Nu / 6Ag) bw d``; with
    less (no stirrups included) equation (c),
    ``(0.66 λ λs ρw^(1/3) √f'c + Nu / 6Ag) bw d`` with the size effect
    ``λs = √(2 / (1 + 0.004 d)) ≤ 1`` (d in mm, 22.5.5.1.3) and ``ρw = As / bw d``
    of the bars in the tension half; ``Nu / 6Ag ≤ 0.05 f'c`` (22.5.5.1.2). Not
    below zero, not above ``0.42 λ √f'c bw d`` (22.5.5.1.1).
    """
    ag = section.gross_area
    h, d = section_depths(section, axis, 1.0)
    bw = ag / h
    sqrt_fc = math.sqrt(section.fc / section.mpa) * section.mpa
    nu_term = min(pu / (6.0 * ag), 0.05 * section.fc)  # 22.5.5.1.2
    enough = (
        shear is not None
        and shear.spacing > 0.0
        and shear.av / shear.spacing >= minimum_shear_steel(section, bw, shear.fyt)
    )
    if enough:
        vc = (0.17 * lam * sqrt_fc + nu_term) * bw * d
    else:
        column = 0 if axis == "y" else 1
        top = section.top(column, 1.0)
        depth_s = top - section.bars[:, column]
        rho_w = float(section.bars[depth_s > h / 2.0, 2].sum()) / (bw * d)
        # Without Av,min, √f'c ≤ 8.3 MPa (22.5.3.1; 22.5.3.2 lifts it only with Av,min).
        sqrt_fc = min(sqrt_fc, 8.3 * section.mpa)
        d_mm = d / section.mm
        lam_s = min(1.0, math.sqrt(2.0 / (1.0 + 0.004 * d_mm)))
        vc = (0.66 * lam * lam_s * rho_w ** (1.0 / 3.0) * sqrt_fc + nu_term) * bw * d
    return min(max(0.0, vc), 0.42 * lam * sqrt_fc * bw * d)


def check_station(
    section: RcSection,
    curves: dict[str, list[CurvePoint]],
    *,
    pu: float,
    m3: float,
    m2: float,
    v2: float,
    v3: float,
    t: float,
    shear: ShearReinforcement | None,
    lam: float = 1.0,
    fast: bool = False,
) -> RcMemberCheck:
    """ACI 318-19 checks of one station; forces factored, compression ``pu`` positive.

    ``m3`` bends about local z (curve ``"y"``), ``m2`` about local y (curve ``"z"``).
    ``fast`` reads the curves linearly between their points (a screen, see
    :func:`design_moment_capacity`).
    """
    out = RcMemberCheck()
    ag = section.gross_area
    sqrt_fc = math.sqrt(section.fc / section.mpa) * section.mpa
    if pu > 0.0:
        out.checks.append(
            Check("Axial compression", pu / section.pn_max, "22.4.2.1", "Pu / φPn,max")
        )
    elif pu < 0.0:
        tension = 0.9 * section.fy * section.steel_area
        out.checks.append(Check("Axial tension", -pu / tension, "22.4.3", "Tu / φ fy Ast"))
    capacities: dict[str, float] = {}
    for name, moment, key in (("M3", m3, "y"), ("M2", m2, "z")):
        if abs(moment) <= 0.0:
            continue
        capacity, _phi = design_moment_capacity(
            curves[key], pu, section, math.copysign(1.0, moment), fast=fast
        )
        capacities[name] = capacity
        ratio = abs(moment) / capacity if capacity > 0.0 else math.inf
        out.checks.append(
            Check(f"Flexure {name} with axial force", ratio, "22.4, 21.2", "Mu / φMn at Pu")
        )
    if len(capacities) == 2:
        if pu >= 0.1 * section.fc * ag:
            # Bresler's reciprocal load: 1/φPni = 1/φPnx + 1/φPny - 1/φP0.
            p_x = axial_capacity_at(curves["y"], abs(m3) / pu, section, fast=fast)
            p_y = axial_capacity_at(curves["z"], abs(m2) / pu, section, fast=fast)
            p_0 = section.phi_compression * section.p0
            inverse = 1.0 / p_x + 1.0 / p_y - 1.0 / p_0 if p_x > 0 and p_y > 0 else math.inf
            ratio = pu * inverse if math.isfinite(inverse) else math.inf
            out.checks.append(
                Check("Biaxial bending", ratio, "R22.4 (Bresler)", "Pu / φPni, reciprocal load")
            )
        else:
            ratio = abs(m3) / capacities["M3"] + abs(m2) / capacities["M2"]
            out.checks.append(
                Check("Biaxial bending", ratio, "R22.4", "Mux/φMnx + Muy/φMny (load contour)")
            )
    for name, v, axis in (("V2", v2, "y"), ("V3", v3, "z")):
        if abs(v) <= 0.0:
            continue
        h, d = section_depths(section, axis, 1.0)  # type: ignore[arg-type]
        bw = ag / h
        vc = concrete_shear(section, axis, pu, shear, lam)  # type: ignore[arg-type]
        vs = 0.0
        if shear is not None and shear.spacing > 0.0:
            fyt = min(shear.fyt, 420.0 * section.mpa)  # 22.5.3.3, Table 20.2.2.4(a)
            vs = min(shear.av * fyt * d / shear.spacing, 0.66 * sqrt_fc * bw * d)
        phi_vn = 0.75 * (vc + vs)
        out.checks.append(
            Check(f"Shear {name}", abs(v) / phi_vn if phi_vn > 0 else math.inf, "22.5", "Vu / φVn")
        )
    if abs(t) > 0.0:
        h_y, _ = section_depths(section, "y", 1.0)
        h_z, _ = section_depths(section, "z", 1.0)
        acp, pcp = ag, 2.0 * (h_y + h_z)
        sqrt_fc_t = min(sqrt_fc, 8.3 * section.mpa)  # 22.7.2.1
        # Table 22.7.4.1(a): an axial force Nu (compression positive) scales Tth.
        axial = math.sqrt(max(0.0, 1.0 + pu / (0.33 * ag * lam * sqrt_fc_t)))
        threshold = 0.75 * 0.083 * lam * sqrt_fc_t * acp**2 / pcp * axial
        ratio = abs(t) / threshold if threshold > 0.0 else math.inf
        out.checks.append(Check("Torsion threshold", ratio, "22.7.4.1", "Tu / φTth"))
        if ratio > 1.0:
            out.notes.append(
                "Torsion above the threshold: design the closed stirrups and longitudinal "
                "torsion steel (22.7), which this check does not do."
            )
    return out


def beam_checks(
    section: RcSection,
    axis: Literal["y", "z"],
    curve: list[CurvePoint] | None = None,
    demands: dict[float, float] | None = None,
) -> list[Check]:
    """Minimum flexural steel (9.6.1.2) and the tension-controlled limit (9.3.3.1).

    Each sense of bending with bars in its tension half: ``As,min`` against those
    bars, and ``εt`` at the nominal flexural strength with no axial force (the
    neutral axis found by bisection, not read off the sampled curve).

    With ``demands`` (the largest moment of each sense, by its sign) and the
    section's ``curve`` the minimum applies only to a face the beam puts in
    tension, and not where φMn is at least 4/3 of that moment (9.6.1.3).
    """
    out: list[Check] = []
    sqrt_fc_mpa = math.sqrt(section.fc / section.mpa)
    fy_mpa = section.fy / section.mpa
    strains: list[float] = []
    for sign in (1.0, -1.0):
        if demands is not None and curve is not None:
            mu = demands.get(sign, 0.0)
            if mu <= 0.0 or design_moment_capacity(curve, 0.0, section, sign)[0] >= 4 / 3 * mu:
                continue
        h, d = section_depths(section, axis, sign)
        bw = section.gross_area / h
        column = 0 if axis == "y" else 1
        top = section.top(column, sign)
        depth_s = top - sign * section.bars[:, column]
        tension_steel = float(section.bars[depth_s > h / 2.0, 2].sum())
        minimum = max(0.25 * sqrt_fc_mpa / fy_mpa, 1.4 / fy_mpa) * bw * d
        if tension_steel > 0.0:
            out.append(
                Check(
                    "Minimum flexural steel" + (" (+)" if sign > 0 else " (-)"),
                    minimum / tension_steel,
                    "9.6.1.2",
                    "As,min / As",
                )
            )
            strains.append(point_at_axial_force(section, axis, sign, 0.0).eps_t)
    if strains:
        out.append(
            Check(
                "Net tensile strain εt ≥ 0.004",
                0.004 / max(min(strains), 1e-9),
                "9.3.3.1",
                "0.004 / εt",
            )
        )
    return out


def column_checks(section: RcSection) -> list[Check]:
    """Longitudinal steel of a column, ``0.01 Ag ≤ Ast ≤ 0.08 Ag`` (10.6.1.1)."""
    ag, ast = section.gross_area, section.steel_area
    return [
        Check("Minimum longitudinal steel", 0.01 * ag / ast, "10.6.1.1", "0.01 Ag / Ast"),
        Check("Maximum longitudinal steel", ast / (0.08 * ag), "10.6.1.1", "Ast / 0.08 Ag"),
    ]
