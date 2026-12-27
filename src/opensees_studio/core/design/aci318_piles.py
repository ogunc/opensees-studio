"""ACI 318-19 18.13.5.7: uncased cast-in-place concrete piles (drilled or augered).

The checks of one pile (:class:`core.design.wall_model.PileDesign`). Every
function works in the project's units, with ``mpa`` (one MPa) and ``mm`` (one
millimetre) in them; the equations are the SI ones of the code.

- Strength: P-M of the circular section (22.4, the soil braces the pile), with
  φPn,max of 22.4.2.1; the spiral factors (0.75, 0.85) only for a spiral of
  25.7.3 (clear pitch 25 to 75 mm, ρs ≥ 0.45 (Ag/Ach - 1) f'c/fyt), otherwise
  the tied ones (0.65, 0.80).
- Shear (22.5): b = D, d = 0.8 D (22.5.2.2); Vc = (0.17λ√f'c + Nu/6Ag) b d
  ≥ 0 (Table 22.5.5.1(a)); Vs = 2 Ab fyt d / s ≤ 0.66√f'c b d; φ = 0.75.
- Table 18.13.5.7.1: longitudinal ρ ≥ 0.0025 (SDC C) or 0.005 (SDC D-F), at
  least four bars (six within a spiral, 10.7.3.1); minimum reinforced length
  the largest of L/3 (C) or L/2 (D-F), 3.5 m, 3D and the flexural length (from
  the cap to where 0.4 Mcr exceeds Mu, Mcr = 0.62λ√f'c Sm); the whole pile in
  Site Class E or F. Confinement over 3D (7D in E or F) from the cap: SDC C
  spacing ≤ min(150 mm, 8 db); SDC D-F 18.7.5.3 (D/4, 6 db, so) and ρs at
  least half of 0.12 f'c/fyt (all of it in E or F); bars of at least 9.5 mm
  (12.7 mm where D ≥ 500 mm in SDC D-F). Below: spacing ≤ 16 db (C) or
  min(12 db, D/2, 300 mm) (D-F).

No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math

import numpy as np

from opensees_studio.core.design.aci318 import RcSection
from opensees_studio.core.design.aci318_walls import sqrt_fc
from opensees_studio.core.design.wall_model import PileDesign
from opensees_studio.core.sections.concrete import bar_size
from opensees_studio.core.units import UnitSystem

#: Rings and sectors of the concrete fibres of a pile section.
RINGS, SECTORS = 24, 72


def bar_radius(spec: PileDesign, units: UnitSystem) -> float:
    """Radius of the circle through the longitudinal bars' centres."""
    d_sp, _a = bar_size(spec.spiral, units)
    d_b, _a = bar_size(spec.bar, units)
    return spec.diameter / 2.0 - spec.cover - d_sp - d_b / 2.0


def gross_area(spec: PileDesign) -> float:
    return math.pi * spec.diameter**2 / 4.0


def core_diameter(spec: PileDesign) -> float:
    """``Dc``, to the outside of the spiral."""
    return spec.diameter - 2.0 * spec.cover


def spiral_ratio(spec: PileDesign, units: UnitSystem, pitch: float | None = None) -> float:
    """``ρs = 4 Asp / (Dc s)``."""
    _d, area = bar_size(spec.spiral, units)
    return 4.0 * area / (core_diameter(spec) * (pitch or spec.pitch))


def spiral_conforms(spec: PileDesign, units: UnitSystem, mm: float) -> bool:
    """A spiral of 25.7.3: clear pitch 25 to 75 mm and ρs of Eq. (25.7.3.3)."""
    if spec.transverse != "spiral":
        return False
    d_sp, _a = bar_size(spec.spiral, units)
    clear = spec.pitch - d_sp
    if not 25.0 * mm <= clear <= 75.0 * mm:
        return False
    ach = math.pi * core_diameter(spec) ** 2 / 4.0
    fyt = spec.fyt or spec.fy
    need = 0.45 * (gross_area(spec) / ach - 1.0) * spec.fc / fyt
    return spiral_ratio(spec, units) >= need


def pile_section(
    spec: PileDesign,
    *,
    es: float,
    units: UnitSystem,
    mpa: float,
    mm: float,
    limit_phi: bool = False,
) -> RcSection:
    """The fibres of the pile: rings and sectors of concrete and the bars on their circle."""
    radius = spec.diameter / 2.0
    edges = np.linspace(0.0, radius, RINGS + 1)
    angles = (np.arange(SECTORS) + 0.5) * 2.0 * math.pi / SECTORS
    rows = []
    for r0, r1 in itertools.pairwise(edges):
        rc = 2.0 / 3.0 * (r1**3 - r0**3) / (r1**2 - r0**2)
        area = math.pi * (r1**2 - r0**2) / SECTORS
        rows.append(
            np.column_stack([rc * np.cos(angles), rc * np.sin(angles), np.full(SECTORS, area)])
        )
    concrete = np.vstack(rows)
    _d, bar_area = bar_size(spec.bar, units)
    rb = bar_radius(spec, units)
    theta = np.arange(spec.bars) * 2.0 * math.pi / spec.bars
    bars = np.column_stack([rb * np.cos(theta), rb * np.sin(theta), np.full(spec.bars, bar_area)])
    return RcSection(
        concrete=concrete,
        bars=bars,
        fc=spec.fc,
        fy=spec.fy,
        es=es,
        mpa=mpa,
        transverse="spiral" if spiral_conforms(spec, units, mm) else "tied",
        limit_phi=limit_phi,
    )


def cracking_moment(spec: PileDesign, lam: float, mpa: float) -> float:
    """``Mcr = 0.62λ√f'c Sm``, ``Sm = π D³ / 32``."""
    return 0.62 * lam * sqrt_fc(spec.fc, mpa) * math.pi * spec.diameter**3 / 32.0


def shear_strength(spec: PileDesign, nu: float, lam: float, units: UnitSystem, mpa: float) -> float:
    """``Vn = Vc + Vs`` with b = D, d = 0.8 D; ``nu`` compression positive."""
    b, d = spec.diameter, 0.8 * spec.diameter
    root = sqrt_fc(spec.fc, mpa)
    vc = max(0.0, (0.17 * lam * root + nu / (6.0 * gross_area(spec))) * b * d)
    _db, area = bar_size(spec.spiral, units)
    vs = min(2.0 * area * (spec.fyt or spec.fy) * d / spec.pitch, 0.66 * root * b * d)
    return vc + vs


def minimum_ratio(spec: PileDesign) -> float:
    """Longitudinal ρ of Table 18.13.5.7.1."""
    return 0.0025 if spec.sdc == "C" else 0.005


def minimum_bars(spec: PileDesign) -> int:
    """10.7.3.1: four bars, six within a spiral."""
    return 6 if spec.transverse == "spiral" else 4


def minimum_reinforced_length(
    spec: PileDesign, length: float, flexural_length: float, mm: float
) -> float:
    """Minimum reinforced length of Table 18.13.5.7.1 (the whole pile in Site Class E or F)."""
    if spec.sdc == "D" and spec.soft_site:
        return length
    fraction = 1.0 / 3.0 if spec.sdc == "C" else 0.5
    return min(length, max(fraction * length, 3500.0 * mm, 3.0 * spec.diameter, flexural_length))


def confinement_length(spec: PileDesign) -> float:
    """Length of the confinement zone from the bottom of the cap."""
    return (7.0 if spec.sdc == "D" and spec.soft_site else 3.0) * spec.diameter


def minimum_transverse_bar(spec: PileDesign, mm: float) -> float:
    """Least diameter of the ties or spiral."""
    if spec.sdc == "D" and spec.diameter >= 500.0 * mm:
        return 12.7 * mm
    return 9.5 * mm


def zone_spacing(spec: PileDesign, units: UnitSystem, mm: float) -> float:
    """Largest spacing in the confinement zone."""
    db, _a = bar_size(spec.bar, units)
    if spec.sdc == "C":
        return min(150.0 * mm, 8.0 * db)
    hx = 2.0 * bar_radius(spec, units) * math.sin(math.pi / spec.bars)
    so = min(max(100.0 + (350.0 - hx / mm) / 3.0, 100.0), 150.0) * mm
    return min(spec.diameter / 4.0, 6.0 * db, so)


def zone_ratio(spec: PileDesign) -> float:
    """Least ρs in the confinement zone (SDC D-F): half of 0.12 f'c/fyt, all of it in E or F."""
    if spec.sdc == "C":
        return 0.0
    factor = 1.0 if spec.soft_site else 0.5
    return factor * 0.12 * spec.fc / (spec.fyt or spec.fy)


def remainder_spacing(spec: PileDesign, units: UnitSystem, mm: float) -> float:
    """Largest spacing below the confinement zone, within the reinforced length."""
    db, _a = bar_size(spec.bar, units)
    if spec.sdc == "C":
        return 16.0 * db
    return min(12.0 * db, spec.diameter / 2.0, 300.0 * mm)


__all__ = [
    "bar_radius",
    "confinement_length",
    "core_diameter",
    "cracking_moment",
    "gross_area",
    "minimum_bars",
    "minimum_ratio",
    "minimum_reinforced_length",
    "minimum_transverse_bar",
    "pile_section",
    "remainder_spacing",
    "shear_strength",
    "spiral_conforms",
    "spiral_ratio",
    "zone_ratio",
    "zone_spacing",
]
