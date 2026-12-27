"""Design → Mat Foundations: the soil under a mat of shells and its reinforcement.

The mat (:class:`~core.design.mat_model.MatDesign`) is the horizontal shells at
its elevation, on the area springs of Assign → Area Springs. The load sets are
those of Design → Footings.

* **Soil**, with every alternative of the service sets: the pressure of a joint
  is the stiffness of its springs times what it presses into them, against
  ``qa``; the share of the mat in contact; and the largest settlement.
* **Strips**, with the strength sets (13.3.4.1, Chapter 8). The shell moments
  across each strip give the bottom and the top bars, no less than 8.6.1.1 on
  each face. Moments count up to the face of the columns that stand on the strip
  (13.2.7.1).
* **One-way shear** from ``d`` past the columns (13.2.7.2), across the tributary
  width of each column line: a column strip and half of the middle strips beside
  it. Next to a column the shear is two-way, so a narrower cut would say little.
* **Two-way shear** at each column (:mod:`core.design.mat_foundation`). The load
  on the mat is what the columns above hand to the joint plus its joint loads.

An alternative adds up the cases of its combination. With compression-only
springs that is right only while the mat stays in contact, so a note asks for
the combination as one nonlinear case when it does not.

No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.design import slab
from opensees_studio.core.design.footing import flexural_strength
from opensees_studio.core.design.mat_foundation import (
    MatPunching,
    mat_punching,
    one_way_strength,
)
from opensees_studio.core.design.mat_model import MatColumnSpec, MatDesign
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.slab_model import SlabStripSpec
from opensees_studio.core.geometry.quadrature import quad_tributary_areas
from opensees_studio.core.labels import node_label
from opensees_studio.core.number_format import format_number
from opensees_studio.core.preloads import preload_history
from opensees_studio.core.storeys import elevation_tolerance
from opensees_studio.core.support_springs import AreaSpring, nodal_springs
from opensees_studio.core.units import UnitSystem, force_scale, length_scale, stress_scale
from opensees_studio.services.footings import footing_load_sets, load_alternatives
from opensees_studio.services.mat_strips import StripCuts, inside_lengths, mat_shells
from opensees_studio.services.slab_design import column_transfer
from opensees_studio.services.slab_strips import Strip

Alternative = tuple[str, dict[int, float]]

STATIONS = 61
"""Cuts along a strip, besides those at the faces of its columns."""
CONTACT = 1e-6
"""Pressure, as a share of the largest, below which a joint is not in contact."""


@dataclass
class SoilRow:
    """The soil under one service alternative (N, mm)."""

    load: str
    q_max: float
    q_min: float
    """Negative when linear springs pull the mat down."""
    contact: float
    """Share of the plan that presses on the soil."""
    settlement: float
    qa: float
    settlement_limit: float
    reaction: float

    @property
    def ratio(self) -> float:
        limits = [self.q_max / self.qa]
        if self.settlement_limit > 0.0:
            limits.append(self.settlement / self.settlement_limit)
        return max(limits)


@dataclass
class MatStripRow:
    strip: str
    face: str
    """``Bottom`` (sagging) or ``Top`` (hogging)."""
    station: float
    """From the start of the strip, project units."""
    mu: float
    load: str
    steel: slab.StripSteel
    phi_mn: float

    @property
    def spacing(self) -> float:
        return self.steel.width / self.steel.bars

    @property
    def ratio(self) -> float:
        return abs(self.mu) / self.phi_mn if self.phi_mn > 0.0 else math.inf


@dataclass
class MatShearRow:
    strip: str
    station: float
    vu: float
    phi_vc: float
    d: float
    load: str

    @property
    def ratio(self) -> float:
        return self.vu / self.phi_vc if self.phi_vc > 0.0 else math.inf


@dataclass
class MatPunchingRow:
    node_id: int
    label: str
    load: str
    column_load: float
    check: MatPunching

    @property
    def ratio(self) -> float:
        return self.check.ratio


@dataclass
class MatReport:
    design: MatDesign
    soil: list[SoilRow] = field(default_factory=list)
    strips: list[MatStripRow] = field(default_factory=list)
    shear: list[MatShearRow] = field(default_factory=list)
    punching: list[MatPunchingRow] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def concrete(self) -> float:
        """The largest ratio of the mat itself."""
        ratios = [r.ratio for r in self.strips]
        ratios += [r.ratio for r in self.shear]
        ratios += [r.ratio for r in self.punching]
        return max(ratios, default=0.0)

    @property
    def worst(self) -> float:
        return max([r.ratio for r in self.soil] + [self.concrete], default=0.0)


# ───────────────────────────── the mat in the model ─────────────────────────────
def mat_levels(project: Any) -> list[float]:
    """Elevations with flat shells on area springs, the lowest first."""
    on_soil = {s.element_id for s in project.area_springs}
    tol = elevation_tolerance(project)
    height = {n.id: float(n.coords[2]) for n in project.nodes}
    levels: list[float] = []
    for element in project.elements:
        if element.id not in on_soil:
            continue
        zs = [height[n] for n in element.nodes]
        if max(zs) - min(zs) <= tol and not any(abs(zs[0] - z) <= tol for z in levels):
            levels.append(zs[0])
    return sorted(levels)


def default_mat(project: Any, elevation: float | None = None) -> MatDesign:
    """The lowest mat on springs, with the thickness of its shells and its strips laid out."""
    units: UnitSystem = project.meta.units
    mm = length_scale(UnitSystem.SI_MM_N, units)
    mpa = stress_scale(UnitSystem.SI_MM_N, units)
    levels = mat_levels(project)
    z = elevation if elevation is not None else (levels[0] if levels else 0.0)
    thickness = _shell_thickness(project, mat_shells(project, z)) or 800.0 * mm
    strips, columns = mat_layout(project, z, 400.0 * mm)
    return MatDesign(
        elevation=z,
        thickness=thickness,
        cover_bottom=75.0 * mm,
        cover_top=50.0 * mm,
        bar_bottom=20.0 * mm,
        bar_top=20.0 * mm,
        fc=28.0 * mpa,
        fy=420.0 * mpa,
        allowable_pressure=0.15 * mpa,
        strips=strips,
        columns=columns,
    )


def _shell_thickness(project: Any, shells: Sequence[Any]) -> float | None:
    sections = {s.id: s for s in project.sections}
    for shell in shells:
        h = getattr(sections.get(getattr(shell, "section_id", -1)), "h", None)
        if h:
            return float(h)
    return None


def mat_joints(project: Any, elevation: float) -> dict[int, tuple[float, float]]:
    """Joints of the mat that take a column, or a load down or a moment of their own."""
    shells = mat_shells(project, elevation)
    on_mat = {n for e in shells for n in e.nodes}
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    found: set[int] = set()
    for element in project.elements:
        nodes = tuple(element.nodes)
        if len(nodes) != 2 or not on_mat.intersection(nodes):
            continue
        axis = coords[nodes[1]] - coords[nodes[0]]
        length = float(np.linalg.norm(axis))
        if length > 0.0 and abs(axis[2]) / length >= 0.9:
            found |= on_mat.intersection(nodes)
    for pattern in project.load_patterns:
        for load in getattr(pattern, "nodal_loads", []):
            if load.node_id in on_mat and (load.forces[2] or load.forces[3] or load.forces[4]):
                found.add(load.node_id)
    return {n: (float(coords[n][0]), float(coords[n][1])) for n in sorted(found)}


def _lines(values: list[float], tol: float) -> list[float]:
    lines: list[float] = []
    for v in sorted(values):
        if not lines or v - lines[-1] > tol:
            lines.append(v)
    return lines


def mat_layout(
    project: Any, elevation: float, column_size: float
) -> tuple[list[SlabStripSpec], list[MatColumnSpec]]:
    """Strips over the whole mat, edge to edge, and every column.

    A column strip runs along each column line, a quarter of the shorter span
    wide on each side (8.4.1.5) and out to the edge of the mat past the outer
    lines, and a middle strip fills each gap.
    """
    shells = mat_shells(project, elevation)
    joints = mat_joints(project, elevation)
    if not shells or not joints:
        return [], []
    coords = {n.id: n.coords for n in project.nodes}
    plan = np.array([[coords[n][0], coords[n][1]] for e in shells for n in e.nodes], dtype=float)
    low, high = plan.min(axis=0), plan.max(axis=0)
    tol = max(elevation_tolerance(project), 0.02 * float((high - low).max()))
    lines = [_lines([p[k] for p in joints.values()], tol) for k in (0, 1)]
    strips: list[SlabStripSpec] = []
    for axis, letter in ((0, "X"), (1, "Y")):
        along, across = lines[axis], lines[1 - axis]
        spans = [b - a for a, b in itertools.pairwise(along)] or [float(high[axis] - low[axis])]
        half = min(spans) / 4.0
        bands: list[tuple[str, float, float, float]] = []
        for k, line in enumerate(across):
            below = min(half, (line - across[k - 1]) / 4.0) if k else line - float(low[1 - axis])
            above = (
                min(half, (across[k + 1] - line) / 4.0)
                if k + 1 < len(across)
                else float(high[1 - axis]) - line
            )
            if bands and line - below - (bands[-1][1] + bands[-1][3]) > tol:
                gap0, gap1 = bands[-1][1] + bands[-1][3], line - below
                middle = (gap0 + gap1) / 2.0
                bands.append((f"MS {letter} {k}", middle, middle - gap0, gap1 - middle))
            bands.append((f"CS {letter} {k + 1}", line, below, above))
        for name, centre, below, above in bands:
            ends = [(float(low[axis]), centre), (float(high[axis]), centre)]
            start, end = ends if axis == 0 else [(c, s) for s, c in ends]
            # Left of a strip along +X is +Y; along +Y it is -X.
            left, right = (above, below) if axis == 0 else (below, above)
            strips.append(
                SlabStripSpec(
                    name=name, start=start, end=end, width_left=left, width_right=right,
                    kind="middle" if name.startswith("MS") else "column",
                )
            )  # fmt: skip
    columns = [MatColumnSpec(node_id=n, c_x=column_size, c_y=column_size) for n in joints]
    return strips, columns


# ───────────────────────────── loads and soil ─────────────────────────────
def joint_load(project: Any, case_id: int, node_id: int) -> np.ndarray:
    """The loads a static case puts straight on a joint, its preloads included."""
    cases = {c.id: c for c in project.analyses}
    case = cases.get(case_id)
    total = np.zeros(6)
    if case is None or not hasattr(case, "pattern_ids"):
        return total
    history = [case] if case.exclude_preload else [*preload_history(project.analyses, case), case]
    patterns = {p.id: p for p in project.load_patterns}
    series = {t.id: t for t in project.time_series}
    for step in history:
        factors = step.pattern_factors or [1.0] * len(step.pattern_ids)
        scale = step.n_steps * step.load_factor_increment
        for pid, factor in zip(step.pattern_ids, factors, strict=True):
            pattern = patterns.get(pid)
            slope = float(
                getattr(series.get(getattr(pattern, "time_series_id", 0)), "factor", 1.0) or 1.0
            )
            for load in getattr(pattern, "nodal_loads", []):
                if load.node_id == node_id:
                    total += scale * factor * slope * np.asarray(load.forces, dtype=float)
    return total


@dataclass(frozen=True)
class _Soil:
    """The spring bed under the mat, joint by joint (project units)."""

    nodes: list[int]
    direction: np.ndarray
    stiffness: np.ndarray
    area: np.ndarray
    one_sided: np.ndarray
    xy: np.ndarray

    def pressure(self, results: Mapping[int, Any], alt: Mapping[int, float]) -> np.ndarray:
        """Pressure on each joint's area, positive when the soil is pressed."""
        move = np.zeros((len(self.nodes), 3))
        for cid, factor in alt.items():
            disp = results[cid].node_disp
            for k, n in enumerate(self.nodes):
                if n in disp:
                    move[k] += factor * np.asarray(disp[n], dtype=float)[-1][:3]
        into = -(move * self.direction).sum(axis=1)
        q = self.stiffness * into / self.area
        out: np.ndarray = np.where(self.one_sided, np.maximum(q, 0.0), q)
        return out

    def settlement(self, results: Mapping[int, Any], alt: Mapping[int, float]) -> float:
        total = np.zeros(len(self.nodes))
        for cid, factor in alt.items():
            disp = results[cid].node_disp
            total += factor * np.array(
                [np.asarray(disp[n], dtype=float)[-1][2] if n in disp else 0.0 for n in self.nodes]
            )
        return float(max(-total.min(), 0.0))


def _soil(project: Any, shells: Sequence[Any]) -> _Soil | None:
    ids = {e.id for e in shells}
    springs = [s for s in project.area_springs if s.element_id in ids]
    if not springs:
        return None
    bed = _Bed(project, springs)
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    elements = {e.id: e for e in shells}
    area: dict[int, float] = {}
    for eid in {s.element_id for s in springs}:
        nodes = elements[eid].nodes
        for n, a in zip(nodes, quad_tributary_areas(np.array([coords[m] for m in nodes])),
                        strict=True):  # fmt: skip
            area[n] = area.get(n, 0.0) + float(a)
    # Vertical springs only: a horizontal one holds the mat against sliding.
    found = [s for s in nodal_springs(bed) if abs(s.direction[2]) > 0.7]
    if not found:
        return None
    return _Soil(
        nodes=[s.node_id for s in found],
        direction=np.array([s.direction for s in found]),
        stiffness=np.array([s.stiffness for s in found]),
        area=np.array([area[s.node_id] for s in found]),
        one_sided=np.array([s.behaviour != "both" for s in found]),
        xy=np.array([coords[s.node_id][:2] for s in found]),
    )


class _Bed:
    """The project with only the springs under the mat, for ``nodal_springs``."""

    def __init__(self, project: Any, springs: list[AreaSpring]) -> None:
        self.ndm = project.ndm
        self.nodes = project.nodes
        self.elements = project.elements
        self.area_springs = springs
        self.line_springs: list[Any] = []
        self.edge_springs: list[Any] = []


# ───────────────────────────── demands ─────────────────────────────
@dataclass
class _StripDemand:
    spec: SlabStripSpec
    stations: np.ndarray
    width: float
    columns: list[tuple[float, float]]
    """``(station, side along the strip)`` of the columns that stand on it."""
    moments: list[tuple[str, np.ndarray]]
    shears: list[tuple[str, np.ndarray]]
    parallel: list[int]
    """Of a tributary band: the strips that run its way (their bars cross the cut)."""


@dataclass
class _ColumnDemand:
    spec: MatColumnSpec
    label: str
    edges: tuple[float, float, float, float]
    loads: list[tuple[str, float, float, float, float]]
    """``(load set, load, moment X, moment Y, soil pressure)`` in N and mm."""


@dataclass
class _Demands:
    """Everything the check of one thickness needs; it does not depend on it."""

    soil: list[SoilRow]
    strips: list[_StripDemand]
    bands: list[_StripDemand]
    columns: list[_ColumnDemand]
    notes: list[str]


@dataclass(frozen=True)
class _Scales:
    length: float
    force: float
    stress: float


def _scales(units: UnitSystem) -> _Scales:
    si = UnitSystem.SI_MM_N
    return _Scales(length_scale(units, si), force_scale(units, si), stress_scale(units, si))


UPLIFT = (
    "Part of the mat pulls on the soil under service loads: the springs are linear. Make them "
    "compression only (Assign → Area Springs) and run again."
)
SUPERPOSED = (
    "Part of the mat lifts off and the combination adds up separate cases, which is not exact "
    "with compression-only springs: run the combination as one nonlinear static case."
)
NO_SHEAR = (
    "The shells report no transverse shear (thin-plate elements): the one-way shear was not "
    "checked. Use ShellMITC4."
)


def _demands(
    project: Any, results: Mapping[int, Any], settings: DesignSettings, design: MatDesign
) -> _Demands:
    s = _scales(project.meta.units)
    shells = mat_shells(project, design.elevation)
    if not shells:
        return _Demands([], [], [], [], ["No flat shells at this elevation."])
    service_sets, strength_sets, notes = footing_load_sets(project, settings)
    alternatives: list[list[Alternative]] = []
    for sets in (service_sets, strength_sets):
        found, skipped = load_alternatives(project, results, sets)
        if skipped:
            text = f"Not checked (no static results or no signed demands): {', '.join(skipped)}."
            if text not in notes:
                notes.append(text)
        alternatives.append(found)
    service, strength = alternatives
    if not service and not strength:
        return _Demands([], [], [], [], [*notes, "No load set with static results: run the cases."])
    soil = _soil(project, shells)
    if soil is None:
        notes.append("The mat has no area springs: the soil was not checked.")
    section = _shell_thickness(project, shells)
    if section is not None and abs(section - design.thickness) > 1e-3 * design.thickness:
        notes.append(
            f"The shells are {format_number(section)} thick and the design "
            f"{format_number(design.thickness)}: change the section and run again."
        )
    rows = _soil_rows(results, soil, service, design, s, notes) if soil is not None else []
    if soil is not None and bool(soil.one_sided.any()):
        for _label, alt in [*service, *strength]:
            if len(alt) > 1 and float(soil.pressure(results, alt).min()) <= 0.0:
                notes.append(SUPERPOSED)
                break
    strips = _strip_demands(project, results, design, design.strips, shells, strength, s)
    specs, parallel = _bands(design.strips)
    bands = _strip_demands(project, results, design, specs, shells, strength, s)
    for band, others in zip(bands, parallel, strict=True):
        band.parallel = others
    if bands and not any(v.any() for band in bands for _l, v in band.shears):
        notes.append(NO_SHEAR)
    columns = _column_demands(project, results, design, shells, strength, soil, s)
    return _Demands(rows, strips, bands, columns, notes)


def _soil_rows(
    results: Mapping[int, Any],
    soil: _Soil,
    service: list[Alternative],
    design: MatDesign,
    s: _Scales,
    notes: list[str],
) -> list[SoilRow]:
    rows = []
    for label, alt in service:
        q = soil.pressure(results, alt)
        top = float(q.max())
        pressed = float(soil.area[q > CONTACT * max(top, 0.0)].sum()) if top > 0.0 else 0.0
        rows.append(
            SoilRow(
                load=label,
                q_max=top * s.force / s.length**2,
                q_min=float(q.min()) * s.force / s.length**2,
                contact=pressed / float(soil.area.sum()),
                settlement=soil.settlement(results, alt) * s.length,
                qa=design.allowable_pressure * s.stress,
                settlement_limit=design.settlement_limit * s.length,
                reaction=float((q * soil.area).sum()) * s.force,
            )
        )
    if any(r.q_min < -CONTACT * max(r.q_max, 0.0) for r in rows):
        notes.append(UPLIFT)
    return rows


def _bands(strips: Sequence[SlabStripSpec]) -> tuple[list[SlabStripSpec], list[list[int]]]:
    """The column strips widened to halfway to the next one, and the strips parallel to each."""
    axes = []
    for spec in strips:
        run = np.subtract(spec.end, spec.start).astype(float)
        axes.append(run / float(np.linalg.norm(run)))
    bands, parallel = [], []
    for k, spec in enumerate(strips):
        same = [j for j in range(len(strips)) if abs(float(axes[j] @ axes[k])) > 0.999]
        if spec.kind != "column" and any(strips[j].kind == "column" for j in same):
            continue
        left = np.array([-axes[k][1], axes[k][0]])
        offsets = [
            float(np.subtract(strips[j].start, spec.start) @ left)
            for j in same
            if j != k and strips[j].kind == spec.kind
        ]
        above = [o / 2.0 for o in offsets if o > 0.0]
        below = [-o / 2.0 for o in offsets if o < 0.0]
        bands.append(
            spec.model_copy(
                update={
                    "width_left": max(min(above, default=0.0), spec.width_left),
                    "width_right": max(min(below, default=0.0), spec.width_right),
                }
            )
        )
        parallel.append(same)
    return bands, parallel


def _strip_demands(
    project: Any,
    results: Mapping[int, Any],
    design: MatDesign,
    specs: Sequence[SlabStripSpec],
    shells: Sequence[Any],
    strength: list[Alternative],
    s: _Scales,
) -> list[_StripDemand]:
    coords = {n.id: np.asarray(n.coords[:2], dtype=float) for n in project.nodes}
    out = []
    for spec in specs:
        strip = Strip(spec.name, spec.start, spec.end, spec.width_left, spec.width_right,
                      design.elevation)  # fmt: skip
        start = np.asarray(spec.start, dtype=float)
        axis = (np.asarray(spec.end, dtype=float) - start) / strip.length
        left = np.array([-axis[1], axis[0]])
        slack = 1e-6 * strip.length
        columns = []
        for column in design.columns:
            if column.node_id not in coords:
                continue
            offset = coords[column.node_id] - start
            across, along = float(offset @ left), float(offset @ axis)
            if not -spec.width_right - slack <= across <= spec.width_left + slack:
                continue
            # The side of the footprint seen along the strip.
            side = abs(axis[0]) * column.c_x + abs(axis[1]) * column.c_y
            columns.append((along, side))
        faces = [x + k * c / 2.0 for x, c in columns for k in (-1.0, 1.0)]
        stations = np.unique(
            np.clip([*np.linspace(0.0, strip.length, STATIONS), *faces], 0.0, strip.length)
        )
        cuts = StripCuts(project, shells, strip, stations)
        by_case: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        moments, shears = [], []
        for label, alt in strength:
            total_m, total_v = np.zeros(len(stations)), np.zeros(len(stations))
            for cid, factor in alt.items():
                if cid not in by_case:
                    by_case[cid] = cuts.forces(results[cid])
                total_m += factor * by_case[cid][0]
                total_v += factor * by_case[cid][1]
            moments.append((label, total_m * s.force * s.length))
            shears.append((label, total_v * s.force))
        out.append(
            _StripDemand(
                spec, stations * s.length, strip.width * s.length,
                [(x * s.length, c * s.length) for x, c in columns], moments, shears,
                [],
            )
        )  # fmt: skip
    return out


def _edge_distances(
    plans: np.ndarray, point: np.ndarray, reach: float
) -> tuple[float, float, float, float]:
    """From a point of the mat to its edge towards -X, +X, -Y and +Y."""
    out = []
    for direction in ((-1.0, 0.0), (1.0, 0.0), (0.0, -1.0), (0.0, 1.0)):
        d = np.array(direction)
        # A hair to each side: a ray along a mesh line would graze both rows of shells.
        side = 1e-7 * reach * np.array([-d[1], d[0]])
        out.append(
            max(
                float(inside_lengths(point + k * side, point + k * side + reach * d, plans).sum())
                for k in (-1.0, 1.0)
            )
        )
    return out[0], out[1], out[2], out[3]


def _column_demands(
    project: Any,
    results: Mapping[int, Any],
    design: MatDesign,
    shells: Sequence[Any],
    strength: list[Alternative],
    soil: _Soil | None,
    s: _Scales,
) -> list[_ColumnDemand]:
    coords = {n.id: np.asarray(n.coords[:2], dtype=float) for n in project.nodes}
    plans = np.array([[coords[n] for n in e.nodes] for e in shells])
    reach = 2.0 * float(np.ptp(plans.reshape(-1, 2), axis=0).max())
    pressures = [soil.pressure(results, alt) for _l, alt in strength] if soil is not None else []
    out = []
    for spec in design.columns:
        if spec.node_id not in coords:
            continue
        point = coords[spec.node_id]
        edges = _edge_distances(plans, point, reach)
        near = None
        if soil is not None:
            # The joints within the column and half the thickness past it, or the nearest.
            gap = np.abs(soil.xy - point)
            half = np.array([spec.c_x, spec.c_y]) / 2.0 + design.thickness / 2.0
            near = (gap <= half).all(axis=1)
            if not near.any():
                distance = np.hypot(gap[:, 0], gap[:, 1])
                near = distance <= distance.min() * (1.0 + 1e-6)
        by_case: dict[int, np.ndarray] = {}
        loads = []
        for k, (label, alt) in enumerate(strength):
            action = np.zeros(6)
            for cid, factor in alt.items():
                if cid not in by_case:
                    by_case[cid] = joint_load(project, cid, spec.node_id) - column_transfer(
                        project, results[cid], spec.node_id
                    )
                action += factor * by_case[cid]
            q = 0.0
            if soil is not None and near is not None:
                q = float((pressures[k][near] * soil.area[near]).sum() / soil.area[near].sum())
            loads.append(
                (
                    label,
                    -float(action[2]) * s.force,
                    float(action[4]) * s.force * s.length,
                    -float(action[3]) * s.force * s.length,
                    max(q, 0.0) * s.force / s.length**2,
                )
            )
        x0, x1, y0, y1 = (e * s.length for e in edges)
        label = node_label(project.node(spec.node_id))
        out.append(_ColumnDemand(spec, label, (x0, x1, y0, y1), loads))
    return out


# ───────────────────────────── the check ─────────────────────────────
def _check(design: MatDesign, demands: _Demands, s: _Scales, h: float) -> MatReport:
    """Every check of a mat ``h`` mm thick under ``demands``."""
    fc, fy = design.fc * s.stress, design.fy * s.stress
    bottom, top = design.bar_bottom * s.length, design.bar_top * s.length
    depth = {
        "Bottom": h - design.cover_bottom * s.length - bottom,
        "Top": h - design.cover_top * s.length - top,
    }
    area = {"Bottom": math.pi * bottom**2 / 4.0, "Top": math.pi * top**2 / 4.0}
    report = MatReport(design, soil=demands.soil, notes=list(demands.notes))
    d = min(depth.values())
    if d <= 0.0:
        report.notes.append("The covers leave no effective depth.")
        return report
    steel_ratios: list[float] = []
    for strip in demands.strips:
        x, width = strip.stations, strip.width
        clear = np.ones(len(x), dtype=bool)
        for along, side in strip.columns:
            clear &= np.abs(x - along) >= side / 2.0 * (1.0 - 1e-9)
        least = math.inf
        for face, sign in (("Bottom", 1.0), ("Top", -1.0)):
            best = (0.0, 0.0, "")
            for label, moments in strip.moments:
                values = np.where(clear, sign * moments, -np.inf)
                k = int(np.argmax(values))
                if values[k] > best[0]:
                    best = (float(values[k]), float(x[k]), label)
            steel = slab.strip_steel(
                sign * best[0], width, h, depth[face], fc, fy, area[face]
            )  # fmt: skip
            strength, _phi = flexural_strength(steel.bars * area[face], width, depth[face], fc, fy)
            report.strips.append(
                MatStripRow(strip.spec.name, face, best[1] / s.length, sign * best[0], best[2],
                            steel, strength)
            )  # fmt: skip
            least = min(least, steel.bars * area[face] / width)
        steel_ratios.append(least)
    for band in demands.bands:
        # The lighter face of the lightest strip across the cut: the moment may change sign.
        steel_width = min(steel_ratios[j] for j in band.parallel) * band.width
        phi_vc = one_way_strength(
            band.width, d, steel_width, fc, design.lam, keep_size_effect=design.size_effect
        )
        shear = _one_way(band, d)
        if shear is not None:
            station, vu, label = shear
            report.shear.append(
                MatShearRow(band.spec.name, station / s.length, vu, phi_vc, d, label)
            )
    for column in demands.columns:
        worst: MatPunchingRow | None = None
        for label, load, mx, my, q in column.loads:
            check = mat_punching(
                load=load, moment_x=mx, moment_y=my, pressure=q,
                cx=column.spec.c_x * s.length, cy=column.spec.c_y * s.length,
                h=h, d=depth["Bottom"] if load >= 0.0 else depth["Top"],
                edges=column.edges, fc=fc, lam=design.lam,
                keep_size_effect=design.size_effect,
            )  # fmt: skip
            if worst is None or check.ratio > worst.ratio:
                worst = MatPunchingRow(column.spec.node_id, column.label, label, load, check)
        if worst is not None:
            report.punching.append(worst)
    return report


def _one_way(strip: _StripDemand, d: float) -> tuple[float, float, str] | None:
    """``(station, Vu, load)`` of the largest shear at ``d`` or more from every column."""
    x = strip.stations
    sections = [a + k * (c / 2.0 + d) for a, c in strip.columns for k in (-1.0, 1.0)]
    points = np.array([*x, *[p for p in sections if x[0] <= p <= x[-1]]])
    clear = np.ones(len(points), dtype=bool)
    for along, side in strip.columns:
        clear &= np.abs(points - along) >= (side / 2.0 + d) * (1.0 - 1e-9)
    if not clear.any() or not any(v.any() for _l, v in strip.shears):
        return None
    best: tuple[float, float, str] | None = None
    for label, shears in strip.shears:
        values = np.where(clear, np.abs(np.interp(points, x, shears)), -1.0)
        k = int(np.argmax(values))
        if best is None or values[k] > best[1]:
            best = (float(points[k]), float(values[k]), label)
    return best


def check_mat(
    project: Any, results: Mapping[int, Any], settings: DesignSettings, design: MatDesign
) -> MatReport:
    """Every check of one mat."""
    s = _scales(project.meta.units)
    demands = _demands(project, results, settings, design)
    return _check(design, demands, s, design.thickness * s.length)


def check_mats(
    project: Any, results: Mapping[int, Any], settings: DesignSettings
) -> list[MatReport]:
    return [check_mat(project, results, settings, design) for design in settings.mats]


def needed_thickness(
    project: Any,
    results: Mapping[int, Any],
    settings: DesignSettings,
    design: MatDesign,
    *,
    step: float = 50.0,
    largest: float = 4000.0,
) -> float | None:
    """The thinnest mat (steps of 50 mm) whose concrete passes with the forces in memory.

    Project units; None when nothing was checked or ``largest`` is not enough. The
    forces change with the stiffness, so the section is changed and the model run
    again with it.
    """
    s = _scales(project.meta.units)
    demands = _demands(project, results, settings, design)
    if not demands.strips and not demands.columns:
        return None
    covers = max(design.cover_bottom, design.cover_top) * s.length
    # 150 mm of effective depth, the least of a shallow foundation (13.3.1.2).
    h = math.ceil((covers + 150.0) / step) * step
    while h <= largest:
        report = _check(design, demands, s, h)
        if 0.0 < report.concrete <= settings.ratio_limit:
            return h / s.length
        h += step
    return None


# ───────────────────────────── tables ─────────────────────────────
SOIL_HEADERS = ["Load", "q,max", "q,min", "qa", "In contact", "Settlement", "ΣR", "Ratio"]
STRIP_HEADERS = [
    "Strip", "Face", "Station", "Mu", "As req", "As min", "Bars", "Spacing", "φMn", "Ratio", "Load",
]  # fmt: skip
SHEAR_HEADERS = ["Strip", "Station", "Vu", "d", "φVc", "Ratio", "Load"]
PUNCHING_HEADERS = [
    "Column", "Pu", "Vu", "Mu,x", "Mu,y", "Sides", "b0", "vu", "φvc", "Ratio", "Load",
]  # fmt: skip


def soil_rows(report: MatReport, units: UnitSystem) -> list[list[str]]:
    s = _scales(units)
    pressure = s.force / s.length**2
    return [
        [
            r.load,
            *(format_number(v / pressure) for v in (r.q_max, r.q_min, r.qa)),
            f"{100.0 * r.contact:.0f} %",
            format_number(r.settlement / s.length),
            format_number(r.reaction / s.force),
            format_number(r.ratio),
        ]
        for r in report.soil
    ]


def strip_rows(report: MatReport, units: UnitSystem) -> list[list[str]]:
    s = _scales(units)
    moment, area = s.force * s.length, s.length**2
    return [
        [
            r.strip, r.face, format_number(r.station), format_number(r.mu / moment),
            format_number(r.steel.required / area), format_number(r.steel.minimum / area),
            str(r.steel.bars), format_number(r.spacing / s.length),
            format_number(r.phi_mn / moment), format_number(r.ratio), r.load,
        ]
        for r in report.strips
    ]  # fmt: skip


def shear_rows(report: MatReport, units: UnitSystem) -> list[list[str]]:
    s = _scales(units)
    return [
        [
            r.strip, format_number(r.station), format_number(r.vu / s.force),
            format_number(r.d / s.length), format_number(r.phi_vc / s.force),
            format_number(r.ratio), r.load,
        ]
        for r in report.shear
    ]  # fmt: skip


def punching_rows(report: MatReport, units: UnitSystem) -> list[list[str]]:
    s = _scales(units)
    moment = s.force * s.length
    return [
        [
            r.label, format_number(r.column_load / s.force), format_number(r.check.vu / s.force),
            format_number(r.check.mx / moment), format_number(r.check.my / moment),
            str(sum(r.check.section.sides)), format_number(r.check.section.b0 / s.length),
            format_number(r.check.stress / s.stress), format_number(r.check.phi_vc / s.stress),
            format_number(r.ratio), r.load,
        ]
        for r in report.punching
    ]  # fmt: skip


__all__ = [
    "PUNCHING_HEADERS",
    "SHEAR_HEADERS",
    "SOIL_HEADERS",
    "STRIP_HEADERS",
    "MatPunchingRow",
    "MatReport",
    "MatShearRow",
    "MatStripRow",
    "SoilRow",
    "check_mat",
    "check_mats",
    "default_mat",
    "joint_load",
    "mat_joints",
    "mat_layout",
    "mat_levels",
    "needed_thickness",
    "punching_rows",
    "shear_rows",
    "soil_rows",
    "strip_rows",
]
