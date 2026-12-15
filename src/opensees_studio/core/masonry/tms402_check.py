"""Masonry → Reinforced Walls: every reinforced wall against TMS 402-16.

The forces come from the storey shears of the simplified check
(:func:`core.masonry.simplified.simplified_check`, the same seismic
coefficient and distribution):

* ``Vu`` is the wall's share of its storey's shear (by effective area);
* ``Mu`` the same share of the overturning moment of the storey forces about
  the storey's base, ``Σ Fj (hj - base)`` for the floors at and above it;
* ``D`` and ``L`` the gravity loads above the wall's mid-height, read from the
  check run once with its live loads and once without; the earthquake is
  checked with ``0.9 D`` (the least axial load, which governs the flexure of a
  lightly loaded wall and is the ``Pu`` of ``Vnm``) and with
  ``1.2 D + f1 L`` (the most); the maximum reinforcement with
  ``D + 0.75 L`` (9.3.3.2 d, ``QE`` gives a cantilever wall no axial force).

Each wall is the rectangle ``length × thickness``, its openings ignored as the
simplified check ignores them; ``dv`` is its length. The vertical bars run from
``cover`` to ``length - cover`` (:func:`.tms402.bar_layout`). The checks:
``Mu ≤ φ Mn`` (both axial loads, both ways), ``Pu ≤ φ Pn`` (9.3.4.1.1, the
effective height twice the height for a wall whose top is free), shear with
``φ = 0.8`` and, for a special wall, ``Vn`` at least the shear of ``1.25 Mn``
(``Mn`` of the axial load that gives the larger) but no more than ``2.5 Vu``
(7.3.2.6.1.1), the maximum reinforcement, the bar
spacing and, for a special wall, the ratios of 7.3.2.6 (c).

Internally in N and mm; the results are in the project's units. No Qt.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

from opensees_studio.core.masonry import tms402
from opensees_studio.core.masonry.simplified import (
    SimplifiedCheck,
    SimplifiedCheckSettings,
    simplified_check,
)
from opensees_studio.core.masonry.tms402_model import Tms402Settings
from opensees_studio.core.masonry.walls import MasonryWall
from opensees_studio.core.units import UnitSystem, metres_per_unit, newtons_per_unit

#: One psi and one inch in MPa and mm.
PSI_MPA = 0.006894757293168361
INCH_MM = 25.4


@dataclass(frozen=True)
class WallDesign:
    """One reinforced wall of one storey in one direction, in the project's units."""

    wall_id: int
    name: str
    storey: int
    direction: int
    length: float
    thickness: float
    height: float
    bars: int
    vertical_area: float
    """Total area of the vertical bars, mm²."""
    pu_min: float
    pu_max: float
    mu: float
    vu: float
    phi_mn: float
    """The smaller ``φ Mn`` of the two axial loads and the two ways."""
    ratio_flexure: float
    phi_pn: float
    ratio_axial: float
    slenderness: float
    vnm: float
    vns: float
    phi_vn: float
    vu_design: float
    """``Vu``, or for a special wall ``φ`` times the ``Vn`` of 7.3.2.6.1.1."""
    ratio_shear: float
    alpha: float | None
    p_rho: float
    p_critical: float
    rho_v: float
    rho_h: float
    spacing_limit: float
    """Largest spacing of the vertical bars, mm."""
    spacing_limit_h: float
    """Largest spacing of the horizontal bars, mm."""
    spacing_v: float
    spacing_h: float
    notes: tuple[str, ...] = ()

    @property
    def rho_max_ok(self) -> bool:
        return self.alpha is None or self.p_critical >= self.p_rho - 1e-9 * abs(self.p_rho)

    @property
    def spacing_ok(self) -> bool:
        return self.spacing_v <= self.spacing_limit * (1.0 + 1e-6) and (
            self.spacing_h <= self.spacing_limit_h * (1.0 + 1e-6)
        )

    @property
    def ratio(self) -> float:
        return max(self.ratio_flexure, self.ratio_axial, self.ratio_shear)

    @property
    def passes(self) -> bool:
        return self.ratio <= 1.0 + 1e-9 and self.rho_max_ok and self.spacing_ok and not self.notes


@dataclass
class Tms402Check:
    """Every reinforced wall, with the simplified check the forces came from."""

    walls: list[WallDesign]
    simplified: SimplifiedCheck
    settings: Tms402Settings
    skipped: list[str] = field(default_factory=list)
    """Reinforced walls that are not checked (partitions)."""


class Tms402Error(ValueError):
    """The walls cannot be checked (none is reinforced, no storey shear)."""


def _section(
    wall: MasonryWall, settings: Tms402Settings, mm: float
) -> tuple[tms402.Section, float, float]:
    spec = settings.reinforcement(wall.id)
    length = wall.length * mm
    bars = tms402.bar_layout(
        length,
        min(spec.cover_mm, length / 2.0),
        spec.vertical_spacing_mm,
        spec.vertical_area_mm2,
        spec.end_area_mm2,
    )
    es = tms402.ES_KSI * 1000.0 * PSI_MPA
    section = tms402.Section(
        length,
        wall.thickness * mm,
        bars,
        settings.fm_mpa,
        settings.fy_mpa,
        es,
        tms402.EPS_MU[settings.unit],
        settings.compression_steel,
    )
    step = bars[1].x - bars[0].x if len(bars) > 1 else length
    return section, step, spec.horizontal_spacing_mm


def _phi_mn(section: tms402.Section, axial: float) -> float | None:
    found = [tms402.nominal_moment(s, axial) for s in (section, section.mirrored())]
    if any(f is None for f in found):
        return None
    return tms402.PHI_FLEXURE * min(abs(f.mn) for f in found if f is not None)


def tms402_check(
    walls: Sequence[MasonryWall],
    settings: SimplifiedCheckSettings,
    units: UnitSystem = UnitSystem.SI_M_N,
) -> Tms402Check:
    """Check the reinforced walls among ``walls`` with ``settings.tms402``."""
    design = settings.tms402 or Tms402Settings()
    reinforced = {w.id: w for w in walls if w.kind == "reinforced"}
    if not reinforced:
        raise Tms402Error("There is no reinforced masonry wall to check.")
    full = simplified_check(walls, settings, units)
    dead_only = simplified_check(
        walls,
        settings.model_copy(update={"floor_live_kpa": 0.0, "roof_live_kpa": 0.0}),
        units,
    )
    mm = metres_per_unit(units) * 1000.0
    newton = newtons_per_unit(units)
    gamma_g = tms402.GAMMA_G.get(design.grouting, 1.0)
    skipped = [w.name or f"Wall {w.id}" for w in reinforced.values() if not w.load_bearing]
    out: list[WallDesign] = []
    for k, storey in enumerate(full.storeys):
        dead_rows = {(c.wall_id, c.direction): c.p for c in dead_only.storeys[k].walls}
        overturning = settings.load_factor * sum(
            s.force * (s.floor - storey.base) for s in full.storeys[k:]
        )
        for row in storey.walls:
            wall = reinforced.get(row.wall_id)
            if wall is None:
                continue
            share = row.demand / storey.shear if storey.shear > 0.0 else 0.0
            dead = dead_rows.get((row.wall_id, row.direction), row.p) * newton
            live = max(row.p * newton - dead, 0.0)
            vu = row.demand * newton
            mu = share * overturning * newton * mm
            pu_min = 0.9 * dead
            pu_max = 1.2 * dead + design.live_factor * live
            section, step_v, step_h = _section(wall, design, mm)
            notes: list[str] = []
            phis = [_phi_mn(section, p) for p in (pu_min, pu_max)]
            if any(p is None for p in phis):
                notes.append("axial load beyond the section")
                phi_mn = 0.0
            else:
                phi_mn = min(p for p in phis if p is not None)
            ratio_flexure = mu / phi_mn if phi_mn > 0.0 else math.inf
            height = row.height * mm * (1.0 if wall.top_braced else 2.0)
            pn, slender = tms402.axial_strength(section, height)
            phi_pn = tms402.PHI_FLEXURE * pn
            ratio_axial = pu_max / phi_pn if phi_pn > 0.0 else math.inf
            spec = design.reinforcement(wall.id)
            an = section.length * section.thickness
            shear = tms402.shear_strength(
                an=an,
                fm=design.fm_mpa,
                mu=mu,
                vu=vu,
                dv=section.length,
                pu=pu_min,
                av=spec.horizontal_area_mm2,
                s=step_h,
                fy=design.fy_mpa,
                psi=PSI_MPA,
                gamma_g=gamma_g,
            )
            phi_vn = tms402.PHI_SHEAR * shear.vn
            vu_design = vu
            if design.wall_class == "special" and mu > 0.0 and phi_mn > 0.0:
                # The strongest flexure the wall can develop: the larger axial load's.
                mn = max(p for p in phis if p is not None) / tms402.PHI_FLEXURE
                vu_design = min(1.25 * mn / mu * vu, tms402.PHI_SHEAR * 2.5 * vu)
                vu_design = max(vu_design, vu)
            ratio_shear = vu_design / phi_vn if phi_vn > 0.0 else math.inf
            alpha = tms402.strain_multiple(design.wall_class, shear.ratio_m_vd)
            p_rho = dead + 0.75 * live
            p_critical = (
                min(
                    tms402.critical_axial_capacity(section, alpha),
                    tms402.critical_axial_capacity(section.mirrored(), alpha),
                )
                if alpha is not None
                else math.inf
            )
            rho_v = section.steel_area / an
            rho_h = spec.horizontal_area_mm2 / (section.thickness * step_h)
            limit, limit_h = tms402.spacing_limit(
                design.wall_class, section.length, row.height * mm, INCH_MM
            )
            rho_h_required = tms402.required_shear_ratio(
                vu=vu_design,
                phi=tms402.PHI_SHEAR,
                vnm=shear.vnm,
                gamma_g=gamma_g,
                fy=design.fy_mpa,
                dv=section.length,
                thickness=section.thickness,
            )
            if design.wall_class == "special" and not tms402.special_ratios_ok(
                rho_v, rho_h, rho_h_required
            ):
                notes.append("reinforcement ratios below 7.3.2.6 (c)")
            out.append(
                WallDesign(
                    wall.id,
                    wall.name or f"Wall {wall.id}",
                    storey.index,
                    row.direction,
                    wall.length,
                    wall.thickness,
                    row.height,
                    len(section.bars),
                    section.steel_area,
                    pu_min / newton,
                    pu_max / newton,
                    mu / newton / mm,
                    vu / newton,
                    phi_mn / newton / mm,
                    ratio_flexure,
                    phi_pn / newton,
                    ratio_axial,
                    slender,
                    shear.vnm / newton,
                    shear.vns / newton,
                    phi_vn / newton,
                    vu_design / newton,
                    ratio_shear,
                    alpha,
                    p_rho / newton,
                    p_critical / newton,
                    rho_v,
                    rho_h,
                    limit,
                    limit_h,
                    step_v,
                    step_h,
                    tuple(notes),
                )
            )
    return Tms402Check(out, full, design, skipped)


__all__ = ["INCH_MM", "PSI_MPA", "Tms402Check", "Tms402Error", "WallDesign", "tms402_check"]
