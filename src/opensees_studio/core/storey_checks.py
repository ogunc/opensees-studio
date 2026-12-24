"""Per-storey seismic checks: spectrum scaling, irregularities, θ, Ax and ρ.

What ASCE/SEI 7-16 Chapter 12, the NSCM (Managua) and RNC-07 ask of a building
once its equivalent lateral force (ELF) and modal spectral cases have run,
storey by storey and in each direction:

* **Spectrum scaling.** The modal base shear Vt is raised to the ELF one: 100 %
  of V (ASCE 7 §12.9.1.4.1, NSCM Ec. 8.2-14) or 0.8 a W0 / (Ω Q') (RNC-07
  Art. 33 a, which is 0.8 times the base shear of the static method with the
  period, Ec. 13). The factor to type in the case is ``max(1, target / Vt0)``,
  ``Vt0`` the base shear the spectrum gives unscaled, so applying it twice
  changes nothing.
* **Torsion.** With the ELF case and its ±e twins, the drift at the two ends of
  each floor across the load: Type 1a (ratio above 1.2) and 1b (above 1.4) of
  ASCE 7 Table 12.3-1, NSCM Tipo 1 and 1Ex, and the amplification
  ``Ax = (δmax / 1.2 δavg)²`` between 1 and 3 (ASCE 7 Eq. 12.8-14, NSCM
  Ec. 9.7-1). A floor's displacement across it is the straight line through
  its joints (exact for a rigid diaphragm); the floor below is read on the
  same line at the same points.
* **Vertical irregularities** from the storey stiffness ``V / Δ`` (soft storey),
  the storey weight (mass) and the floor's extent along the load (geometry),
  with the exceptions of ASCE 7 12.3.2.2 and NSCM 5.4.3 (drift ratios within
  130 % of the storey above, one storey, two storeys in category B to D).
  RNC-07 Art. 23 a 7, 8, 10 and 12 and c (static eccentricity ``es`` from the
  rotation of the ±e cases, ``es = e (φ+ + φ-) / (φ+ - φ-)``).
* **Stability** ``θ = P Δ I / (V h Cd)`` (ASCE 7 Eq. 12.8-16, NSCM Ec. 9.5-1),
  which with Δ = Cd Δe / I is ``P Δe / (V h)``, against 0.10 and ``θmax = 0.5 /
  (β Cd) <= 0.25``; RNC-07 Ec. 16: second-order effects may be neglected while
  ``Δ / H <= 0.08 V / P`` with Δ = Q Ω Δe (Art. 34 b).
* **Redundancy** ρ of ASCE 7 §12.3.4: 1.0 in categories B and C; in D to F 1.3
  with an extreme torsional irregularity, else 1.0 when the plan is regular and
  every storey resisting more than 35 % of the base shear has at least two
  framed bays on each perimeter side (12.3.4.2 b), otherwise 1.3 unless the
  engineer shows Table 12.3-3 holds (12.3.4.2 a, a removal analysis this module
  does not do).

Irregularities that need judgement or a strength the elastic analysis does not
give (reentrant corners, diaphragm openings, offsets, nonparallel systems,
weak storeys) are listed as not evaluated.

No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from opensees_studio.core.design.storey_checks_model import StoreyCheckSettings
from opensees_studio.core.plane import VERTICAL_AXIS
from opensees_studio.core.rnc07 import RNC07_OMEGA
from opensees_studio.core.storey_results import level_reference_nodes
from opensees_studio.core.storeys import (
    StoreyLevel,
    base_elevation,
    elevation_tolerance,
    nodes_at_elevation,
)

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

AXES = ("X", "Y")

#: Share of the base shear above which a storey counts for ρ (ASCE 7 12.3.4.2).
REDUNDANCY_SHARE = 0.35

#: What each irregularity tag means, for the tables and the report.
IRREGULARITY_LABELS: dict[str, str] = {
    "H1a": "Torsional (Table 12.3-1 1a)",
    "H1b": "Extreme torsional (Table 12.3-1 1b)",
    "V1a": "Soft storey (Table 12.3-2 1a)",
    "V1b": "Extreme soft storey (Table 12.3-2 1b)",
    "V2": "Weight (mass) (Table 12.3-2 2)",
    "V3": "Vertical geometric (Table 12.3-2 3)",
    "P1": "Torsional (Tabla 5.4.2 Tipo 1)",
    "P1Ex": "Extreme torsional (Tabla 5.4.4 Tipo 1Ex)",
    "E1": "Soft storey (Tabla 5.4.3 Tipo 1)",
    "E3Ex": "Extreme soft storey (Tabla 5.4.4 Tipo 3Ex)",
    "E2": "Mass (Tabla 5.4.3 Tipo 2)",
    "E3": "Geometric (Tabla 5.4.3 Tipo 3)",
    "A7": "Weight vs storey below (Art. 23 a 7)",
    "A8": "Floor area vs storey below (Art. 23 a 8)",
    "A10": "Stiffness vs storey below (Art. 23 a 10)",
    "A12": "Static eccentricity > 0.1 b (Art. 23 a 12)",
    "C1": "Static eccentricity > 0.2 b (Art. 23 c 1)",
    "C2": "Stiffness > 2 × storey below (Art. 23 c 2)",
}

#: What each code cannot evaluate from an elastic model.
NOT_EVALUATED: dict[str, str] = {
    "asce7_16": (
        "Not evaluated (judgement or storey strength): horizontal types 2 to 5, "
        "vertical types 4, 5a and 5b."
    ),
    "nscm2021": (
        "Not evaluated (judgement or storey strength): plan types 2 to 4, elevation "
        "type 4 and extreme types 2Ex, 4Ex and 5Ex."
    ),
    "rnc07": ("Not evaluated (judgement or storey strength): Art. 23 a 1, 4, 5, 6, 9 and 11."),
}


# ─────────────────────────── inputs ───────────────────────────
@dataclass(frozen=True)
class LateralField:
    """What one static lateral case gives: displacements, storey shears, base shear.

    ``disp`` maps node id to its DOF vector (solver order, translations first),
    ``storey_shear`` storey id to the ``ndm`` cut force, ``base_shear`` the
    lateral components of minus the sum of the reactions.
    """

    disp: Mapping[int, np.ndarray]
    storey_shear: Mapping[int, np.ndarray]
    base_shear: np.ndarray

    @staticmethod
    def mean(a: LateralField, b: LateralField) -> LateralField:
        """The centred case from its ±e twins: the mean of two linear responses."""
        nodes = set(a.disp) & set(b.disp)
        storeys = set(a.storey_shear) & set(b.storey_shear)
        return LateralField(
            disp={n: (np.asarray(a.disp[n]) + np.asarray(b.disp[n])) / 2.0 for n in nodes},
            storey_shear={
                s: (np.asarray(a.storey_shear[s]) + np.asarray(b.storey_shear[s])) / 2.0
                for s in storeys
            },
            base_shear=(np.asarray(a.base_shear) + np.asarray(b.base_shear)) / 2.0,
        )


@dataclass(frozen=True)
class SpectrumShear:
    """The modal base shear of a response spectrum case along its direction."""

    case: str
    shear: float
    """Vt, with the case's scale factor in it."""
    scale_factor: float
    direction: int = 0
    """DOF of the excitation the shear and the factor belong to; 0 for the case's own."""


# ─────────────────────────── outputs ───────────────────────────
@dataclass
class StoreyCheckRow:
    """One storey in one direction (lowest storey first in :class:`DirectionChecks`)."""

    name: str
    height: float
    shear: float
    """Storey shear of the ELF case, magnitude."""
    drift: float
    """Elastic storey drift Δe at the floor's reference point (centre of mass)."""
    stiffness: float
    weight: float
    dimension: float
    """Extent of the floor along the load."""
    area: float
    """Plan area of the floor (convex hull of its joints)."""
    torsion_ratio: float | None = None
    """Largest end drift over the mean of the two ends (with accidental torsion)."""
    ax: float = 1.0
    es_ratio: float | None = None
    """RNC-07 static eccentricity es over the floor's width across the load."""
    gravity: float = 0.0
    """P: vertical load at and above the storey."""
    theta: float = 0.0
    share: float = 0.0
    """Storey shear over base shear."""
    bays: tuple[int, int] | None = None
    """Framed bays on the two perimeter sides parallel to the load (3D)."""
    irregularities: list[str] = field(default_factory=list)

    @property
    def drift_ratio(self) -> float:
        return self.drift / self.height if self.height > 0.0 else 0.0


@dataclass
class ScaleCheck:
    """Spectrum scaling in one direction."""

    axis: str
    case: str
    elf_shear: float
    target: float
    spectrum_shear: float
    current: float
    """The case's scale factor now."""
    needed: float
    """The factor the case should carry."""
    direction: int = 0
    """DOF of the excitation the factor belongs to; 0 for the case's own."""

    @property
    def ok(self) -> bool:
        return self.current >= self.needed * (1.0 - 1e-3)


@dataclass
class DirectionChecks:
    """Every storey check in one direction."""

    axis: str
    elf_case: str
    base_shear: float
    rows: list[StoreyCheckRow]
    theta_limit: float
    """θmax (ASCE 7, NSCM) or 0.08 (RNC-07 Ec. 16)."""
    vertical_exempt: str = ""
    """Why the vertical irregularities 1 and 2 do not apply ('' when they do)."""
    redundancy: float | None = None
    redundancy_note: str = ""
    plan_factor: float | None = None
    """NSCM ΦP."""
    elevation_factor: float | None = None
    """NSCM ΦE."""
    regularity: str = ""
    """RNC-07: the Art. 23 d class the evaluated conditions give."""
    scale: ScaleCheck | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def irregular(self) -> list[str]:
        return sorted({tag for row in self.rows for tag in row.irregularities})


# ─────────────────────────── geometry ───────────────────────────
def _plan(project: Project, nodes: Sequence[int]) -> np.ndarray:
    coords = {n.id: n.coords for n in project.nodes}
    pts = [(float(coords[n][0]), float(coords[n][1])) for n in nodes if n in coords]
    return np.array(pts, dtype=float).reshape(-1, 2)


def hull_area(points: np.ndarray) -> float:
    """Area of the convex hull of plan points (monotone chain)."""
    pts = sorted({(round(float(x), 12), round(float(y), 12)) for x, y in points})
    if len(pts) < 3:
        return 0.0

    def cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0.0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0.0:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    xs = np.array([p[0] for p in hull])
    ys = np.array([p[1] for p in hull])
    return float(abs(np.dot(xs, np.roll(ys, -1)) - np.dot(ys, np.roll(xs, -1))) / 2.0)


def _line(
    project: Project, disp: Mapping[int, np.ndarray], nodes: Sequence[int], d: int
) -> tuple[float, float] | None:
    """``(a, b)`` of the least-squares line ``u_d = a + b r`` across the floor (3D)."""
    across = 1 - d
    coords = {n.id: n.coords for n in project.nodes}
    r, u = [], []
    for nid in nodes:
        if nid in disp and nid in coords:
            r.append(float(coords[nid][across]))
            u.append(float(np.asarray(disp[nid])[d]))
    if not r:
        return None
    rr = np.array(r)
    uu = np.array(u)
    if np.ptp(rr) <= 0.0:
        return float(uu.mean()), 0.0
    slope, intercept = np.polyfit(rr, uu, 1)
    return float(intercept), float(slope)


def _level_disp(
    project: Project, disp: Mapping[int, np.ndarray], elevation: float, d: int
) -> float:
    nodes = [n for n in level_reference_nodes(project, elevation) if n in disp]
    if not nodes:
        return 0.0
    return float(np.mean([float(np.asarray(disp[n])[d]) for n in nodes]))


def perimeter_bays(project: Project, level: StoreyLevel, d: int) -> tuple[int, int]:
    """Framed bays on the two floor edges parallel to axis ``d`` (ASCE 7 12.3.4.2 b).

    A bay is the stretch between two neighbouring columns on the edge line that
    beams at the floor cover, or that a brace of the storey crosses.
    """
    across = 1 - d
    floor = _plan(project, level.nodes)
    if floor.size == 0:
        return (0, 0)
    tol_z = elevation_tolerance(project)
    span = float(np.ptp(floor, axis=0).max()) or 1.0
    tol = 1e-4 * span
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    top, bottom = level.storey.elevation, level.below
    columns: list[np.ndarray] = []
    beams: list[tuple[np.ndarray, np.ndarray]] = []
    braces: list[tuple[np.ndarray, np.ndarray]] = []
    for element in project.elements:
        if len(element.nodes) != 2 or any(n not in coords for n in element.nodes):
            continue
        a, b = coords[element.nodes[0]], coords[element.nodes[1]]
        za, zb = a[VERTICAL_AXIS], b[VERTICAL_AXIS]
        plan = float(np.hypot(a[0] - b[0], a[1] - b[1]))
        if abs(za - top) <= tol_z and abs(zb - top) <= tol_z:
            if plan > tol:
                beams.append((a, b))
            continue
        low, high = (a, b) if za < zb else (b, a)
        if high[VERTICAL_AXIS] > top + tol_z or low[VERTICAL_AXIS] < bottom - tol_z:
            continue
        if plan <= tol:
            if abs(high[VERTICAL_AXIS] - top) <= tol_z:
                columns.append(high)
        else:
            braces.append((a, b))

    def side(value: float) -> int:
        posts = sorted(
            {round(float(c[d]) / tol) * tol for c in columns if abs(c[across] - value) <= tol}
        )
        spans = [
            (min(a[d], b[d]), max(a[d], b[d]))
            for a, b in beams
            if abs(a[across] - value) <= tol and abs(b[across] - value) <= tol
        ]
        diagonals = [
            (min(a[d], b[d]), max(a[d], b[d]))
            for a, b in braces
            if abs(a[across] - value) <= tol and abs(b[across] - value) <= tol
        ]
        count = 0
        for lo, hi in itertools.pairwise(posts):
            braced = any(s < hi - tol and e > lo + tol for s, e in diagonals)
            if braced or _covered(lo, hi, spans, tol):
                count += 1
        return count

    lo_edge, hi_edge = float(floor[:, across].min()), float(floor[:, across].max())
    return (side(lo_edge), side(hi_edge))


def _covered(lo: float, hi: float, spans: Sequence[tuple[float, float]], tol: float) -> bool:
    reach = lo
    for start, end in sorted(spans):
        if start > reach + tol:
            break
        reach = max(reach, end)
        if reach >= hi - tol:
            return True
    return False


# ─────────────────────────── the checks ───────────────────────────
@dataclass(frozen=True)
class StoreyData:
    """What the checks read for each storey, besides the lateral cases."""

    levels: tuple[StoreyLevel, ...]
    weights: np.ndarray
    """Storey weight (g times the lateral mass of the level's joints), per direction."""
    gravity: np.ndarray | None
    """P per storey (vertical load at and above), or None to use the weights above."""


def _torsion(
    project: Project,
    level: StoreyLevel,
    case: LateralField,
    d: int,
) -> tuple[float | None, float | None, float]:
    """``(end drift ratio, end displacement ratio, storey rotation)`` of one case."""
    coords = {n.id: n.coords for n in project.nodes}
    floor = [n for n in level.nodes if n in coords]
    if len(floor) < 2:
        return None, None, 0.0
    across = 1 - d
    r = [float(coords[n][across]) for n in floor]
    r_lo, r_hi = min(r), max(r)
    if r_hi - r_lo <= 0.0:
        return None, None, 0.0
    top = _line(project, case.disp, floor, d)
    below_nodes = list(level.below_nodes) or nodes_at_elevation(project, level.below)
    bottom = _line(project, case.disp, below_nodes, d) or (0.0, 0.0)
    if top is None:
        return None, None, 0.0
    ends = np.array([top[0] + top[1] * r_lo, top[0] + top[1] * r_hi])
    drifts = ends - np.array([bottom[0] + bottom[1] * r_lo, bottom[0] + bottom[1] * r_hi])
    return _end_ratio(drifts), _end_ratio(ends), top[1] - bottom[1]


def _end_ratio(ends: np.ndarray) -> float | None:
    """``max |δ| / |δavg|`` with ``δavg`` the algebraic average of the two ends.

    ASCE 7 Table 12.3-1 and Eq. 12.8-14 average the displacements of the two
    ends; when they move opposite ways the average is the algebraic one, smaller
    than the mean of their magnitudes (C12.8.4.3, SEAOC 2012 SSDM Vol. 1 p. 35).
    A pure rotation (average zero) is an unbounded ratio.
    """
    peak = float(np.max(np.abs(ends)))
    if peak <= 0.0:
        return None
    average = abs(float(np.mean(ends)))
    return peak / average if average > 1e-12 * peak else math.inf


def direction_checks(
    project: Project,
    settings: StoreyCheckSettings,
    d: int,
    elf_name: str,
    centric: LateralField,
    eccentric: Sequence[LateralField],
    data: StoreyData,
) -> DirectionChecks:
    """Every storey check along global axis ``d`` (0 = X, 1 = Y)."""
    levels = data.levels
    n = len(levels)
    base = abs(float(centric.base_shear[d]))
    rows: list[StoreyCheckRow] = []
    below_disp = _level_disp(project, centric.disp, base_elevation(project), d)
    for k, level in enumerate(levels):
        here = _level_disp(project, centric.disp, level.storey.elevation, d)
        drift = abs(here - below_disp)
        below_disp = here
        cut = centric.storey_shear.get(level.storey.id)
        shear = abs(float(np.asarray(cut)[d])) if cut is not None else 0.0
        plan = _plan(project, level.nodes)
        rows.append(
            StoreyCheckRow(
                name=level.storey.name or f"Storey {k + 1}",
                height=level.height,
                shear=shear,
                drift=drift,
                stiffness=shear / drift if drift > 0.0 else float("inf"),
                weight=float(data.weights[k]),
                dimension=float(np.ptp(plan[:, d])) if plan.size else 0.0,
                area=hull_area(plan) if project.ndm == 3 else 0.0,
                share=shear / base if base > 0.0 else 0.0,
            )
        )
    # Vertical load at and above each storey.
    if data.gravity is not None:
        for row, p in zip(rows, data.gravity, strict=True):
            row.gravity = float(p)
    else:
        running = 0.0
        for row in reversed(rows):
            running += row.weight
            row.gravity = running
    # Torsion, with the accidental eccentricity of the ±e cases.
    if project.ndm == 3:
        for k, level in enumerate(levels):
            ratios, disps, phis = [], [], []
            for case in eccentric or (centric,):
                drift_ratio, disp_ratio, phi = _torsion(project, level, case, d)
                if drift_ratio is not None:
                    ratios.append(drift_ratio)
                if disp_ratio is not None:
                    disps.append(disp_ratio)
                phis.append(phi)
            rows[k].torsion_ratio = max(ratios) if ratios else None
            if disps:
                rows[k].ax = min(max((max(disps) / 1.2) ** 2, 1.0), 3.0)
            if len(eccentric) == 2 and abs(phis[0] - phis[1]) > 0.0:
                rows[k].es_ratio = abs(settings.ratio * (phis[0] + phis[1]) / (phis[0] - phis[1]))
    # Stability.
    rnc = settings.code == "rnc07"
    amplification = settings.q * RNC07_OMEGA if rnc else 1.0
    for row in rows:
        if row.shear > 0.0 and row.height > 0.0:
            row.theta = row.gravity * amplification * row.drift / (row.shear * row.height)
    theta_limit = 0.08 if rnc else min(0.5 / (settings.beta * settings.cd), 0.25)

    out = DirectionChecks(
        axis=AXES[d],
        elf_case=elf_name,
        base_shear=base,
        rows=rows,
        theta_limit=theta_limit,
    )
    if not eccentric and project.ndm == 3:
        out.notes.append("No ±e cases: the torsion ratios are without accidental eccentricity.")
    if data.gravity is None:
        out.notes.append("No gravity case found: P is the seismic weight at and above each storey.")
    if settings.code == "rnc07":
        _rnc07(project, out, n)
    else:
        _asce_like(settings, out, n)
        if settings.code == "asce7_16":
            _redundancy(project, settings, out, levels, d)
    return out


def _vertical_exemption(rows: Sequence[StoreyCheckRow], category: str) -> str:
    """Why vertical types 1 and 2 do not apply (ASCE 7 12.3.2.2 exceptions, NSCM 5.4.3)."""
    n = len(rows)
    if n == 1:
        return "One storey (Exception 2)."
    if n == 2 and category in ("B", "C", "D"):
        return f"Two storeys in category {category} (Exception 2)."
    ratios = [r.drift_ratio for r in rows]
    if all(ratios[k] <= 1.3 * ratios[k + 1] for k in range(n - 2)):
        return "No storey drift ratio exceeds 130 % of the storey above (Exception 1)."
    return ""


def _asce_like(settings: StoreyCheckSettings, out: DirectionChecks, n: int) -> None:
    """ASCE 7 Tables 12.3-1 and 12.3-2 (torsion, vertical 1-3) and the NSCM tables."""
    nscm = settings.code == "nscm2021"
    rows = out.rows
    out.vertical_exempt = _vertical_exemption(rows, settings.category)
    for k, row in enumerate(rows):
        tags = row.irregularities
        ratio = row.torsion_ratio
        if ratio is not None and ratio > 1.4:
            tags.append("P1Ex" if nscm else "H1b")
        elif ratio is not None and ratio > 1.2:
            tags.append("P1" if nscm else "H1a")
        above = [r.stiffness for r in rows[k + 1 : k + 4]]
        if above and not out.vertical_exempt:
            k1 = above[0]
            avg3 = float(np.mean(above)) if len(above) == 3 else None
            if row.stiffness < 0.6 * k1 or (avg3 is not None and row.stiffness < 0.7 * avg3):
                tags.append("E3Ex" if nscm else "V1b")
            elif row.stiffness < 0.7 * k1 or (avg3 is not None and row.stiffness < 0.8 * avg3):
                tags.append("E1" if nscm else "V1a")
        if not out.vertical_exempt:
            for j in (k - 1, k + 1):
                if not 0 <= j < n:
                    continue
                roof_exempt = j == n - 1 and rows[j].weight < row.weight and k == n - 2
                if not roof_exempt and row.weight > 1.5 * rows[j].weight:
                    tags.append("E2" if nscm else "V2")
                    break
        for j in (k - 1, k + 1):
            if 0 <= j < n and row.dimension > 1.3 * rows[j].dimension > 0.0:
                tags.append("E3" if nscm else "V3")
                break
    # Ax multiplies the accidental torsion at every level once the structure has a
    # torsional irregularity (12.8.4.3, NSCM 9.7), in categories C to F.
    torsional = any(t in ("H1a", "H1b", "P1", "P1Ex") for row in rows for t in row.irregularities)
    if not torsional or settings.category not in ("C", "D", "E", "F"):
        for row in rows:
            row.ax = 1.0
    if nscm:
        plan = [
            0.8 if "P1Ex" in r.irregularities else 0.9 if "P1" in r.irregularities else 1.0
            for r in rows
        ]
        ea = [0.8 if {"E1", "E3Ex"} & set(r.irregularities) else 1.0 for r in rows]
        eb = [0.9 if {"E2", "E3"} & set(r.irregularities) else 1.0 for r in rows]
        out.plan_factor = min(plan, default=1.0)
        out.elevation_factor = min(ea, default=1.0) * min(eb, default=1.0)
        if any("E3Ex" in r.irregularities for r in rows) and settings.category in ("C", "D"):
            out.notes.append(
                "Extreme soft storey (3Ex) in category C or D: NSCM 5.4.3 requires removing it."
            )
    elif any("H1b" in r.irregularities for r in rows) and settings.category in ("E", "F"):
        out.notes.append(
            "Extreme torsional irregularity (1b) is not permitted in category E or F (12.3.3.1)."
        )
    elif any("V1b" in r.irregularities for r in rows) and settings.category in ("E", "F"):
        out.notes.append("Extreme soft storey (1b) is not permitted in category E or F (12.3.3.1).")


def _rnc07(project: Project, out: DirectionChecks, n: int) -> None:
    """RNC-07 Art. 23 a 7, 8, 10, 12 and c."""
    rows = out.rows
    failed: set[str] = set()
    strong = False
    for k, row in enumerate(rows):
        tags = row.irregularities
        top = k == n - 1
        if k > 0:
            below = rows[k - 1]
            if row.weight > 1.1 * below.weight or (not top and row.weight < 0.7 * below.weight):
                tags.append("A7")
            area_off = row.area > 1.1 * below.area or (not top and row.area < 0.7 * below.area)
            if project.ndm == 3 and below.area > 0.0 and area_off:
                tags.append("A8")
            if not top and below.stiffness > 0.0:
                if row.stiffness > 2.0 * below.stiffness:
                    tags.append("C2")
                    strong = True
                elif row.stiffness > 1.5 * below.stiffness:
                    tags.append("A10")
        if row.es_ratio is not None:
            if row.es_ratio > 0.2:
                tags.append("C1")
                strong = True
            elif row.es_ratio > 0.1:
                tags.append("A12")
        failed |= {t for t in tags if t.startswith("A")}
    failed |= {"A10" for r in rows if "C2" in r.irregularities}
    failed |= {"A12" for r in rows if "C1" in r.irregularities}
    if strong:
        out.regularity = "strongly_irregular"
    elif len(failed) >= 2:
        out.regularity = "irregular_two"
    elif failed:
        out.regularity = "irregular_one"
    else:
        out.regularity = "regular"
    if any(r.es_ratio is None for r in rows) and project.ndm == 3:
        out.notes.append("Without both ±e cases the static eccentricity es is not evaluated.")


def _redundancy(
    project: Project,
    settings: StoreyCheckSettings,
    out: DirectionChecks,
    levels: Sequence[StoreyLevel],
    d: int,
) -> None:
    """ASCE 7 §12.3.4 ρ in this direction."""
    if settings.redundancy != "auto":
        out.redundancy = float(settings.redundancy)
        out.redundancy_note = "As set in the storey check settings."
        return
    if settings.category in ("A", "B", "C"):
        out.redundancy = 1.0
        out.redundancy_note = f"Category {settings.category}: 12.3.4.1 item 1."
        return
    if any("H1b" in r.irregularities for r in out.rows):
        out.redundancy = 1.3
        out.redundancy_note = "Extreme torsional irregularity (1b): 12.3.4.2."
        return
    if project.ndm == 3:
        for row, level in zip(out.rows, levels, strict=True):
            if row.share > REDUNDANCY_SHARE:
                row.bays = perimeter_bays(project, level, d)
    plan_regular = not any("H1a" in r.irregularities for r in out.rows)
    counted = [r for r in out.rows if r.share > REDUNDANCY_SHARE]
    bays_ok = bool(counted) and all(r.bays is not None and min(r.bays) >= 2 for r in counted)
    if plan_regular and bays_ok:
        out.redundancy = 1.0
        out.redundancy_note = (
            "12.3.4.2 b: no torsional irregularity and at least two framed perimeter bays per "
            "side in every storey above 35 % of V (confirm plan types 2 to 5 and that the bays "
            "belong to the seismic force-resisting system)."
        )
    else:
        out.redundancy = 1.3
        why = "torsional irregularity" if not plan_regular else "fewer than two perimeter bays"
        out.redundancy_note = (
            f"12.3.4.2: {why}; 1.0 needs Table 12.3-3 shown to hold (set it in the settings)."
        )


def scale_check(
    settings: StoreyCheckSettings, axis: str, elf_shear: float, spectrum: SpectrumShear
) -> ScaleCheck:
    """Scale factor of a response spectrum case (ASCE 7 12.9.1.4.1, NSCM 8.2-14, RNC-07 33 a).

    The case's scale factor is multiplied by ``target / Vt`` when the modal
    shear falls short and kept otherwise, so whatever it already holds (``Ie /
    R`` on an elastic spectrum, ``g``, an earlier scaling) stays in it.
    """
    share = 0.8 if settings.code == "rnc07" else 1.0
    target = share * elf_shear
    current = spectrum.scale_factor
    if spectrum.shear > 0.0 and current > 0.0:
        needed = current * max(1.0, target / spectrum.shear)
    else:
        needed = current
    return ScaleCheck(
        axis=axis,
        case=spectrum.case,
        elf_shear=elf_shear,
        target=target,
        spectrum_shear=spectrum.shear,
        current=spectrum.scale_factor,
        needed=needed,
        direction=spectrum.direction,
    )


def storey_weights(
    project: Project, levels: Sequence[StoreyLevel], masses: Mapping[int, np.ndarray], g: float
) -> np.ndarray:
    """``(n_storeys, 2)``: g times the lateral mass of each level's joints along X and Y."""
    out = np.zeros((len(levels), 2))
    for k, level in enumerate(levels):
        for nid in level.nodes:
            mass = masses.get(nid)
            if mass is not None:
                out[k, 0] += g * float(mass[0])
                out[k, 1] += g * float(mass[1])
    del project
    return out


__all__ = [
    "AXES",
    "IRREGULARITY_LABELS",
    "NOT_EVALUATED",
    "REDUNDANCY_SHARE",
    "DirectionChecks",
    "LateralField",
    "ScaleCheck",
    "SpectrumShear",
    "StoreyCheckRow",
    "StoreyData",
    "direction_checks",
    "hull_area",
    "perimeter_bays",
    "scale_check",
    "storey_weights",
]
