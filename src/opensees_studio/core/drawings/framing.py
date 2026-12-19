"""Sheets S-1xx (framing plan per level), S-2xx (elevation per grid line), S-6xx (members).

What each view shows, in millimetres on the view's own plane, without drawing
it: the members as single lines with their designation (the section's name),
the column marks of a plan, the grid lines across the view, the levels of an
elevation and the supports. :mod:`services.drawings.framing` draws it.

* **Plans** are one per storey (Define → Storeys) or, without storeys, one per
  Z grid line above the base. A plan shows the horizontal members at its level,
  the members sloping less than :data:`PLAN_SLOPE` between the level below and
  this one (a roof's rafters and braces), and the horizontal members framing
  into those (its purlins); a member steeper than that (a wall brace) and a
  horizontal one that only meets columns (a girt) belong to the elevations. A
  column is marked where it reaches the level from below. The top plan reaches
  everything above the level below it, so a roof over the last storey is drawn.
  The grid lines are those of the first Cartesian coordinate system that has
  X and Y lines, and the view is in that system's axes.
* **Elevations** are one per X or Y grid line of every Cartesian system that
  has members on it (the members whose joints all lie within 50 mm of the
  line, as View → Grid Line View finds them). A 2D model has one elevation, its
  X-Z plane.
* **Member schedule**: designation, grade (the material's name), count, length
  and weight per designation and grade, from the sections' unit weight.

No Qt, no ezdxf.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from opensees_studio.core.drawings.general_notes import PENDING, stress_text
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.grid_view import GridLineRef, default_window, objects_on_line
from opensees_studio.core.i18n import resource
from opensees_studio.core.self_weight import (
    TRUSS_CLASSES,
    truss_weight_per_length,
    weight_per_length,
)
from opensees_studio.core.storeys import base_elevation, sorted_storeys
from opensees_studio.core.units import (
    UnitSystem,
    length_scale,
    metres_per_unit,
    newtons_per_unit,
)

_TEXT = resource("es_drawings")
"""Its Spanish words, data (``data/i18n/es_drawings.json``)."""

PLAN_SLOPE = 0.5
"""Rise over run up to which a member is drawn in a plan (about 26.6°)."""
VERTICAL = 0.01
"""A member whose horizontal length is below this fraction of its length is a column."""
STANDARD_GRAVITY = 9.80665
MAX_PER_SERIES = 99
"""NCS numbers a series S-101 … S-199."""
SCHEDULE_TITLE = "Cuadro de miembros"


@dataclass(frozen=True)
class Bar:
    """A member (or collinear members of one designation) in a view, in mm."""

    start: tuple[float, float]
    end: tuple[float, float]
    label: str
    kind: str
    """``"column"``, ``"beam"`` or ``"brace"`` (its layer)."""

    @property
    def length(self) -> float:
        return math.dist(self.start, self.end)


@dataclass(frozen=True)
class ColumnMark:
    at: tuple[float, float]
    label: str


@dataclass(frozen=True)
class Axis:
    """A grid line across the view: a vertical line at x = ``at``, or horizontal at y."""

    label: str
    at: float
    vertical: bool


@dataclass(frozen=True)
class Level:
    name: str
    elevation: float
    """In metres, as the level tags print it."""
    y: float
    """Height in the view, mm."""


@dataclass(frozen=True)
class Support:
    at: tuple[float, float]
    fixed: bool


@dataclass
class FramingView:
    sheet: str
    title: str
    kind: str
    """``"plan"`` or ``"elevation"``."""
    bars: list[Bar] = field(default_factory=list)
    columns: list[ColumnMark] = field(default_factory=list)
    axes: list[Axis] = field(default_factory=list)
    levels: list[Level] = field(default_factory=list)
    supports: list[Support] = field(default_factory=list)
    outline: list[tuple[float, float]] = field(default_factory=list)
    """Other points the view must hold (a foundation plan's footing corners)."""

    def extents(self) -> tuple[float, float, float, float]:
        """(xmin, ymin, xmax, ymax) of the members, columns, supports and outline, mm."""
        xs: list[float] = []
        ys: list[float] = []
        for bar in self.bars:
            xs += [bar.start[0], bar.end[0]]
            ys += [bar.start[1], bar.end[1]]
        for point in [c.at for c in self.columns] + [s.at for s in self.supports] + self.outline:
            xs.append(point[0])
            ys.append(point[1])
        if not xs:
            return (0.0, 0.0, 0.0, 0.0)
        return (min(xs), min(ys), max(xs), max(ys))


@dataclass(frozen=True)
class ScheduleRow:
    designation: str
    grade: str
    count: int
    length: float
    """Total, m."""
    unit_weight: float | None
    """kg/m, None when the section has no unit weight."""

    @property
    def weight(self) -> float | None:
        return None if self.unit_weight is None else self.unit_weight * self.length


@dataclass
class Schedule:
    rows: list[ScheduleRow] = field(default_factory=list)
    undefined: list[str] = field(default_factory=list)

    @property
    def total_weight(self) -> float:
        return sum(row.weight or 0.0 for row in self.rows)


@dataclass(frozen=True)
class _Member:
    element: Any
    a: tuple[float, float, float]
    b: tuple[float, float, float]
    label: str
    grade: str | None


def _mm(units: UnitSystem) -> float:
    return length_scale(units, UnitSystem.SI_MM_N)


def _label(project: Any, element: Any, sections: dict[int, Any], mm: float) -> str:
    if isinstance(element, FRAME_ELEMENT_CLASSES):
        section = sections.get(getattr(element, "section_id", -1))
        if section is not None:
            if _fibre_of(section, sections) is not None:
                return str(section.name).split(ELASTIC_TWIN)[0]
            return section.name or f"SEC {section.id}"
        area = getattr(element, "A", None)
        return f"A = {area * mm * mm:.0f} mm²" if area else "-"
    return f"A = {element.area * mm * mm:.0f} mm²"


ELASTIC_TWIN = " (elastic"
"""The Concrete Section Wizard names a fibre section's elastic twin ``<name> (elastic, …)``."""


def _fibre_of(section: Any, sections: dict[int, Any]) -> Any | None:
    """The fibre section an elastic twin stands for (by the wizard's name), if any."""
    name = getattr(section, "name", "") or ""
    if ELASTIC_TWIN not in name:
        return None
    stem = name.split(ELASTIC_TWIN)[0]
    return next(
        (s for s in sections.values() if getattr(s, "patches", None) and s.name == stem), None
    )


def _concrete_grade(fibre: Any, materials: dict[int, Any], units: UnitSystem) -> str | None:
    """``CONCRETO f'c = …`` of a fibre section: the least f'c of its patches."""
    strengths = [
        abs(float(fpc))
        for patch in fibre.patches
        if (fpc := getattr(materials.get(patch.material_id), "fpc", None)) is not None
    ]
    if not strengths:
        return None
    return f"CONCRETO f'c = {stress_text(min(strengths), units)}"


def _grade(
    element: Any,
    sections: dict[int, Any],
    materials: dict[int, Any],
    units: UnitSystem = UnitSystem.SI_M_N,
) -> str | None:
    section = sections.get(getattr(element, "section_id", -1))
    material_id = getattr(section, "material_id", None) if section is not None else None
    if material_id is None and section is not None:
        fibre = section if getattr(section, "patches", None) else _fibre_of(section, sections)
        if fibre is not None:
            grade = _concrete_grade(fibre, materials, units)
            if grade is not None:
                return grade
    if material_id is None:
        material_id = getattr(element, "material_id", None)
    material = materials.get(material_id) if material_id is not None else None
    if material is None:
        return None
    return material.name or f"MAT {material.id}"


def members(project: Any) -> list[_Member]:
    """The frames and trusses of ``project`` with their end points (model units)."""
    nodes = {n.id: n for n in project.nodes}
    sections = {s.id: s for s in project.sections}
    materials = {m.id: m for m in project.materials}
    mm = _mm(project.meta.units)
    out = []
    for element in project.elements:
        if not isinstance(element, FRAME_ELEMENT_CLASSES + TRUSS_CLASSES):
            continue
        ends = [nodes.get(nid) for nid in element.nodes]
        if len(ends) != 2 or ends[0] is None or ends[1] is None:
            continue
        a = tuple(float(v) for v in ends[0].coords)
        b = tuple(float(v) for v in ends[1].coords)
        out.append(
            _Member(
                element,
                (a[0], a[1], a[2]),
                (b[0], b[1], b[2]),
                _label(project, element, sections, mm),
                _grade(element, sections, materials, project.meta.units),
            )
        )
    return out


def _kind(a: Iterable[float], b: Iterable[float]) -> str:
    """Column, beam or brace from the direction in world axes (Z up)."""
    ax, ay, az = a
    bx, by, bz = b
    run = math.hypot(bx - ax, by - ay)
    rise = abs(bz - az)
    length = math.hypot(run, rise)
    if length == 0.0:
        return "beam"
    if run < VERTICAL * length:
        return "column"
    if rise < VERTICAL * length:
        return "beam"
    return "brace"


def _direction(bar: Bar) -> tuple[float, float]:
    """Unit vector along ``bar``, pointing to +x (or +y when it is vertical)."""
    (x1, y1), (x2, y2) = bar.start, bar.end
    ux, uy = (x2 - x1) / bar.length, (y2 - y1) / bar.length
    if ux < -1e-9 or (abs(ux) <= 1e-9 and uy < 0.0):
        ux, uy = -ux, -uy
    return ux, uy


def merge_collinear(bars: Iterable[Bar], tolerance: float = 1.0) -> list[Bar]:
    """Bars of one label and kind lying on one line, touching or overlapping, as one bar.

    A member split at the joints that frame into it (an auto-meshed beam, a
    purlin over its rafters) is drawn and labelled once.
    """
    groups: dict[tuple[Any, ...], list[tuple[float, float, Bar]]] = {}
    for bar in bars:
        (x1, y1), (x2, y2) = bar.start, bar.end
        if bar.length == 0.0:
            continue
        ux, uy = _direction(bar)
        offset = -uy * x1 + ux * y1
        key = (bar.label, bar.kind, round(ux, 6), round(uy, 6), round(offset / tolerance))
        s1, s2 = ux * x1 + uy * y1, ux * x2 + uy * y2
        groups.setdefault(key, []).append((min(s1, s2), max(s1, s2), bar))
    out = []
    for items in groups.values():
        items.sort(key=lambda item: item[0])
        first = items[0][2]
        ux, uy = _direction(first)
        offset = -uy * first.start[0] + ux * first.start[1]
        runs: list[list[float]] = []
        for lo, hi, _bar in items:
            if runs and lo <= runs[-1][1] + tolerance:
                runs[-1][1] = max(runs[-1][1], hi)
            else:
                runs.append([lo, hi])
        for lo, hi in runs:
            start = (ux * lo - uy * offset, uy * lo + ux * offset)
            end = (ux * hi - uy * offset, uy * hi + ux * offset)
            out.append(Bar(start, end, first.label, first.kind))
    out.sort(key=lambda b: (b.kind, b.start, b.end, b.label))
    return out


def _metres(units: UnitSystem) -> float:
    return metres_per_unit(units)


def plan_system(project: Any) -> Any | None:
    for system in project.coord_systems:
        grid = system.grid
        if not grid.is_cylindrical and grid.x_grid_lines and grid.y_grid_lines:
            return system
    return None


def plan_levels(project: Any) -> list[tuple[str, float]]:
    """(name, elevation in model units) of each plan: the storeys, or the Z grid lines."""
    if project.ndm != 3:
        return []
    base = base_elevation(project)
    window = default_window(project.meta.units)
    if project.storeys:
        levels = [(s.name or f"N{s.id}", float(s.elevation)) for s in sorted_storeys(project)]
    else:
        system = plan_system(project)
        if system is None:
            return []
        oz = float(system.coord.origin[2])
        levels = [(line.id, oz + float(line.ordinate)) for line in system.grid.z_grid_lines]
        levels.sort(key=lambda item: item[1])
    out: list[tuple[str, float]] = []
    for name, z in levels:
        if z <= base + window:
            continue
        if out and abs(out[-1][1] - z) <= window:
            continue
        out.append((name, z))
    return out


def _elevation_text(metres: float) -> str:
    return f"{metres:+.3f}"


def plan_view(project: Any, sheet: str, index: int) -> FramingView:
    """The plan of level ``index`` (0-based) of :func:`plan_levels`."""
    levels = plan_levels(project)
    name, z = levels[index]
    below = levels[index - 1][1] if index > 0 else base_elevation(project)
    top = index == len(levels) - 1
    units = project.meta.units
    window = default_window(units)
    mm = _mm(units)
    system = plan_system(project)

    def local(point: tuple[float, float, float]) -> tuple[float, float, float]:
        return system.coord.world_to_local(point) if system is not None else point

    def in_band(zz: float) -> bool:
        return zz >= below - window and (top or zz <= z + window)

    all_members = members(project)
    sloped: list[_Member] = []
    flat: list[_Member] = []
    columns: dict[tuple[float, float], str] = {}
    for m in all_members:
        kind = _kind(m.a, m.b)
        za, zb = m.a[2], m.b[2]
        if kind == "column":
            if below + window < max(za, zb) <= z + window:
                la = local(m.a if za >= zb else m.b)
                key = (round(la[0] * mm), round(la[1] * mm))
                columns.setdefault(key, m.label)
            continue
        run = math.hypot(m.b[0] - m.a[0], m.b[1] - m.a[1])
        if kind == "beam":
            flat.append(m)
        elif (
            abs(zb - za) <= PLAN_SLOPE * run
            and in_band(za)
            and in_band(zb)
            and max(za, zb) > below + window
        ):
            sloped.append(m)
    roof_nodes = {nid for m in sloped for nid in m.element.nodes}
    chosen = list(sloped)
    for m in flat:
        level_here = abs(m.a[2] - z) <= window and abs(m.b[2] - z) <= window
        on_roof = (
            in_band(m.a[2])
            and m.a[2] > below + window
            and any(nid in roof_nodes for nid in m.element.nodes)
        )
        if level_here or on_roof:
            chosen.append(m)
    bars = []
    for m in chosen:
        la, lb = local(m.a), local(m.b)
        # Along a grid direction it is a beam (a rafter, a purlin); across, a brace.
        kind = "beam" if _along_an_axis(la, lb) else "brace"
        bars.append(Bar((la[0] * mm, la[1] * mm), (lb[0] * mm, lb[1] * mm), m.label, kind))
    view = FramingView(
        sheet,
        f"PLANTA DE ESTRUCTURA {name} (N {_elevation_text(z * _metres(units))})",
        "plan",
        merge_collinear(bars),
        [ColumnMark((x, y), label) for (x, y), label in sorted(columns.items())],
    )
    if system is not None:
        grid = system.grid
        view.axes = [Axis(line.id, float(line.ordinate) * mm, True) for line in grid.x_grid_lines]
        view.axes += [Axis(line.id, float(line.ordinate) * mm, False) for line in grid.y_grid_lines]
    return view


def _along_an_axis(a: tuple[float, float, float], b: tuple[float, float, float]) -> bool:
    """Whether the plan projection of a-b runs along x or y (not diagonally)."""
    dx = abs(b[0] - a[0])
    dy = abs(b[1] - a[1])
    run = math.hypot(dx, dy)
    return run == 0.0 or min(dx, dy) < VERTICAL * run


def elevation_lines(project: Any) -> list[GridLineRef]:
    """The X and Y grid lines (Cartesian systems) that have members on them."""
    if project.ndm != 3:
        return []
    window = default_window(project.meta.units)
    ids = {m.element.id for m in members(project)}
    out = []
    for system in project.coord_systems:
        grid = system.grid
        if grid.is_cylindrical:
            continue
        for axis, lines in ((0, grid.x_grid_lines), (1, grid.y_grid_lines)):
            for line in lines:
                ref = GridLineRef(system.name, axis, line.id, float(line.ordinate))
                _nodes, elements = objects_on_line(project, ref, window)
                if elements & ids:
                    out.append(ref)
    return out


def _levels_for(project: Any, system: Any | None, mm: float) -> list[Level]:
    metres = _metres(project.meta.units)
    if project.storeys:
        pairs = [(s.name or f"N{s.id}", float(s.elevation)) for s in sorted_storeys(project)]
    elif system is not None:
        oz = float(system.coord.origin[2])
        pairs = [(line.id, oz + float(line.ordinate)) for line in system.grid.z_grid_lines]
    else:
        pairs = []
    base = base_elevation(project)
    if project.nodes and all(abs(z - base) > default_window(project.meta.units) for _, z in pairs):
        pairs.append(("BASE", base))
    pairs.sort(key=lambda item: item[1])
    return [Level(name, z * metres, z * mm) for name, z in pairs]


def _supports(project: Any, node_ids: Iterable[int], to_view: Any) -> list[Support]:
    nodes = {n.id: n for n in project.nodes}
    out = []
    for nid in sorted(set(node_ids)):
        node = nodes.get(nid)
        if node is None or not any(node.restraint):
            continue
        r = node.restraint
        fixed = bool(r[4]) if project.ndm == 2 else all(r[3:6])
        out.append(Support(to_view(node.coords), fixed))
    return out


def elevation_view(project: Any, sheet: str, ref: GridLineRef | None) -> FramingView:
    """The elevation on grid line ``ref`` (None: the X-Z plane of a 2D model)."""
    units = project.meta.units
    mm = _mm(units)
    system = None
    if ref is not None:
        system = next(cs for cs in project.coord_systems if cs.name == ref.system)
        _nodes, element_ids = objects_on_line(project, ref, default_window(units))
        across = 1 if ref.axis == 0 else 0
        others = system.grid.y_grid_lines if ref.axis == 0 else system.grid.x_grid_lines
        many = sum(1 for cs in project.coord_systems if cs.grid.x_grid_lines) > 1
        prefix = f"{ref.system} " if many else ""
        title = _TEXT["axis_elevation_upper"].format(prefix, ref.line_id)
    else:
        element_ids = frozenset(e.id for e in project.elements)
        across = 0
        others = []
        title = _TEXT["elevation_upper"]

    def to_view(point: Iterable[float]) -> tuple[float, float]:
        p = tuple(float(v) for v in point)
        if system is not None:
            loc = system.coord.world_to_local((p[0], p[1], p[2]))
            return (loc[across] * mm, p[2] * mm)
        return (p[0] * mm, p[2] * mm)

    chosen = [m for m in members(project) if m.element.id in element_ids]
    bars = [Bar(to_view(m.a), to_view(m.b), m.label, _kind(m.a, m.b)) for m in chosen]
    node_ids = [nid for m in chosen for nid in m.element.nodes]
    view = FramingView(sheet, title, "elevation", merge_collinear(bars))
    view.axes = [Axis(line.id, float(line.ordinate) * mm, True) for line in others]
    view.levels = _levels_for(project, system, mm)
    view.supports = _supports(project, node_ids, to_view)
    return view


def schedule(project: Any) -> Schedule:
    """The member schedule: one row per designation and grade."""
    units = project.meta.units
    metres = _metres(units)
    kg_per_force = newtons_per_unit(units) / STANDARD_GRAVITY
    result = Schedule()
    rows: dict[tuple[str, str], list[float]] = {}
    weights: dict[tuple[str, str], float | None] = {}
    for m in members(project):
        grade = m.grade
        if grade is None:
            grade = PENDING
            if f"Grado del material de {m.label}" not in result.undefined:
                result.undefined.append(f"Grado del material de {m.label}")
        key = (m.label, grade)
        length = math.dist(m.a, m.b) * metres
        rows.setdefault(key, []).append(length)
        if isinstance(m.element, TRUSS_CLASSES):
            w = truss_weight_per_length(m.element)
        else:
            w = weight_per_length(project, m.element)
        per_m = w * kg_per_force / metres if w > 0.0 else None
        if key not in weights or weights[key] is None:
            weights[key] = per_m
    for (label, grade), lengths in sorted(rows.items()):
        result.rows.append(
            ScheduleRow(label, grade, len(lengths), sum(lengths), weights.get((label, grade)))
        )
    return result


def framing_sheets(project: Any) -> list[tuple[str, str]]:
    """(sheet, title) of every plan, elevation and the schedule ``project`` gives."""
    out: list[tuple[str, str]] = []
    levels = plan_levels(project)[:MAX_PER_SERIES]
    for k, (name, z) in enumerate(levels):
        metres = z * _metres(project.meta.units)
        out.append((f"S-{101 + k}", f"Planta {name} (N {_elevation_text(metres)})"))
    if project.ndm == 2:
        if members(project):
            out.append(("S-201", _TEXT["elevation"]))
    else:
        for k, ref in enumerate(elevation_lines(project)[:MAX_PER_SERIES]):
            out.append((f"S-{201 + k}", _TEXT["axis_elevation"].format(ref.line_id)))
    if members(project):
        out.append(("S-601", SCHEDULE_TITLE))
    return out


def framing_view(project: Any, sheet: str) -> FramingView:
    """The plan or elevation numbered ``sheet`` (``S-1xx`` or ``S-2xx``)."""
    number = int(sheet.removeprefix("S-"))
    if 101 <= number <= 100 + MAX_PER_SERIES:
        index = number - 101
        if index >= len(plan_levels(project)):
            raise KeyError(sheet)
        return plan_view(project, sheet, index)
    if 201 <= number <= 200 + MAX_PER_SERIES:
        index = number - 201
        if project.ndm == 2:
            if index != 0:
                raise KeyError(sheet)
            return elevation_view(project, sheet, None)
        lines = elevation_lines(project)
        if index >= len(lines):
            raise KeyError(sheet)
        return elevation_view(project, sheet, lines[index])
    raise KeyError(sheet)


__all__ = [
    "Axis",
    "Bar",
    "ColumnMark",
    "FramingView",
    "Level",
    "Schedule",
    "ScheduleRow",
    "Support",
    "elevation_lines",
    "elevation_view",
    "framing_sheets",
    "framing_view",
    "members",
    "merge_collinear",
    "plan_levels",
    "plan_system",
    "plan_view",
    "schedule",
]
