"""ACI 318-19 18.10: special structural walls.

What ACI 318-25 changes is in :mod:`core.design.aci318_25_walls`.

The checks of one wall (:mod:`core.design.wall_model`) beyond the P-M strength
of 22.4, which :func:`core.design.aci318.interaction_curve` computes on the
wall's fibres. Every function works in the project's units, with ``mpa`` (one
MPa) and ``mm`` (one millimetre) in them; the equations are the SI ones of the
code.

- 18.10.2.1: ρl and ρt ≥ 0.0025 (ρt may drop to 11.6.1 where Vu ≤ 0.083λ√f'c
  Acv), spacing ≤ 450 mm; 18.10.2.2: two curtains where Vu > 0.17λ√f'c Acv or
  hw/lw ≥ 2; 18.10.4.3: ρl ≥ ρt where hw/lw ≤ 2; 18.10.2.4: within 0.15 lw of
  each end, over the thickness, ρ ≥ 0.5√f'c / fy (hw/lw ≥ 2).
- 18.10.3.1: Ve = Ωv ωv Vu ≤ 3 Vu; Ωv = max(Mpr/Mu, 1.5) where hwcs/lw > 1.5
  (Table 18.10.3.1.2), ωv = 0.9 + ns/10 (ns ≤ 6) or 1.3 + ns/30 ≤ 1.8 where
  hwcs/lw ≥ 2 (18.10.3.1.3), ns not less than 0.007 hwcs with hwcs in inches.
- 18.10.4: Vn = (αc λ√f'c + ρt fyt) Acv, αc from 0.25 (hw/lw ≤ 1.5) to 0.17
  (≥ 2.0); Vn ≤ 0.66√f'c Acv (18.10.4.4); φ = 0.75 (18.10.4.6 for a wall
  designed by 18.10.6.2, otherwise 0.60 of 21.2.4.1 where Vn is below the
  shear that develops Mn).
- 18.10.6.2: special boundary elements where 1.5 δu / hwcs ≥ lw / (600 c),
  δu/hwcs ≥ 0.005; then b ≥ √(0.025 c lw) or δc/hwcs ≥ 1.5 δu/hwcs with
  δc/hwcs = (4 - (lw/b)(c/b)/50 - Ve/(0.66√f'c Acv)) / 100 ≥ 0.015.
- 18.10.6.3: otherwise where the extreme fibre stress exceeds 0.2 f'c.
- 18.10.6.4: length max(c - 0.1lw, c/2); Ash/(s bc) ≥ max(0.3 (Ag/Ach - 1),
  0.09) f'c/fyt (Table 18.10.6.4(g)); hoop spacing ≤ b/3 and 18.7.5.3.
- 18.10.6.5: no special boundary element but end ρ > 2.8/fy: ties at the
  spacing of Table 18.10.6.5(b).
- 22.9: sliding at the base, Vn = μ (Avf fy + Nu), μ = 1.0λ (roughened joint),
  at most min(0.2 f'c, 3.3 + 0.08 f'c, 11 MPa) Ac (22.9.4.4).

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from opensees_studio.core.design.aci318 import EPS_CU, RcSection
from opensees_studio.core.design.wall_model import WallSection
from opensees_studio.core.design.wall_shape import FlangePart, WallShape, leg_fibres
from opensees_studio.core.sections.concrete import bar_size
from opensees_studio.core.units import UnitSystem, length_scale

#: Concrete strips along the length of the wall in its fibre section.
STRIPS = 300
#: Fibres across the thickness of a wall with flanges, which bends about both axes.
LAYERS = 24


@dataclass(frozen=True)
class WallBars:
    """Where the vertical bars of a wall section are: ``(y, z, area)`` rows.

    ``y`` runs along the length from -lw/2 to lw/2, ``z`` across the thickness.
    """

    ends: np.ndarray
    web: np.ndarray
    web_spacing: float
    """The spacing of the web bars of one curtain as laid out."""

    @property
    def all(self) -> np.ndarray:
        return np.vstack([self.ends, self.web]) if self.web.size else self.ends


def _rows(ys: Sequence[float], zs: Sequence[float], area: float) -> np.ndarray:
    rows = [(y, z, area) for y in ys for z in zs]
    return np.asarray(rows, dtype=float).reshape(-1, 3)


def wall_bars(spec: WallSection, units: UnitSystem) -> WallBars:
    """The vertical bars of ``spec``, both ends alike."""
    half, inner = spec.length / 2.0, spec.thickness / 2.0 - spec.cover
    _d, end_area = bar_size(spec.boundary_bar, units)
    _d, web_area = bar_size(spec.web_bar, units)
    rows = []
    for line in spec.boundary_lines:
        across = [0.0] if line.bars == 1 else list(np.linspace(-inner, inner, line.bars))
        for y in (-half + line.distance, half - line.distance):
            rows.append(_rows([y], across, end_area))
    ends = np.vstack(rows) if rows else np.zeros((0, 3))
    lines = sorted(line.distance for line in spec.boundary_lines)
    curtains = [0.0] if spec.curtains == 1 else [-inner, inner]
    if lines:
        start, stop = -half + lines[-1], half - lines[-1]
        gap = stop - start
        count = (
            spec.web_count
            if spec.web_count is not None
            else max(0, math.ceil(gap / spec.web_spacing - 1e-9) - 1)
        )
        web_ys = list(np.linspace(start, stop, count + 2)[1:-1]) if count else []
        spacing = gap / (count + 1)
    else:
        start, stop = -half + spec.cover, half - spec.cover
        gap = stop - start
        count = (
            spec.web_count
            if spec.web_count is not None
            else math.ceil(gap / spec.web_spacing - 1e-9) + 1
        )
        count = max(count, 2)
        web_ys = list(np.linspace(start, stop, count))
        spacing = gap / (count - 1)
    return WallBars(ends=ends, web=_rows(web_ys, curtains, web_area), web_spacing=spacing)


def wall_section(
    spec: WallSection,
    *,
    fc: float,
    fy: float,
    es: float,
    units: UnitSystem,
    mpa: float,
    limit_phi: bool = False,
) -> RcSection:
    """The fibres of the wall: strips along the length (local ``y``) and its bars."""
    edges = np.linspace(-spec.length / 2.0, spec.length / 2.0, STRIPS + 1)
    centres = 0.5 * (edges[:-1] + edges[1:])
    area = np.diff(edges) * spec.thickness
    concrete = np.column_stack([centres, np.zeros_like(centres), area])
    bars = wall_bars(spec, units).all
    return RcSection(
        concrete=concrete, bars=bars, fc=fc, fy=fy, es=es, mpa=mpa, limit_phi=limit_phi
    )


def flanged_section(
    spec: WallSection,
    shape: WallShape,
    *,
    fc: float,
    fy: float,
    es: float,
    units: UnitSystem,
    mpa: float,
    limit_phi: bool = False,
) -> RcSection:
    """The fibres of a wall with flanges and its bars: the webs whole, as ``spec`` says
    (its length and thickness those of each web), and the effective flanges."""
    concrete, bars = [], []
    for web in shape.webs:
        size = {"length": web.length, "thickness": web.thickness}
        rows = wall_bars(spec.model_copy(update=size), units).all
        middle = web.at(web.length / 2.0)
        concrete.append(leg_fibres(web, STRIPS, LAYERS))
        bars.append(rows + np.array([*middle, 0.0]))
    for part in shape.parts:
        concrete.append(leg_fibres(part.leg, max(8, round(STRIPS / 4)), LAYERS))
        bars.append(_flange_bars(spec, part, units))
    return RcSection(
        concrete=np.vstack(concrete),
        bars=np.vstack(bars),
        fc=fc,
        fy=fy,
        es=es,
        mpa=mpa,
        limit_phi=limit_phi,
    )


def _flange_bars(spec: WallSection, part: FlangePart, units: UnitSystem) -> np.ndarray:
    """The end bars at the free ends (where asked for), web bars in the rest."""
    leg = part.leg
    inner = leg.thickness / 2.0 - spec.cover
    end_area, web_area = bar_size(spec.boundary_bar, units)[1], bar_size(spec.web_bar, units)[1]
    lines = spec.boundary_lines if spec.flange_end_bars else []
    lines = [line for line in lines if line.distance < leg.length]
    rows = []
    low, high = 0.0, leg.length
    for free, start in ((part.free_start, True), (part.free_end, False)):
        if not free or not lines:
            continue
        for line in lines:
            s = line.distance if start else leg.length - line.distance
            across = [0.0] if line.bars == 1 else list(np.linspace(-inner, inner, line.bars))
            rows += [(*leg.at(s, o), end_area) for o in across]
        if start:
            low = max(line.distance for line in lines)
        else:
            high = leg.length - max(line.distance for line in lines)
    count = math.ceil((high - low) / spec.web_spacing - 1e-9)
    curtains = [0.0] if spec.curtains == 1 else [-inner, inner]
    for k in range(max(count, 0)):
        s = low + (k + 0.5) * (high - low) / count
        rows += [(*leg.at(s, o), web_area) for o in curtains]
    return np.asarray(rows, dtype=float).reshape(-1, 3)


def web_ratios(spec: WallSection, units: UnitSystem) -> tuple[float, float]:
    """``(ρl, ρt)``: the distributed vertical and horizontal web ratios."""
    bars = wall_bars(spec, units)
    _d, web_area = bar_size(spec.web_bar, units)
    _d, h_area = bar_size(spec.horizontal_bar, units)
    rho_l = spec.curtains * web_area / (spec.thickness * bars.web_spacing)
    rho_t = spec.curtains * h_area / (spec.thickness * spec.horizontal_spacing)
    return rho_l, rho_t


def end_ratio(spec: WallSection, units: UnitSystem, length: float) -> float:
    """Ratio of the vertical bars within ``length`` of one end, over the thickness."""
    bars = wall_bars(spec, units).all
    near = bars[bars[:, 0] <= -spec.length / 2.0 + length + 1e-9]
    return float(near[:, 2].sum()) / (spec.thickness * length)


def boundary_region(spec: WallSection) -> float:
    """Length of the end region the end bars occupy: to the last line and as far again
    as the first line is from the end (the region whose ρ 18.10.6.5(b) looks at)."""
    if not spec.boundary_lines:
        return 0.0
    distances = [line.distance for line in spec.boundary_lines]
    return max(distances) + min(distances)


def alpha_c(hw_lw: float) -> float:
    """αc of 18.10.4.1 (SI): 0.25 up to hw/lw = 1.5, 0.17 from 2.0, linear between."""
    if hw_lw <= 1.5:
        return 0.25
    if hw_lw >= 2.0:
        return 0.17
    return 0.25 + (0.17 - 0.25) * (hw_lw - 1.5) / 0.5


def sqrt_fc(fc: float, mpa: float) -> float:
    """``√f'c`` in the project's stress units (the SI equations take √MPa)."""
    return math.sqrt(fc / mpa) * mpa


def uncapped_shear_strength(
    *, acv: float, fc: float, rho_t: float, fyt: float, hw_lw: float, lam: float, mpa: float
) -> float:
    """Vn of Eq. (18.10.4.1), without the limit of 18.10.4.4."""
    return (alpha_c(hw_lw) * lam * sqrt_fc(fc, mpa) + rho_t * fyt) * acv


def shear_strength(
    *, acv: float, fc: float, rho_t: float, fyt: float, hw_lw: float, lam: float, mpa: float
) -> float:
    """Vn of 18.10.4.1, capped at 0.66√f'c Acv (18.10.4.4)."""
    vn = uncapped_shear_strength(
        acv=acv, fc=fc, rho_t=rho_t, fyt=fyt, hw_lw=hw_lw, lam=lam, mpa=mpa
    )
    return min(vn, shear_cap(acv, fc, mpa))


def shear_cap(acv: float, fc: float, mpa: float) -> float:
    """0.66√f'c Acv: the most Vn of the wall's segments sharing the lateral force."""
    return 0.66 * sqrt_fc(fc, mpa) * acv


def overstrength_factor(hwcs_lw: float, mpr: float, mu: float) -> float:
    """Ωv of Table 18.10.3.1.2."""
    if hwcs_lw <= 1.5:
        return 1.0
    return max(mpr / mu if mu > 0.0 else 0.0, 1.5)


def storeys_for_amplification(storeys: int, hwcs: float, units: UnitSystem) -> float:
    """``ns``: the storeys above the critical section, not less than 0.007 hwcs with
    hwcs in inches (the inch-pound form; the SI text kept the coefficient)."""
    inches = hwcs * length_scale(units, UnitSystem.US_IN_KIP)
    return max(float(storeys), 0.007 * inches)


def dynamic_factor(hwcs_lw: float, ns: float) -> float:
    """ωv of 18.10.3.1.3."""
    if hwcs_lw < 2.0:
        return 1.0
    if ns <= 6.0:
        return 0.9 + ns / 10.0
    return min(1.3 + ns / 30.0, 1.8)


def design_shear(vu: float, omega_v: float, omega_dyn: float) -> float:
    """Ve = Ωv ωv Vu ≤ 3 Vu (18.10.3.1)."""
    return min(omega_v * omega_dyn * abs(vu), 3.0 * abs(vu))


@dataclass(frozen=True)
class Amplification:
    """How the shear of a load set with an earthquake becomes ``Ve`` (18.10.3)."""

    omega_v: float = 1.0
    omega_dyn: float = 1.0
    earthquake_only: bool = False
    """ACI 318-25: Ωv ωv multiply the shear of the earthquake alone, without the limit
    of 3 Vu. 318-19 amplifies the whole shear of the load set."""

    def design_shear(self, vu: float, earthquake: float) -> float:
        """``Ve`` from the shear of the load set and the part of it the earthquake makes."""
        if self.earthquake_only:
            return abs(vu + (self.omega_v * self.omega_dyn - 1.0) * earthquake)
        return design_shear(vu, self.omega_v, self.omega_dyn)


def neutral_axis_depth(section: RcSection, pu: float, sign: float = 1.0) -> float:
    """Depth ``c`` at which the nominal section carries ``pu`` (compression positive)
    with bending in the wall's plane (fibres' ``y``), compressing the ``sign`` end.

    The same stress block and bar stresses as ``interaction_curve``; ``nan``
    when ``pu`` is beyond the section's pure compression or tension.
    """
    conc, bars = section.concrete, section.bars
    top = conc[:, 0].max() if sign > 0 else -conc[:, 0].min()
    depth_c = top - sign * conc[:, 0]
    depth_s = top - sign * bars[:, 0]
    height = float(depth_c.max())

    def axial(c: float) -> float:
        a = section.beta1 * c
        concrete = 0.85 * section.fc * conc[:, 2] * (depth_c <= a)
        strain = EPS_CU * (c - depth_s) / c
        stress = np.clip(strain * section.es, -section.fy, section.fy)
        displaced = 0.85 * section.fc * bars[:, 2] * (depth_s <= a)
        return float(concrete.sum() + (stress * bars[:, 2] - displaced).sum())

    lo, hi = 1e-6 * height, 50.0 * height
    if not axial(lo) <= pu <= axial(hi):
        return math.nan
    for _ in range(80):
        mid = math.sqrt(lo * hi)
        if axial(mid) < pu:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


@dataclass(frozen=True)
class BoundaryNeed:
    """Whether 18.10.6.2 asks for special boundary elements, and why."""

    required: bool
    c: float
    c_limit: float
    """lw / (600 · 1.5 δu/hwcs): the depth beyond which they are required."""
    drift: float
    """δu / hwcs as used (not below 0.005)."""


def boundary_by_displacement(lw: float, c: float, delta_u: float, hwcs: float) -> BoundaryNeed:
    """18.10.6.2(a)."""
    drift = max(delta_u / hwcs, 0.005)
    limit = lw / (600.0 * 1.5 * drift)
    return BoundaryNeed(required=c >= limit, c=c, c_limit=limit, drift=drift)


def drift_capacity(
    *, lw: float, b: float, c: float, ve: float, acv: float, fc: float, mpa: float
) -> float:
    """δc / hwcs of Eq. (18.10.6.2b), not less than 0.015."""
    value = (4.0 - (lw / b) * (c / b) / 50.0 - ve / (0.66 * sqrt_fc(fc, mpa) * acv)) / 100.0
    return max(value, 0.015)


def minimum_boundary_width(c: float, lw: float) -> float:
    """``√(0.025 c lw)`` of 18.10.6.2(b)(ii)."""
    return math.sqrt(0.025 * c * lw)


def extreme_fibre_stress(pu: float, mu: float, spec: WallSection) -> float:
    """Gross linear-elastic compressive stress at the extreme fibre (18.10.6.3)."""
    ag = spec.length * spec.thickness
    sg = spec.thickness * spec.length**2 / 6.0
    return pu / ag + abs(mu) / sg


def boundary_length(c: float, lw: float) -> float:
    """Horizontal extent of a special boundary element, 18.10.6.4(a)."""
    return max(c - 0.1 * lw, c / 2.0)


def boundary_height(lw: float, mu: float, vu: float) -> float:
    """How far a special boundary element extends from the critical section, 18.10.6.2(b)(i)."""
    return max(lw, abs(mu) / (4.0 * abs(vu)) if vu else 0.0)


def ash_ratio(ag: float, ach: float, fc: float, fyt: float) -> float:
    """``Ash / (s bc)`` of Table 18.10.6.4(g), rectilinear hoops."""
    return max(0.3 * (ag / ach - 1.0), 0.09) * fc / fyt


def hoop_spacing_limit(b: float, db: float, hx: float, mm: float) -> float:
    """18.10.6.4(e): 18.7.5.3 with b/3 in place of a quarter of the least dimension."""
    so = min(max(100.0 + (350.0 - hx / mm) / 3.0, 100.0), 150.0) * mm
    return min(b / 3.0, 6.0 * db, so)


def end_tie_spacing(fy: float, db: float, mpa: float, mm: float, *, near_critical: bool) -> float:
    """Table 18.10.6.5(b): the most vertical spacing of the ties at a wall's end."""
    grade = fy / mpa  # Grade 60 is 414 MPa, Grade 80 552: take the nearest grade
    if grade < 485.0:
        near, far = (6.0, 150.0), (8.0, 200.0)
    elif grade < 620.0:
        near, far = (5.0, 150.0), (6.0, 150.0)
    else:
        near, far = (4.0, 150.0), (6.0, 150.0)
    times, limit = near if near_critical else far
    return min(times * db, limit * mm)


def end_ties_needed(rho: float, fy: float, mpa: float) -> bool:
    """18.10.6.5(b): ties at the end where its ratio exceeds 2.8 / fy (MPa)."""
    return rho > 2.8 / (fy / mpa)


def shear_friction(
    *, avf: float, fy: float, nu: float, ac: float, fc: float, lam: float, mpa: float
) -> float:
    """φVn of 22.9 across a roughened construction joint: μ = 1.0λ, φ = 0.75.

    ``nu`` is the permanent compression across the joint (positive), which adds
    to ``Avf fy`` (22.9.4.2); the limit is that of 22.9.4.4 for normal concrete.
    """
    fc_mpa = fc / mpa
    vn = 1.0 * lam * (avf * fy + max(nu, 0.0))
    cap = min(0.2 * fc_mpa, 3.3 + 0.08 * fc_mpa, 11.0) * mpa * ac
    return 0.75 * min(vn, cap)


def distributed_minimum(
    vu: float, acv: float, fc: float, lam: float, mpa: float, *, small_bars: bool
) -> tuple[float, float]:
    """The least ``(ρl, ρt)`` of 18.10.2.1: 0.0025 each, except that where Vu ≤
    0.083λ√f'c Acv ρt may be that of 11.6.1 (0.0020 for bars up to 16 mm (#5)
    of fy ≥ 420 MPa, 0.0025 otherwise)."""
    low = abs(vu) <= 0.083 * lam * sqrt_fc(fc, mpa) * acv
    return 0.0025, (0.0020 if low and small_bars else 0.0025)


def two_curtains_needed(
    vu: float, acv: float, fc: float, lam: float, mpa: float, hw_lw: float
) -> bool:
    """18.10.2.2."""
    return abs(vu) > 0.17 * lam * sqrt_fc(fc, mpa) * acv or hw_lw >= 2.0
