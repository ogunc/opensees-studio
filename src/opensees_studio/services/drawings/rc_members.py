"""What the concrete sheets draw: continuous beams and column types, from the designed bars.

Design → Concrete Reinforcement Design saves the bars of each RC member
(``ConcreteDesign.members``); this module groups them for the drawings, in
millimetres, without drawing anything:

* a **continuous beam** is the run of designed beams along one plan line at one
  level whose spans share their joints; identical runs (same spans, section and
  bars) are one type, marked ``V-1``, ``V-2`` … and listed with every line and
  level where they occur;
* a **column type** is every designed column with the same section and the same
  bars and ties, marked ``C-1``, ``C-2`` …, with the grid intersections and the
  levels where it stands.

The development lengths are those of ACI 318-19: straight bars by the simplified
expressions of 25.4.2.3 (clear spacing at least db, stirrups at least the
minimum, ψe = 1, ψg by fy, ψt = 1.3 for top bars), standard 90° hooks by
25.4.3.1 (ψe = ψo = 1, ψr = 1.6 as without confining ties, ψc by f'c), or by
18.8.5.1 in a special moment frame. With ACI 318-25 the hook of 25.4.3.1 is that of
:func:`core.design.footing.hooked_development_length`. Lap splices are class B, 1.3 ld (25.5.2).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from opensees_studio.core.design.footing import hooked_development_length
from opensees_studio.core.design.rc_detail_model import RcBeamDetail, RcColumnDetail
from opensees_studio.core.design.rc_shapes import RectGeometry
from opensees_studio.core.design.settings import ConcreteDesign
from opensees_studio.core.drawings.framing import plan_levels, plan_system
from opensees_studio.core.grid_view import default_window
from opensees_studio.core.i18n import resource
from opensees_studio.core.units import UnitSystem, length_scale
from opensees_studio.services.rc_detail_sections import bar
from opensees_studio.services.rc_frame_geometry import RcFrame, rc_frame

_TEXT = resource("es_drawings")
"""Its Spanish words, data (``data/i18n/es_drawings.json``)."""

ROUND = 50.0
"""Bar lengths are rounded up to this many millimetres."""


def round_up(length: float, step: float = ROUND) -> float:
    return math.ceil(length / step - 1e-9) * step


@dataclass(frozen=True)
class Development:
    """Development lengths of one bar size, mm."""

    bar: str
    diameter: float
    ld_bottom: float
    ld_top: float
    ldh: float
    hook: float
    """Length of the 90° hook's tail, 12 db (25.3.1)."""

    @property
    def lap_bottom(self) -> float:
        return round_up(1.3 * self.ld_bottom)

    @property
    def lap_top(self) -> float:
        return round_up(1.3 * self.ld_top)


def development(
    name: str,
    diameter: float,
    fc_mpa: float,
    fy_mpa: float,
    special: bool,
    code: str = "ACI 318-19",
) -> Development:
    """ld (25.4.2.3, simplified), ldh (25.4.3.1 or 18.8.5.1) of a bar of ``diameter`` mm."""
    root = math.sqrt(min(fc_mpa, 70.0))  # 25.4.1.4: √f'c ≤ 8.3 MPa
    psi_g = 1.0 if fy_mpa <= 420.0 + 1e-6 else 1.15 if fy_mpa <= 550.0 + 1e-6 else 1.3
    divisor = 2.1 if diameter <= 20.0 else 1.7
    ld = fy_mpa * psi_g / (divisor * root) * diameter
    ld_bottom = round_up(max(ld, 300.0))
    ld_top = round_up(max(1.3 * ld, 300.0))
    if special:
        ldh = fy_mpa * diameter / (5.4 * root)
    elif code == "ACI 318-25":
        ldh = hooked_development_length(diameter, fc_mpa, fy_mpa, code=code)
    else:
        psi_c = min(1.0, fc_mpa / 105.0 + 0.6)
        ldh = fy_mpa * psi_c * 1.6 / (23.0 * root) * diameter**1.5
    ldh = round_up(max(ldh, 8.0 * diameter, 150.0))
    return Development(name, diameter, ld_bottom, ld_top, ldh, round_up(12.0 * diameter, 10.0))


@dataclass
class Span:
    """One designed beam of a run, oriented along the run (i on the left)."""

    element_id: int
    start: float
    """Distance of its left joint from the run's first joint, mm."""
    length: float
    """Joint to joint, mm."""
    left_column: float
    """Depth along the beam of the column at the left joint (0 without a column), mm."""
    right_column: float
    top: tuple[tuple[int, str], tuple[int, str], tuple[int, str]]
    """(n, bar) at the left end, the middle, the right end."""
    bottom: tuple[tuple[int, str], tuple[int, str], tuple[int, str]]
    stirrup: str
    legs: int
    spacing_end: float
    spacing_middle: float
    end_length: float
    side: tuple[int, str] | None = None
    """Torsion bars on each side face."""

    def signature(self) -> tuple[Any, ...]:
        return (
            round(self.length),
            round(self.left_column),
            round(self.right_column),
            self.top,
            self.bottom,
            self.stirrup,
            self.legs,
            round(self.spacing_end),
            round(self.spacing_middle),
            round(self.end_length),
            self.side,
        )


@dataclass
class BeamRun:
    """A continuous beam: designed spans along one line at one level."""

    direction: str
    line: str
    level: str
    b: float
    h: float
    cover: float
    section: str
    spans: list[Span]
    axes: list[str]
    """The grid line at each joint ('' where none)."""
    mark: str = ""
    places: list[str] = field(default_factory=list)
    hf: float = 0.0
    """Flange thickness of a T or an L, mm (0: a rectangle)."""
    overhangs: tuple[float, float] = (0.0, 0.0)
    flange_on_top: bool = True

    def signature(self) -> tuple[Any, ...]:
        return (
            round(self.b),
            round(self.h),
            round(self.cover),
            round(self.hf),
            tuple(round(o) for o in self.overhangs),
            self.flange_on_top,
            tuple(s.signature() for s in self.spans),
        )

    @property
    def length(self) -> float:
        return sum(s.length for s in self.spans)


def supported_bars(count: int, length: float, diameter: float) -> list[int]:
    """Which of ``count`` bars evenly along a face of ``length`` (centre to centre of the
    corner bars) need a tie leg: the corners, every other bar, and any bar more than
    150 mm clear from a supported one (ACI 318-19 25.7.2.3)."""
    if count <= 2:
        return list(range(count))
    pitch = length / (count - 1)
    supported = set(range(count))
    if pitch - diameter <= 150.0 + 1e-6:
        for k in range(1, count - 1):
            if k - 1 in supported and k + 1 in supported:
                supported.discard(k)
    return sorted(supported)


@dataclass
class ColumnType:
    mark: str
    section: str
    b: float
    """Along local z, mm."""
    h: float
    """Along local y, mm."""
    detail: RcColumnDetail
    cover: float
    places: list[str] = field(default_factory=list)
    levels: list[str] = field(default_factory=list)
    clear_height: float = 0.0
    """The smallest clear height of its columns, mm."""
    elements: list[int] = field(default_factory=list)
    """Every column of this type."""

    def legs(self, drawing: ConcreteDrawing) -> tuple[list[int], list[int]]:
        """Bars with a tie leg on a ±y face (along z) and on a ±z face (along y, corners in).

        The design's legs, raised where 25.7.2.3 needs more support.
        """
        detail = self.detail
        if detail.n_round is not None:
            return [0, 1], [0, 1]  # a circular tie crosses any diameter twice
        d = drawing.developments[detail.bar].diameter
        inner_b = self.b - 2.0 * self.cover - d
        inner_h = self.h - 2.0 * self.cover - d
        along_z = _spread(supported_bars(detail.n_top, inner_b, d), detail.legs, detail.n_top)
        n_y = detail.n_side + 2
        legs_z = detail.legs_z if detail.legs_z is not None else detail.legs
        along_y = _spread(supported_bars(n_y, inner_h, d), legs_z, n_y)
        return along_z, along_y


def _spread(required: list[int], legs: int, count: int) -> list[int]:
    """``required`` bars, plus evenly spread ones until there are ``legs``."""
    chosen = set(required)
    if legs > len(chosen):
        for p in np.linspace(0, count - 1, legs):
            if len(chosen) >= legs:
                break
            chosen.add(round(float(p)))
        k = 0
        while len(chosen) < min(legs, count):
            chosen.add(k)
            k += 1
    return sorted(chosen)


@dataclass
class ConcreteDrawing:
    beams: list[BeamRun]
    """One per type."""
    columns: list[ColumnType]
    fc_mpa: float
    fy_mpa: float
    special: bool
    developments: dict[str, Development]
    units: UnitSystem
    frame: RcFrame
    code: str = "ACI 318-19"


def _concrete(project: Any) -> ConcreteDesign | None:
    design = getattr(project, "design", None)
    concrete = getattr(design, "concrete", None) if design is not None else None
    return concrete if concrete is not None and concrete.members else None


def has_concrete_details(project: Any) -> bool:
    return _concrete(project) is not None and project.ndm == 3


def _grid(project: Any) -> tuple[list[tuple[str, float]], list[tuple[str, float]]]:
    system = plan_system(project)
    if system is None:
        return [], []
    xs = [(line.id, float(line.ordinate)) for line in system.grid.x_grid_lines]
    ys = [(line.id, float(line.ordinate)) for line in system.grid.y_grid_lines]
    return xs, ys


def _name(lines: list[tuple[str, float]], value: float, window: float) -> str:
    for name, ordinate in lines:
        if abs(ordinate - value) <= window:
            return name
    return ""


def _level(levels: list[tuple[str, float]], z: float, window: float) -> str:
    for name, elevation in levels:
        if abs(elevation - z) <= window:
            return name
    return f"Z = {z:g}"


def _runs(project: Any, frame: RcFrame, details: dict[int, Any], mm: float) -> list[BeamRun]:
    units = project.meta.units
    window = default_window(units)
    xs, ys = _grid(project)
    levels = plan_levels(project)
    groups: dict[tuple[str, float, float], list[int]] = {}
    for eid, member in frame.members.items():
        if member.kind != "beam" or not isinstance(details.get(eid), RcBeamDetail):
            continue
        i = np.asarray(project.node(member.element.nodes[0]).coords, float)
        across = 1 if member.direction == "X" else 0
        key = (member.direction, round(float(i[across]) / window), round(float(i[2]) / window))
        groups.setdefault(key, []).append(eid)
    runs: list[BeamRun] = []
    for (direction, _line, _z), ids in sorted(groups.items()):
        along = 0 if direction == "X" else 1

        def ends(eid: int, along: int = along) -> tuple[float, float]:
            a, b = (project.node(n).coords[along] for n in frame.members[eid].element.nodes[:2])
            return (min(a, b), max(a, b))

        ids.sort(key=lambda e: ends(e)[0])
        chains: list[list[int]] = []
        for eid in ids:
            if chains and abs(ends(chains[-1][-1])[1] - ends(eid)[0]) <= window:
                chains[-1].append(eid)
            else:
                chains.append([eid])
        for chain in chains:
            runs.append(_run(project, frame, details, chain, direction, along, xs, ys, levels, mm))
    return runs


def _column_depth(frame: RcFrame, node: int, axis: np.ndarray) -> float:
    joint = frame.joints.get(node)
    if joint is None:
        return 0.0
    return max((frame.members[c].depth_along(axis) for c in joint.below + joint.above), default=0.0)


def _run(
    project: Any,
    frame: RcFrame,
    details: dict[int, Any],
    chain: list[int],
    direction: str,
    along: int,
    xs: list[tuple[str, float]],
    ys: list[tuple[str, float]],
    levels: list[tuple[str, float]],
    mm: float,
) -> BeamRun:
    window = default_window(project.meta.units)
    first = frame.members[chain[0]]
    spans: list[Span] = []
    axes: list[str] = []
    origin = None
    for eid in chain:
        member = frame.members[eid]
        detail: RcBeamDetail = details[eid]
        n_i, n_j = member.element.nodes[:2]
        ci, cj = project.node(n_i).coords, project.node(n_j).coords
        forward = cj[along] >= ci[along]
        left, right = (n_i, n_j) if forward else (n_j, n_i)
        start_coord = min(ci[along], cj[along])
        if origin is None:
            origin = start_coord
        top = tuple((g.n, g.bar) for g in detail.top)
        bottom = tuple((g.n, g.bar) for g in detail.bottom)
        if not forward:
            top, bottom = top[::-1], bottom[::-1]
        spans.append(
            Span(
                eid,
                (start_coord - origin) / mm,
                member.length / mm,
                _column_depth(frame, left, member.axis) / mm,
                _column_depth(frame, right, member.axis) / mm,
                top,  # type: ignore[arg-type]
                bottom,  # type: ignore[arg-type]
                detail.stirrup,
                detail.legs,
                detail.spacing_end / mm,
                detail.spacing_middle / mm,
                detail.end_length / mm,
                (detail.side.n, detail.side.bar) if detail.side is not None else None,
            )
        )
        lines = xs if direction == "X" else ys
        if not axes:
            axes.append(_name(lines, project.node(left).coords[along], window))
        axes.append(_name(lines, project.node(right).coords[along], window))
    coords = project.node(first.element.nodes[0]).coords
    line = _name(ys if direction == "X" else xs, coords[1 if direction == "X" else 0], window)
    level = _level(levels, coords[2], window)
    detail0: RcBeamDetail = details[chain[0]]
    geometry = first.geometry
    flange: dict[str, Any] = {}
    if isinstance(geometry, RectGeometry) and geometry.flanged:
        flange = {
            "hf": geometry.hf / mm,
            "overhangs": (geometry.overhangs[0] / mm, geometry.overhangs[1] / mm),
            "flange_on_top": (geometry.flange_side > 0) == detail0.top_is_positive_y,
        }
    return BeamRun(
        direction,
        line,
        level,
        geometry.b / mm,
        geometry.h / mm,
        detail0.cover / mm,
        first.name.split(" (")[0],
        spans,
        axes,
        **flange,
    )


def _columns(project: Any, frame: RcFrame, details: dict[int, Any], mm: float) -> list[ColumnType]:
    window = default_window(project.meta.units)
    xs, ys = _grid(project)
    levels = plan_levels(project)
    types: dict[tuple[Any, ...], ColumnType] = {}
    for eid, member in sorted(frame.members.items()):
        detail = details.get(eid)
        if member.kind != "column" or not isinstance(detail, RcColumnDetail):
            continue
        key = (
            member.name.split(" (")[0],
            round(member.geometry.b / mm),
            round(member.geometry.h / mm),
            detail.model_dump_json(exclude={"element_id"}),
        )
        if key not in types:
            types[key] = ColumnType(
                "",
                key[0],
                member.geometry.b / mm,
                member.geometry.h / mm,
                detail,
                detail.cover / mm,
                clear_height=math.inf,
            )
        ctype = types[key]
        ctype.elements.append(eid)
        bottom, top = frame.column_ends(eid)
        x, y, _z = project.node(bottom).coords
        place = (_name(xs, x, window) + _name(ys, y, window)) or f"({x:g}, {y:g})"
        if place not in ctype.places:
            ctype.places.append(place)
        level = _level(levels, project.node(top).coords[2], window)
        if level not in ctype.levels:
            ctype.levels.append(level)
        ctype.clear_height = min(ctype.clear_height, frame.column_clear_height(eid) / mm)
    out = list(types.values())
    for k, ctype in enumerate(out, start=1):
        ctype.mark = f"C-{k}"
    return out


def concrete_drawing(project: Any) -> ConcreteDrawing | None:
    """The beams and columns the concrete sheets draw, or None without designed bars."""
    concrete = _concrete(project)
    if concrete is None or project.ndm != 3:
        return None
    units = project.meta.units
    mm = length_scale(UnitSystem.SI_MM_N, units)
    frame = rc_frame(project, concrete)
    details = {d.element_id: d for d in concrete.members}
    if not any(eid in frame.members for eid in details):
        return None
    runs = _runs(project, frame, details, mm)
    typed: dict[tuple[Any, ...], BeamRun] = {}
    for run in runs:
        place = _TEXT["axis_level"].format(run.line or "?", run.level)
        if run.axes[0] or run.axes[-1]:
            place += f" ({run.axes[0]}-{run.axes[-1]})"
        found = typed.setdefault(run.signature(), run)
        found.places.append(place)
    beams = list(typed.values())
    for k, run in enumerate(beams, start=1):
        run.mark = f"V-{k}"
    columns = _columns(project, frame, details, mm)
    any_member = next(iter(frame.members.values()))
    rc = any_member.rc
    fc_mpa, fy_mpa = rc.fc / rc.mpa, rc.fy / rc.mpa
    special = concrete.frame_system == "special"
    sizes: set[str] = set()
    for run in beams:
        for span in run.spans:
            sizes |= {b for _n, b in (*span.top, *span.bottom) if _n}
            if span.side is not None:
                sizes.add(span.side[1])
    for ctype in columns:
        sizes.add(ctype.detail.bar)
    developments = {
        name: development(
            name, bar(name, units).diameter / mm, fc_mpa, fy_mpa, special, concrete.code
        )
        for name in sorted(sizes, key=lambda n: bar(n, units).diameter)
    }
    return ConcreteDrawing(
        beams, columns, fc_mpa, fy_mpa, special, developments, units, frame, concrete.code
    )


__all__ = [
    "BeamRun",
    "ColumnType",
    "ConcreteDrawing",
    "Development",
    "Span",
    "concrete_drawing",
    "development",
    "has_concrete_details",
    "round_up",
    "supported_bars",
]
