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
* **Shear** (22.5): ``Vc = (0.17 λ √f'c + Nu / (6 Ag)) bw d`` (22.5.5.1, with
  Av ≥ Av,min), ``Vs = Av fyt d / s``, ``Vs ≤ 0.66 √f'c bw d`` (22.5.1.2),
  ``φ = 0.75``. ``bw`` is the web of a T or an L; a circle takes ``bw = D`` and
  ``d = 0.8 D`` (22.5.2.2) under the resultant of both shears.
* **Torsion** (22.7) above the threshold ``φ 0.083 λ √f'c Acp² / pcp``: the size of
  the section, the closed stirrups with the shear and the longitudinal steel with
  the bending (:mod:`core.design.aci318_torsion`), when the outline is known.
* **Beams** (Pu < 0.1 f'c Ag): ``As,min = max(0.25 √f'c / fy, 1.4 / fy) bw d``
  (9.6.1.2) and ``εt ≥ 0.004`` (9.3.3.1).

``mpa`` is the size of one MPa in the stresses' unit: the √f'c expressions are
written in MPa. No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

import numpy as np

from opensees_studio.core.design import aci318_torsion as torsion
from opensees_studio.core.design.rc_shapes import CircGeometry, RcGeometry, RectGeometry

EPS_CU = 0.003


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
    limit_phi: bool = False
    """Whether φ is also held to the line of ACI 318-25 21.2.2.3 (:func:`phi_ceiling`)."""

    @property
    def gross_area(self) -> float:
        """``Ag``: the concrete fibres, which (as in OpenSees) also cover the bars."""
        return float(self.concrete[:, 2].sum())

    @property
    def steel_area(self) -> float:
        return float(self.bars[:, 2].sum())

    @property
    def beta1(self) -> float:
        """β1 of ACI 318-19 22.2.2.4.3."""
        fc = self.fc / self.mpa
        return float(min(0.85, max(0.65, 0.85 - 0.05 * (fc - 28.0) / 7.0)))

    @property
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


def phi_ceiling(section: RcSection, pn: np.ndarray, pn_balanced: float) -> np.ndarray:
    """The most φ may be at each axial force ``pn`` (ACI 318-25 21.2.2.3).

    From ``0.1 f'c Ag`` to ``Pn,bal`` a line from 0.90 to the φ of compression-controlled
    sections; the limit does not act when ``Pn,bal`` is below ``0.1 f'c Ag``.
    """
    start = 0.1 * section.fc * section.gross_area
    if not section.limit_phi or pn_balanced <= start:
        return np.full(len(pn), 0.90)
    line = np.interp(pn, [start, pn_balanced], [0.90, section.phi_compression])
    return np.where(pn <= pn_balanced, line, 0.90)


def balanced_depth(section: RcSection, depth_s: np.ndarray) -> float:
    """The neutral axis that yields the extreme tension bar as the concrete crushes."""
    return EPS_CU / (EPS_CU + section.fy / section.es) * float(depth_s.max())


@dataclass(frozen=True)
class CurvePoint:
    """One neutral-axis depth: nominal forces and the strength reduction."""

    pn: float
    """Axial force, compression positive."""
    mn: float
    """Moment about the section centroid, positive for compression on the +side."""
    phi: float
    eps_t: float


def interaction_curve(
    section: RcSection, axis: Literal["y", "z"], points: int = 120
) -> list[CurvePoint]:
    """Nominal (Pn, Mn) about local ``axis`` (bending that puts ``axis`` coordinates in play).

    ``axis="y"`` bends about local z (the fibres' y is the lever arm, moment M3
    in a frame), ``axis="z"`` about local y. Both signs of curvature are swept,
    from pure tension to pure compression.
    """
    column = 0 if axis == "y" else 1
    conc = section.concrete
    bars = section.bars
    area = section.gross_area
    centroid = float((conc[:, column] * conc[:, 2]).sum()) / area
    out: list[CurvePoint] = []
    for sign in (1.0, -1.0):
        # Distance of each fibre from the compressed face, along the bending direction.
        top = conc[:, column].max() if sign > 0 else -conc[:, column].min()
        depth_c = top - sign * conc[:, column]
        depth_s = top - sign * bars[:, column]
        height = float(depth_c.max())
        path: list[CurvePoint] = []
        depths = np.geomspace(1e-4 * height, 50.0 * height, points)
        if section.limit_phi and len(bars):
            depths = np.append(depths, balanced_depth(section, depth_s))
        for c in depths:
            a = section.beta1 * c
            concrete_force = 0.85 * section.fc * conc[:, 2] * (depth_c <= a)
            strain = EPS_CU * (c - depth_s) / c
            stress = np.clip(strain * section.es, -section.fy, section.fy)
            # Displaced concrete: a bar in the compression block replaces concrete.
            displaced = 0.85 * section.fc * bars[:, 2] * (depth_s <= a)
            steel_force = stress * bars[:, 2] - displaced
            pn = float(concrete_force.sum() + steel_force.sum())
            arm_c = sign * (conc[:, column] - centroid)
            arm_s = sign * (bars[:, column] - centroid)
            mn = sign * float((concrete_force * arm_c).sum() + (steel_force * arm_s).sum())
            eps_t = float(-strain.min()) if strain.size else 0.0
            path.append(CurvePoint(pn=pn, mn=mn, phi=section.phi(eps_t), eps_t=eps_t))
        if section.limit_phi and len(bars):
            most = phi_ceiling(section, np.array([p.pn for p in path]), path.pop().pn)
            path = [
                replace(p, phi=min(p.phi, float(m))) for p, m in zip(path, most[:-1], strict=True)
            ]
        out += path
    # Pure tension.
    out.append(CurvePoint(pn=-section.fy * section.steel_area, mn=0.0, phi=0.9, eps_t=1.0))
    return out


def curve_paths(curve: Sequence[CurvePoint]) -> tuple[list[CurvePoint], list[CurvePoint]]:
    """The two senses of curvature of :func:`interaction_curve`, each from pure tension.

    To interpolate, walk a path and never sort the curve: with more steel in one face, or
    a flange, both senses give moments of the same sign at the same axial force, and sorting
    would join a point of one sense to a point of the other, well inside the curve.
    """
    half = (len(curve) - 1) // 2
    return [curve[-1], *curve[:half]], [curve[-1], *curve[half:-1]]


#: Design curves as segments, by (id of the curve, φPn,max). Each entry holds its
#: curve, so the id cannot be reused while the entry is there.
_DESIGN_CURVES: dict[tuple[int, float], tuple[list[CurvePoint], np.ndarray]] = {}


def _design_curve(curve: list[CurvePoint], section: RcSection) -> np.ndarray:
    """The segments ``(φPn, φMn, next φPn, next φMn, φ)`` of :func:`curve_paths`."""
    cap = section.pn_max
    key = (id(curve), cap)
    found = _DESIGN_CURVES.get(key)
    if found is not None and found[0] is curve:
        return found[1]
    segments = []
    for path in curve_paths(curve):
        phi = np.array([p.phi for p in path])
        axial = np.minimum(phi * np.array([p.pn for p in path]), cap)
        moment = phi * np.array([p.mn for p in path])
        segments.append(np.column_stack((axial[:-1], moment[:-1], axial[1:], moment[1:], phi[:-1])))
    design: np.ndarray = np.vstack(segments)
    design = np.compress(design[:, 0] != design[:, 2], design, axis=0)
    if len(_DESIGN_CURVES) >= 512:
        _DESIGN_CURVES.clear()
    _DESIGN_CURVES[key] = (curve, design)
    return design


def design_moment_capacity(
    curve: list[CurvePoint], pu: float, section: RcSection, sign: float
) -> tuple[float, float]:
    """``(φMn, φ)`` at the factored axial force ``pu`` (compression positive), for
    moments of ``sign``. ``(0, φ)`` when ``pu`` is outside the curve."""
    p1, m1, p2, m2, phi = _design_curve(curve, section).T
    crossed = (p1 - pu) * (p2 - pu) <= 0.0
    if not crossed.any():
        return 0.0, section.phi_compression
    p1, m1 = p1[crossed], m1[crossed]
    moments = sign * (m1 + (pu - p1) / (p2[crossed] - p1) * (m2[crossed] - m1))
    best = int(np.argmax(moments))
    if moments[best] <= 0.0:
        return 0.0, section.phi_compression
    return float(moments[best]), float(phi[crossed][best])


def axial_capacity_at(curve: list[CurvePoint], eccentricity: float, section: RcSection) -> float:
    """``φPn`` where the design curve meets the eccentricity ``e = M / P`` (compression side)."""
    best = 0.0
    cap = section.pn_max
    design = [(p.phi * min(p.pn, cap / p.phi), p.phi * abs(p.mn)) for p in curve if p.pn > 0.0]
    design.sort(key=lambda pm: pm[1] / pm[0] if pm[0] > 0 else math.inf)
    if design and design[0][0] > 0.0 and eccentricity <= design[0][1] / design[0][0]:
        # Inside the smallest eccentricity of the sweep (a moment that is round-off
        # next to the axial force): the capped plateau, φPn,max, not zero.
        return design[0][0]
    for (p1, m1), (p2, m2) in itertools.pairwise(design):
        e1, e2 = m1 / p1, m2 / p2
        if (e1 - eccentricity) * (e2 - eccentricity) <= 0.0 and e1 != e2:
            t = (eccentricity - e1) / (e2 - e1)
            best = max(best, p1 + t * (p2 - p1))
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
    legs: int = 2
    """Legs that ``av`` counts."""
    av_z: float | None = None
    """Area crossing the shear along local z, when it is not ``av``."""

    @property
    def leg_area(self) -> float:
        return self.av / self.legs

    @property
    def tie_diameter(self) -> float:
        return math.sqrt(4.0 * self.leg_area / math.pi)

    def area(self, axis: Literal["y", "z"]) -> float:
        return self.av if axis == "y" or self.av_z is None else self.av_z


def section_depths(section: RcSection, axis: Literal["y", "z"], sign: float) -> tuple[float, float]:
    """``(h, d)`` in the bending direction: overall depth and depth of the extreme bar."""
    column = 0 if axis == "y" else 1
    conc = section.concrete
    top = conc[:, column].max() if sign > 0 else -conc[:, column].min()
    depth_c = top - sign * conc[:, column]
    depth_s = top - sign * section.bars[:, column]
    return float(depth_c.max()), float(depth_s.max()) if depth_s.size else float(depth_c.max())


@dataclass(frozen=True)
class ShearPlane:
    """One direction of shear: the force, its web and what concrete and stirrups give."""

    name: str
    vu: float
    bw: float
    d: float
    vc: float
    vs: float
    legs: int

    @property
    def ratio(self) -> float:
        phi_vn = 0.75 * (self.vc + self.vs)
        return abs(self.vu) / phi_vn if phi_vn > 0.0 else math.inf


def _depth(section: RcSection, geometry: RectGeometry, axis: Literal["y", "z"]) -> float:
    """``d``: to the extreme bar from the farther of the two faces."""
    column, centre, size = (
        (0, geometry.yc, geometry.h) if axis == "y" else (1, geometry.zc, geometry.b)
    )
    if not section.bars.size:
        return size - geometry.cover
    return size / 2.0 + float(np.abs(section.bars[:, column] - centre).max())


def shear_planes(
    section: RcSection,
    v2: float,
    v3: float,
    pu: float,
    shear: ShearReinforcement | None,
    lam: float,
    geometry: RcGeometry | None,
) -> list[ShearPlane]:
    """Shear along local y and along local z, or their resultant in a circle."""
    ag = section.gross_area
    sqrt_fc = math.sqrt(section.fc / section.mpa) * section.mpa
    planes: list[tuple[str, float, float, float, Literal["y", "z"]]] = []
    if isinstance(geometry, CircGeometry):
        diameter = geometry.diameter
        planes.append(("Shear (resultant)", math.hypot(v2, v3), diameter, 0.8 * diameter, "y"))
    else:
        both: tuple[tuple[str, float, Literal["y", "z"]], ...] = (
            ("Shear V2", v2, "y"),
            ("Shear V3", v3, "z"),
        )
        for name, v, axis in both:
            if geometry is None:
                h, d = section_depths(section, axis, 1.0)
                bw = ag / h
            else:
                d = _depth(section, geometry, axis)
                bw = geometry.b if axis == "y" else geometry.h
            planes.append((name, v, bw, d, axis))
    out = []
    for name, v, bw, d, axis in planes:
        vc = max(0.0, (0.17 * lam * sqrt_fc + pu / (6.0 * ag)) * bw * d)
        vc = min(vc, 0.42 * lam * sqrt_fc * bw * d)
        vs, legs = 0.0, 2
        if shear is not None and shear.spacing > 0.0:
            av = shear.area(axis)
            vs = min(av * shear.fyt * d / shear.spacing, 0.66 * sqrt_fc * bw * d)
            legs = max(1, round(av / shear.leg_area))
        out.append(ShearPlane(name, abs(v), bw, d, vc, vs, legs))
    return out


def tension_half(section: RcSection, sign: float) -> float:
    """Bar area in the half of the depth that a moment of ``sign`` stretches."""
    y = section.concrete[:, 0]
    centre = (float(y.max()) + float(y.min())) / 2.0
    tolerance = 1e-6 * float(y.max() - y.min())
    side = -sign * (section.bars[:, 0] - centre)
    share = np.where(side > tolerance, 1.0, np.where(side < -tolerance, 0.0, 0.5))
    return float((section.bars[:, 2] * share).sum())


def torsion_longitudinal_ratio(
    section: RcSection,
    steel: torsion.TorsionSteel,
    *,
    flexure: float,
    m3: float,
    d: float,
    beam: bool,
) -> float:
    """The longitudinal steel with ``Al`` on top of what bending uses (9.5.4.3).

    A beam: each half of the depth takes ``Al / 2`` (R22.7.6.1); the tension half
    adds it to the share ``flexure`` that bending uses, the compression half may
    subtract ``Mu / (0.9 d fy)`` down to the minimum (9.5.4.5). A column: ``Al``
    over all its bars, on top of ``flexure``.
    """
    if not beam:
        return flexure + steel.al / section.steel_area if section.steel_area else math.inf
    sign = -1.0 if m3 < 0.0 else 1.0
    tension, compression = tension_half(section, sign), tension_half(section, -sign)
    relief = abs(m3) / (0.9 * d * min(section.fy, 420.0 * section.mpa))
    other = max(steel.al / 2.0 - relief, steel.al_min / 2.0)
    return max(
        flexure + steel.al / 2.0 / tension if tension > 0.0 else math.inf,
        other / compression if compression > 0.0 else math.inf,
    )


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
    geometry: RcGeometry | None = None,
    compatibility: bool = False,
    mm: float | None = None,
) -> RcMemberCheck:
    """ACI 318-19 checks of one station; forces factored, compression ``pu`` positive.

    ``m3`` bends about local z (curve ``"y"``), ``m2`` about local y (curve ``"z"``).
    ``geometry`` is the outline of the section: with it (and ``mm``, one millimetre)
    the web of a T, a circle and torsion are designed for; without it ``bw`` is the
    area over the depth and torsion is only compared with its threshold.
    ``compatibility`` allows the torsion to drop to ``φ Tcr`` (22.7.3.2).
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
    if isinstance(geometry, CircGeometry):
        _circle_flexure(out, section, curves, pu, math.hypot(m3, m2))
    else:
        _flexure(out, section, curves, pu, m3, m2)
    flexure = max((c.ratio for c in out.checks), default=0.0)
    planes = shear_planes(section, v2, v3, pu, shear, lam, geometry)
    out.checks += [
        Check(plane.name, plane.ratio, "22.5", "Vu / φVn") for plane in planes if plane.vu > 0.0
    ]
    if abs(t) <= 0.0:
        return out
    if geometry is None or mm is None:
        h_y, _ = section_depths(section, "y", 1.0)
        h_z, _ = section_depths(section, "z", 1.0)
        acp, pcp = ag, 2.0 * (h_y + h_z)
        threshold = 0.75 * 0.083 * lam * sqrt_fc * acp**2 / pcp
        ratio = abs(t) / threshold
        out.checks.append(Check("Torsion threshold", ratio, "22.7.4.1", "Tu / φTth"))
        if ratio > 1.0:
            out.notes.append(
                "Torsion above the threshold, not designed: the section is not a rectangle, "
                "a T, an L or a circle."
            )
        return out
    tu = torsion.design_torsion(
        t, geometry, section.fc, section.mpa, lam=lam, nu=pu, compatibility=compatibility
    )
    if tu > 0.0:
        beam = isinstance(geometry, RectGeometry) and pu < 0.1 * section.fc * ag
        _torsion(out, section, geometry, tu, planes, shear, flexure, m3, beam, mm)
    return out


def _torsion(
    out: RcMemberCheck,
    section: RcSection,
    geometry: RcGeometry,
    tu: float,
    planes: list[ShearPlane],
    shear: ShearReinforcement | None,
    flexure: float,
    m3: float,
    beam: bool,
    mm: float,
) -> None:
    """The four checks of a station whose torsion is over the threshold."""
    if shear is None or shear.spacing <= 0.0:
        out.checks.append(Check("Torsion: closed stirrups", math.inf, "9.6.4.1", "none given"))
        return
    steel = torsion.torsion_steel(
        tu,
        geometry,
        tie=shear.tie_diameter,
        fc=section.fc,
        fy=section.fy,
        fyt=shear.fyt,
        mpa=section.mpa,
        mm=mm,
    )
    size = max(
        torsion.section_ratio(p.vu, p.vc, p.bw, p.d, steel, section.fc, section.mpa) for p in planes
    )
    legs = max(
        torsion.stirrup_ratio(
            p.vu, p.vc, p.d, shear.fyt, p.legs, steel, shear.leg_area / shear.spacing
        )
        for p in planes
    )
    bars = torsion_longitudinal_ratio(
        section, steel, flexure=flexure, m3=m3, d=planes[0].d, beam=beam
    )
    out.checks += [
        Check("Shear and torsion: section size", size, "22.7.7.1", "stress / φ(Vc/bwd + 0.66√f'c)"),
        Check("Shear and torsion: stirrups", legs, "22.7.6.1", "(Av/n + At) / s over one leg / s"),
        Check("Torsion: longitudinal steel", bars, "9.5.4.3", "bending share + Al / As"),
        Check(
            "Torsion: stirrup spacing",
            shear.spacing / steel.spacing_limit,
            "9.7.6.3.3",
            "s / min(ph/8, 300 mm)",
        ),
    ]


def _circle_flexure(
    out: RcMemberCheck,
    section: RcSection,
    curves: dict[str, list[CurvePoint]],
    pu: float,
    moment: float,
) -> None:
    """A circle bends about the axis of the resultant moment: one check, no biaxial rule."""
    if moment <= 0.0:
        return
    capacity = min(
        design_moment_capacity(curves[key], pu, section, sign)[0]
        for key in ("y", "z")
        for sign in (1.0, -1.0)
    )
    ratio = moment / capacity if capacity > 0.0 else math.inf
    out.checks.append(
        Check("Flexure (resultant) with axial force", ratio, "22.4, 21.2", "Mu / φMn at Pu")
    )


def _flexure(
    out: RcMemberCheck,
    section: RcSection,
    curves: dict[str, list[CurvePoint]],
    pu: float,
    m3: float,
    m2: float,
) -> None:
    """Bending about each axis with the axial force, and both together."""
    ag = section.gross_area
    capacities: dict[str, float] = {}
    for name, moment, key in (("M3", m3, "y"), ("M2", m2, "z")):
        if abs(moment) <= 0.0:
            continue
        capacity, _phi = design_moment_capacity(
            curves[key], pu, section, math.copysign(1.0, moment)
        )
        capacities[name] = capacity
        ratio = abs(moment) / capacity if capacity > 0.0 else math.inf
        out.checks.append(
            Check(f"Flexure {name} with axial force", ratio, "22.4, 21.2", "Mu / φMn at Pu")
        )
    if len(capacities) == 2:
        if pu >= 0.1 * section.fc * ag:
            # Bresler's reciprocal load: 1/φPni = 1/φPnx + 1/φPny - 1/φP0.
            p_x = axial_capacity_at(curves["y"], abs(m3) / pu, section)
            p_y = axial_capacity_at(curves["z"], abs(m2) / pu, section)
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


def beam_checks(
    section: RcSection,
    axis: Literal["y", "z"],
    curve: list[CurvePoint],
    demands: dict[float, float] | None = None,
    geometry: RcGeometry | None = None,
) -> list[Check]:
    """Minimum flexural steel (9.6.1.2) and the tension-controlled limit (9.3.3.1).

    With ``demands`` (the largest moment of each sense, by its sign) the minimum
    applies only to a face the beam puts in tension, and not where φMn is at
    least 4/3 of that moment (9.6.1.3). ``bw`` is the web's with a ``geometry``.
    """
    out: list[Check] = []
    sqrt_fc_mpa = math.sqrt(section.fc / section.mpa)
    fy_mpa = section.fy / section.mpa
    for sign in (1.0, -1.0):
        if demands is not None:
            mu = demands.get(sign, 0.0)
            if mu <= 0.0 or design_moment_capacity(curve, 0.0, section, sign)[0] >= 4 / 3 * mu:
                continue
        h, d = section_depths(section, axis, sign)
        bw = section.gross_area / h
        if isinstance(geometry, RectGeometry):
            bw = geometry.b if axis == "y" else geometry.h
        column = 0 if axis == "y" else 1
        top = section.concrete[:, column].max() if sign > 0 else -section.concrete[:, column].min()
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
    pure = [p for p in curve if abs(p.pn) < 0.01 * section.p0 and p.mn != 0.0]
    if pure:
        worst = min(pure, key=lambda p: p.eps_t)
        out.append(
            Check(
                "Net tensile strain εt ≥ 0.004",
                0.004 / max(worst.eps_t, 1e-9),
                "9.3.3.1",
                "0.004 / εt",
            )
        )
    return out
