"""Sheets S-100 (foundation plan), S-5xx (footing details) and S-602 (footing schedule).

From the footings designed in Design → Footings (isolated, ``FootingDesign``)
and Design → Combined Footings (``CombinedFootingDesign``): nothing is drawn
that was not designed. Equal isolated footings (same size, pedestal,
reinforcement, concrete, steel and level) share one mark ``Z-1``, ``Z-2``…;
each combined footing is its own ``ZC-1``, ``ZC-2``…

What a type holds is in millimetres; levels in metres. A bar is called by its
diameter (``Ø16`` in a metric project, ``#5`` in eighths of an inch in a US
one) and its spacing in millimetres, as ACI calls it (``Ø16 @ 200 INF.``). The
anchor rods of a base plate designed at the footing's support are listed with
their diameter, grade and embedment; their projection above the concrete is not
in the model and reads ``POR DEFINIR``.

No Qt, no ezdxf.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from opensees_studio.core.drawings.framing import Axis, plan_system
from opensees_studio.core.drawings.general_notes import PENDING, stress_text
from opensees_studio.core.i18n import resource
from opensees_studio.core.units import UnitSystem, length_scale, metres_per_unit

_TEXT = resource("es_drawings")
"""Its Spanish words, data (``data/i18n/es_drawings.json``)."""

DETAILS_PER_SHEET = 2
"""Footing types per detail sheet (S-501, S-502…)."""
FOUNDATION_PLAN = "S-100"
FOOTING_SCHEDULE = "S-602"


@dataclass(frozen=True)
class Pedestal:
    """A pedestal (or the column on the footing) in the footing's own axes, mm."""

    x: float
    """Centre from the footing's centre, along X."""
    y: float
    size_x: float
    size_y: float
    height: float
    """0: no pedestal, the column or its base plate sits on the footing."""


@dataclass(frozen=True)
class Anchors:
    count: int
    diameter: float
    """mm."""
    grade: str
    embedment: float
    """mm."""
    offset: float
    """From the plate centre to the rod rows, mm."""

    def callout(self, units: UnitSystem) -> str:
        return (
            f"{self.count} ANCLAS {bar_name(self.diameter, units)} {self.grade} "
            f"EMB. {self.embedment:.0f}"
        )


@dataclass
class FootingType:
    mark: str
    kind: str
    """``"isolated"`` or ``"combined"``."""
    nodes: list[int]
    length: float
    width: float
    thickness: float
    cover: float
    soil_cover: float
    bar_x: tuple[float, float]
    """(diameter, spacing), mm."""
    bar_y: tuple[float, float]
    top_bar: tuple[float, float] | None
    pedestals: list[Pedestal]
    fc: str
    fy: str
    bearing: str
    top_level: float
    """Top of the footing, m."""
    anchors: Anchors | None = None
    name: str = ""

    @property
    def bottom_level(self) -> float:
        return self.top_level - self.thickness / 1000.0

    def callouts(self, units: UnitSystem) -> list[str]:
        out = [
            f"{bar_name(self.bar_x[0], units)} @ {self.bar_x[1]:.0f} EN X INF.",
            f"{bar_name(self.bar_y[0], units)} @ {self.bar_y[1]:.0f} EN Y INF.",
        ]
        if self.top_bar is not None:
            both = " AMBOS SENTIDOS" if self.kind == "isolated" else ""
            out.append(f"{bar_name(self.top_bar[0], units)} @ {self.top_bar[1]:.0f} SUP.{both}")
        return out


@dataclass(frozen=True)
class PlanFooting:
    mark: str
    corners: list[tuple[float, float]]
    """The footing's outline in the plan's axes, mm."""
    pedestals: list[list[tuple[float, float]]]
    centre: tuple[float, float]


@dataclass(frozen=True)
class PlanTie:
    """A tie beam between two footings: its outline from footing to footing, mm."""

    name: str
    corners: list[tuple[float, float]]
    angle: float
    """Direction of its axis in the plan, radians."""


@dataclass
class FoundationPlan:
    title: str
    footings: list[PlanFooting] = field(default_factory=list)
    axes: list[Axis] = field(default_factory=list)
    ties: list[PlanTie] = field(default_factory=list)


def bar_name(diameter_mm: float, units: UnitSystem) -> str:
    """``Ø16`` (metric) or ``#5`` (US: the diameter in eighths of an inch)."""
    if units.name.startswith("US_"):
        return f"#{round(diameter_mm / 25.4 * 8.0)}"
    return f"Ø{diameter_mm:.0f}"


def _design(project: Any) -> Any:
    return getattr(project, "design", None)


def _nodes(project: Any) -> dict[int, Any]:
    return {n.id: n for n in project.nodes}


def _anchors(project: Any, node_id: int, mm: float) -> Anchors | None:
    design = _design(project)
    plate = next((p for p in getattr(design, "base_plates", []) if p.node_id == node_id), None)
    if plate is None:
        return None
    return Anchors(
        plate.rods_total,
        plate.rod_diameter * mm,
        plate.rod_grade,
        plate.embedment * mm,
        plate.rod_offset * mm,
    )


def footing_types(project: Any) -> list[FootingType]:
    """The isolated footing types (``Z-k``) then the combined footings (``ZC-k``)."""
    design = _design(project)
    if design is None:
        return []
    units = project.meta.units
    mm = length_scale(units, UnitSystem.SI_MM_N)
    metres = metres_per_unit(units)
    nodes = _nodes(project)
    types: dict[tuple[Any, ...], FootingType] = {}
    for f in design.footings:
        node = nodes.get(f.node_id)
        if node is None:
            continue
        top = (
            float(node.coords[2]) + f.thickness
            if f.support_at_base
            else float(node.coords[2]) - f.pedestal_height
        ) * metres
        pedestal = Pedestal(0.0, 0.0, f.column_x * mm, f.column_y * mm, f.pedestal_height * mm)
        anchors = _anchors(project, f.node_id, mm)
        key = (
            round(f.length_x * mm),
            round(f.width_y * mm),
            round(f.thickness * mm),
            round(f.column_x * mm),
            round(f.column_y * mm),
            round(f.pedestal_height * mm),
            round(f.soil_cover * mm),
            round(f.cover * mm),
            round(f.bar_x_diameter * mm, 1),
            round(f.bar_x_spacing * mm),
            round(f.bar_y_diameter * mm, 1),
            round(f.bar_y_spacing * mm),
            round(f.top_bar_diameter * mm, 1),
            round(f.top_bar_spacing * mm),
            stress_text(f.fc, units),
            stress_text(f.fy, units),
            round(top, 3),
            anchors,
        )
        if key in types:
            types[key].nodes.append(f.node_id)
            continue
        types[key] = FootingType(
            mark=f"Z-{len(types) + 1}",
            kind="isolated",
            nodes=[f.node_id],
            length=f.length_x * mm,
            width=f.width_y * mm,
            thickness=f.thickness * mm,
            cover=f.cover * mm,
            soil_cover=f.soil_cover * mm,
            bar_x=(f.bar_x_diameter * mm, f.bar_x_spacing * mm),
            bar_y=(f.bar_y_diameter * mm, f.bar_y_spacing * mm),
            top_bar=(
                (f.top_bar_diameter * mm, f.top_bar_spacing * mm)
                if f.top_bar_diameter > 0.0
                else None
            ),
            pedestals=[pedestal],
            fc=stress_text(f.fc, units),
            fy=stress_text(f.fy, units),
            bearing=stress_text(f.bearing_allowable, units),
            top_level=top,
            anchors=anchors,
        )
    out = list(types.values())
    for k, c in enumerate(design.combined_footings):
        tops = []
        pedestals = []
        for col in c.columns:
            node = nodes.get(col.node_id)
            if node is None:
                continue
            tops.append((float(node.coords[2]) - col.pedestal_height) * metres)
            pedestals.append(
                Pedestal(
                    (float(node.coords[0]) - c.center_x) * mm,
                    (float(node.coords[1]) - c.center_y) * mm,
                    col.column_x * mm,
                    col.column_y * mm,
                    col.pedestal_height * mm,
                )
            )
        if not tops:
            continue
        top_bar = None
        if c.top_bar_diameter > 0.0:
            top_bar = (c.top_bar_diameter * mm, c.top_bar_spacing * mm)
        out.append(
            FootingType(
                mark=f"ZC-{k + 1}",
                kind="combined",
                nodes=list(c.node_ids),
                length=c.length_x * mm,
                width=c.width_y * mm,
                thickness=c.thickness * mm,
                cover=c.cover * mm,
                soil_cover=c.soil_cover * mm,
                bar_x=(c.bar_x_diameter * mm, c.bar_x_spacing * mm),
                bar_y=(c.bar_y_diameter * mm, c.bar_y_spacing * mm),
                top_bar=top_bar,
                pedestals=pedestals,
                fc=stress_text(c.fc, units),
                fy=stress_text(c.fy, units),
                bearing=stress_text(c.bearing_allowable, units),
                top_level=min(tops),
                name=c.name,
            )
        )
    return out


def foundation_plan(project: Any, widths: dict[int, float] | None = None) -> FoundationPlan:
    """Sheet S-100: every footing's outline and pedestals with its mark, and the grid.

    ``widths`` (element id → width, project units) are the members that may be
    tie beams: those level at the footings, between two of them, are drawn.
    """
    units = project.meta.units
    mm = length_scale(units, UnitSystem.SI_MM_N)
    system = plan_system(project)
    nodes = _nodes(project)
    design = _design(project)

    def to_plan(x: float, y: float, z: float) -> tuple[float, float]:
        if system is not None:
            loc = system.coord.world_to_local((x, y, z))
            return (loc[0] * mm, loc[1] * mm)
        return (x * mm, y * mm)

    def rect(cx: float, cy: float, z: float, lx: float, ly: float) -> list[tuple[float, float]]:
        return [
            to_plan(cx + sx * lx / 2.0, cy + sy * ly / 2.0, z)
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))
        ]

    marks: dict[tuple[str, int], str] = {}
    for ftype in footing_types(project):
        for nid in ftype.nodes:
            marks.setdefault((ftype.kind, nid), ftype.mark)
    plan = FoundationPlan("PLANTA DE FUNDACIONES")
    for f in getattr(design, "footings", []):
        node = nodes.get(f.node_id)
        if node is None:
            continue
        x, y, z = (float(v) for v in node.coords)
        cx, cy = x + f.offset_x, y + f.offset_y
        plan.footings.append(
            PlanFooting(
                marks[("isolated", f.node_id)],
                rect(cx, cy, z, f.length_x, f.width_y),
                [rect(x, y, z, f.column_x, f.column_y)],
                to_plan(cx, cy, z),
            )
        )
    for k, c in enumerate(getattr(design, "combined_footings", [])):
        cols = [(col, nodes[col.node_id]) for col in c.columns if col.node_id in nodes]
        if not cols:
            continue
        z = float(cols[0][1].coords[2])
        pedestals = [
            rect(float(n.coords[0]), float(n.coords[1]), z, col.column_x, col.column_y)
            for col, n in cols
        ]
        plan.footings.append(
            PlanFooting(
                f"ZC-{k + 1}",
                rect(c.center_x, c.center_y, z, c.length_x, c.width_y),
                pedestals,
                to_plan(c.center_x, c.center_y, z),
            )
        )
    if system is not None:
        grid = system.grid
        plan.axes = [Axis(line.id, float(line.ordinate) * mm, True) for line in grid.x_grid_lines]
        plan.axes += [Axis(line.id, float(line.ordinate) * mm, False) for line in grid.y_grid_lines]
    plan.ties = _ties(project, plan, widths or {}, to_plan)
    return plan


def _ties(
    project: Any, plan: FoundationPlan, widths: dict[int, float], to_plan: Any
) -> list[PlanTie]:
    """The members of ``widths`` (element id → width) lying at the footings' level.

    A tie beam joins the column bases: each end stands on a footing, at its
    support (or Df above it when the support is the footing's underside). It is drawn from the edge
    of one footing to the edge of the other.
    """
    nodes = _nodes(project)
    design = _design(project)
    footings = [f for f in getattr(design, "footings", []) if f.node_id in nodes]
    if not footings or not widths:
        return []
    by_place = {
        (
            round(float(nodes[f.node_id].coords[0]), 6),
            round(float(nodes[f.node_id].coords[1]), 6),
        ): f
        for f in footings
    }
    tol = 0.05 / metres_per_unit(project.meta.units)

    def column_base(f: Any) -> float:
        """The level of the column base over the footing (its support, or Df above it)."""
        z = float(nodes[f.node_id].coords[2])
        return z + f.depth if getattr(f, "support_at_base", False) else z

    mm = length_scale(project.meta.units, UnitSystem.SI_MM_N)
    out: list[PlanTie] = []
    for element in project.elements:
        width = widths.get(element.id)
        ends = tuple(getattr(element, "nodes", ()))
        if width is None or len(ends) != 2 or ends[0] not in nodes or ends[1] not in nodes:
            continue
        a, b = (nodes[n].coords for n in ends)
        fa = by_place.get((round(float(a[0]), 6), round(float(a[1]), 6)))
        fb = by_place.get((round(float(b[0]), 6), round(float(b[1]), 6)))
        if fa is None or fb is None:
            continue
        if abs(float(a[2]) - column_base(fa)) > tol or abs(float(b[2]) - column_base(fb)) > tol:
            continue
        pa, pb = to_plan(*map(float, a)), to_plan(*map(float, b))
        length = math.dist(pa, pb)
        if length <= 0.0:
            continue
        ux, uy = (pb[0] - pa[0]) / length, (pb[1] - pa[1]) / length
        along_x = abs(ux) >= abs(uy)
        trims = [(f.length_x if along_x else f.width_y) * mm / 2.0 for f in (fa, fb)]
        if trims[0] + trims[1] >= length:
            continue
        s0 = (pa[0] + ux * trims[0], pa[1] + uy * trims[0])
        s1 = (pb[0] - ux * trims[1], pb[1] - uy * trims[1])
        half = width * mm / 2.0
        nx, ny = -uy * half, ux * half
        corners = [
            (s0[0] + nx, s0[1] + ny),
            (s1[0] + nx, s1[1] + ny),
            (s1[0] - nx, s1[1] - ny),
            (s0[0] - nx, s0[1] - ny),
        ]
        name = getattr(element, "name", "") or f"B{element.id}"
        out.append(PlanTie(name, corners, math.atan2(uy, ux)))
    return out


def detail_sheets(project: Any) -> list[tuple[str, list[FootingType]]]:
    """(sheet, footing types) of the footing detail sheets S-501, S-502…"""
    types = footing_types(project)
    out = []
    for k in range(0, len(types), DETAILS_PER_SHEET):
        out.append((f"S-{501 + k // DETAILS_PER_SHEET}", types[k : k + DETAILS_PER_SHEET]))
    return out


def foundation_sheets(project: Any) -> list[tuple[str, str]]:
    """(sheet, title) of the foundation sheets ``project`` gives."""
    types = footing_types(project)
    if not types:
        return []
    out = []
    if project.ndm == 3:
        out.append((FOUNDATION_PLAN, "Planta de fundaciones"))
    for sheet, group in detail_sheets(project):
        out.append((sheet, _TEXT["footing_details_title"] + ", ".join(t.mark for t in group)))
    out.append((FOOTING_SCHEDULE, _TEXT["footing_schedule_title"]))
    return out


SCHEDULE_HEADERS = (
    "MARCA",
    "CANT.",
    "L x B x h (mm)",
    "PEDESTAL (mm)",
    "REFUERZO INF.",
    "REFUERZO SUP.",
    "f'c",
    "fy",
    "N.F.Z. (m)",
    "qa",
)


def schedule_rows(project: Any) -> list[list[str]]:
    """The rows of the footing schedule S-602, in the order of the marks."""
    units = project.meta.units
    rows = []
    for ftype in footing_types(project):
        pedestal = ftype.pedestals[0]
        ped = (
            f"{pedestal.size_x:.0f} x {pedestal.size_y:.0f} x {pedestal.height:.0f}"
            if pedestal.height > 0.0
            else "-"
        )
        bottom = ", ".join(ftype.callouts(units)[:2]).replace(" INF.", "")
        top = ftype.callouts(units)[2].split(" SUP.")[0] if ftype.top_bar else "-"
        rows.append(
            [
                ftype.mark,
                str(len(ftype.nodes)) if ftype.kind == "isolated" else "1",
                f"{ftype.length:.0f} x {ftype.width:.0f} x {ftype.thickness:.0f}",
                ped,
                bottom,
                top,
                ftype.fc,
                ftype.fy,
                f"{ftype.bottom_level:+.3f}",
                ftype.bearing,
            ]
        )
    return rows


def bar_count(length: float, cover: float, spacing: float) -> int:
    """Bars at ``spacing`` across ``length`` inside the cover (both ends included)."""
    clear = length - 2.0 * cover
    if clear <= 0.0 or spacing <= 0.0:
        return 0
    return math.floor(clear / spacing + 1e-9) + 1


__all__ = [
    "DETAILS_PER_SHEET",
    "FOOTING_SCHEDULE",
    "FOUNDATION_PLAN",
    "PENDING",
    "SCHEDULE_HEADERS",
    "Anchors",
    "FootingType",
    "FoundationPlan",
    "Pedestal",
    "PlanFooting",
    "bar_count",
    "bar_name",
    "detail_sheets",
    "footing_types",
    "foundation_plan",
    "foundation_sheets",
    "schedule_rows",
]
