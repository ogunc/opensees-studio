"""ACI 318-19 reinforcement design of circular columns.

The layout is ``n`` equal bars evenly around the circle, at least six (10.7.3.1
asks for six inside a spiral, four inside ties), with the clear spacing of 25.2.3
(``max(40 mm, 1.5 db)``) and 1 % ≤ ρ ≤ ``rho_max``. The candidates go by steel
area, each bar weighing a little more, and the first that carries every axial
force with the resultant moment wins. Shear is the resultant's, with ``bw = D``
and ``d = 0.8 D`` (22.5.2.2) and the two legs a circular tie crosses it with.

* **Circular ties**: ``s ≤ 16 db``, ``48 dt`` and ``D`` (25.7.2.1).
* **Spiral**: ``ρs ≥ 0.45 (Ag/Ach - 1) f'c / fyt`` (25.7.3.3) and a clear pitch of
  25 to 75 mm (25.7.3.1), in steps of 5 mm.

The Chapter 18 rules of special moment frames are not applied to circular columns.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

from opensees_studio.core.design.aci318 import RcSection, check_station, interaction_curve
from opensees_studio.core.design.aci318_torsion import TorsionSteel
from opensees_studio.core.design.rc_design import (
    Bar,
    ColumnDesign,
    StirrupDesign,
    column_torsion,
    stirrup_spacing,
    with_bars,
    with_torsion_steel,
)
from opensees_studio.core.design.rc_shapes import CircGeometry

LEAST_BARS = 6


def round_bars(geometry: CircGeometry, bar: Bar, n: int) -> np.ndarray:
    """``(y, z, area)`` of ``n`` bars evenly around the circle, the first towards +y."""
    radius = geometry.diameter / 2.0 - geometry.cover - bar.diameter / 2.0
    angles = 2.0 * math.pi * np.arange(n) / n
    return np.column_stack(
        [
            geometry.yc + radius * np.cos(angles),
            geometry.zc + radius * np.sin(angles),
            np.full(n, bar.area),
        ]
    )


def round_candidates(
    geometry: CircGeometry, bars: Sequence[Bar], mm: float, rho_max: float
) -> list[tuple[float, Bar, int]]:
    """``(As, bar, n)`` of every layout that fits, the cheapest first."""
    out = []
    for bar in bars:
        across = geometry.diameter - 2.0 * geometry.cover - bar.diameter
        gap = max(40.0 * mm, 1.5 * bar.diameter)
        n = LEAST_BARS
        while across > 0.0 and across * math.sin(math.pi / n) - bar.diameter >= gap - 1e-9:
            steel = n * bar.area
            if 0.01 * geometry.gross_area <= steel <= rho_max * geometry.gross_area:
                out.append((steel, bar, n))
            n += 1
    return sorted(out, key=lambda c: c[0] * (1.0 + 0.04 * c[2]))


def round_ratio(
    section: RcSection, geometry: CircGeometry, demands: np.ndarray, stop_above: float = math.inf
) -> float:
    """Largest ratio over ``demands`` rows (pu, m3, m2, Al), as the frame check gets it."""
    curves = {"y": interaction_curve(section, "y"), "z": interaction_curve(section, "z")}
    worst = 0.0
    for pu, m3, m2, *al in demands:
        outcome = check_station(
            section,
            curves,
            pu=float(pu),
            m3=float(m3),
            m2=float(m2),
            v2=0.0,
            v3=0.0,
            t=0.0,
            shear=None,
            geometry=geometry,
        )
        share = float(al[0]) / section.steel_area if al else 0.0
        worst = max(worst, share + (outcome.governing.ratio if outcome.governing else 0.0))
        if worst > stop_above:
            break
    return worst


def spiral_pitch_limit(
    geometry: CircGeometry, tie: Bar, fc: float, fyt: float, mm: float
) -> float | None:
    """The largest pitch 25.7.3 allows, None when it would leave under 25 mm clear."""
    core = geometry.diameter - 2.0 * (geometry.cover - tie.diameter)
    ratio = 0.45 * (geometry.diameter**2 / core**2 - 1.0) * fc / fyt
    pitch = min(4.0 * tie.area / (core * ratio), 75.0 * mm + tie.diameter)
    pitch = math.floor(pitch / (5.0 * mm) + 1e-9) * 5.0 * mm
    return pitch if pitch - tie.diameter >= 25.0 * mm - 1e-9 else None


def _ties(
    section: RcSection,
    geometry: CircGeometry,
    v: float,
    nu: float,
    bar: Bar,
    ties: Sequence[Bar],
    fyt: float,
    mm: float,
    lam: float,
    torsion: TorsionSteel | None,
) -> StirrupDesign | None:
    diameter = geometry.diameter
    for tie in ties:
        spiral = section.transverse == "spiral"
        cap = (
            spiral_pitch_limit(geometry, tie, section.fc, fyt, mm)
            if spiral
            else min(16.0 * bar.diameter, 48.0 * tie.diameter, diameter)
        )
        if cap is None:
            continue
        spacing = stirrup_spacing(
            v,
            diameter,
            0.8 * diameter,
            section.fc,
            fyt,
            section.mpa,
            mm,
            tie,
            2,
            lam=lam,
            nu_over_ag=max(0.0, nu) / geometry.gross_area,
            # The steps of stirrup_spacing are 25 mm: a spiral keeps its own pitch below.
            s_cap=None if spiral else cap,
            torsion=torsion,
        )
        if spacing is None:
            continue
        if spiral:
            spacing = min(spacing, cap)
        if spacing >= (25.0 * mm + tie.diameter if spiral else 75.0 * mm):
            return StirrupDesign(tie, 2, spacing)
    return None


def design_round_column(
    section: RcSection,
    geometry: CircGeometry,
    demands: np.ndarray,
    shear: tuple[float, float],
    *,
    fyt: float,
    mm: float,
    bars: Sequence[Bar],
    ties: Sequence[Bar],
    rho_max: float = 0.04,
    lam: float = 1.0,
    torsion: float = 0.0,
    compatibility: bool = False,
) -> ColumnDesign:
    """The lightest ring of bars carrying ``demands`` (rows pu, m3, m2 and torsion), and its ties.

    ``shear`` is ``(resultant shear, Nu)``. The count of bars is the result's
    ``n_top``, and ``n_side`` is 0.
    """
    v, nu = shear
    least = float(demands[:, 0].min()) if len(demands) else nu
    steel_t = column_torsion(section, geometry, torsion, least, fyt, mm, ties, lam, compatibility)
    demands = with_torsion_steel(section, geometry, demands, fyt, mm, ties, lam, compatibility)
    notes: list[str] = []
    chosen: tuple[float, Bar, int] | None = None
    ratio = math.inf
    candidates = round_candidates(geometry, bars, mm, rho_max)
    for candidate in candidates:
        steel, bar, n = candidate
        found = round_ratio(
            with_bars(section, round_bars(geometry, bar, n)), geometry, demands, 1.0
        )
        if found <= 1.0:
            chosen, ratio = candidate, found
            break
    if chosen is None:
        notes.append(f"no layout with ρ ≤ {rho_max:.0%} carries the demands: enlarge the section")
        if candidates:
            chosen = max(candidates, key=lambda c: c[0])
            steel, bar, n = chosen
            ratio = round_ratio(with_bars(section, round_bars(geometry, bar, n)), geometry, demands)
    if chosen is None:
        return ColumnDesign(None, 0, 0, ratio, StirrupDesign(ties[-1], 2, None), 0.0, notes)
    steel, bar, n = chosen
    tie = _ties(section, geometry, v, nu, bar, ties, fyt, mm, lam, steel_t)
    if tie is None:
        tie = StirrupDesign(ties[-1], 2, None)
        notes.append(
            "the ties cannot carry the shear or confine the core: enlarge the section or f'c"
        )
    return ColumnDesign(bar, n, 0, ratio, tie, steel / geometry.gross_area, notes)


__all__ = [
    "design_round_column",
    "round_bars",
    "round_candidates",
    "round_ratio",
    "spiral_pitch_limit",
]
