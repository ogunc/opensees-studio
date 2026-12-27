"""The openings of a slab in its design: which bars they cut and what they take from ``b0``.

The openings are not stored anywhere: they are the inner loops of the shells at
the slab's elevation (:func:`slab_region`), so whatever made the mesh, the check
sees the same holes the analysis did.

* **Bars** (:func:`opening_rows`). ACI 318-19 8.5.4.1 allows any opening when the
  analysis shows the strength and the deflections, which is what integrating the
  shells' moments does. The bars that end at the opening have to go somewhere:
  as many as it interrupts are added at its sides, half on each (8.5.4.2). The
  row also says whether the opening is within the limits of 8.5.4.2, that need
  no analysis: one eighth of a column strip where two column strips cross, one
  quarter of either strip where a column strip and a middle strip cross, any
  size where two middle strips cross.
* **Two-way shear** (:func:`punching_section`): the critical section of a column
  with openings within ``4h`` (22.6.4.3).

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from opensees_studio.core.design.slab_model import SlabColumnSpec, SlabDesign, SlabStripSpec
from opensees_studio.core.design.slab_openings import ReducedSection, section_with_openings
from opensees_studio.core.design.two_way_shear import Position
from opensees_studio.core.geometry.elements import SHELL_ELEMENT_CLASSES
from opensees_studio.core.number_format import format_number
from opensees_studio.core.plan_mesh import Point2, contains, polygon_area
from opensees_studio.core.slab_outline import plan_rings
from opensees_studio.core.storeys import elevation_tolerance


@dataclass(frozen=True)
class SlabRegion:
    """The shells of a level in plan: outlines, openings and the main section."""

    outlines: tuple[tuple[Point2, ...], ...] = ()
    openings: tuple[tuple[Point2, ...], ...] = ()
    section_id: int = 0
    """The section that covers the most area."""
    element_ids: frozenset[int] = frozenset()

    def reaches(self, p: Point2) -> bool:
        """Whether ``p`` is within an outline (an opening counts as inside)."""
        return any(contains(o, p) for o in self.outlines)


@dataclass
class OpeningRow:
    """The bars one opening cuts in one strip."""

    opening: int
    """1, 2, …, from the lower left."""
    centre: Point2
    size: tuple[float, float]
    """Along X and Y, project units."""
    strip: str
    width: float
    """Width of the strip the opening interrupts, project units."""
    fraction: float
    """``width`` over the strip's width."""
    limit: float
    """What 8.5.4.2 allows without analysis; infinite where two middle strips cross."""
    bottom: int
    """Bottom bars interrupted."""
    top: int

    @property
    def prescriptive(self) -> bool:
        """Whether 8.5.4.2 allows it without the analysis of 8.5.4.1."""
        return self.fraction <= self.limit + 1e-9

    def each_side(self, bars: int) -> int:
        """Bars to add at each side of the opening for ``bars`` interrupted."""
        return math.ceil(bars / 2.0)


def slab_region(project: Any, elevation: float) -> SlabRegion:
    """The outline and the openings of the shells at ``elevation``."""
    tol = elevation_tolerance(project)
    coords = {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}
    shells = [
        e
        for e in project.elements
        if isinstance(e, SHELL_ELEMENT_CLASSES)
        and all(abs(coords[n][2] - elevation) <= tol for n in e.nodes)
    ]
    if not shells:
        return SlabRegion()
    areas: dict[int, float] = {}
    for e in shells:
        ring = [(float(coords[n][0]), float(coords[n][1])) for n in e.nodes]
        areas[e.section_id] = areas.get(e.section_id, 0.0) + abs(polygon_area(ring))
    outlines, openings = plan_rings(shells, coords, tol)
    openings.sort(key=lambda o: (min(p[1] for p in o), min(p[0] for p in o)))
    return SlabRegion(
        tuple(map(tuple, outlines)),
        tuple(map(tuple, openings)),
        max(sorted(areas), key=lambda k: areas[k]),
        frozenset(e.id for e in shells),
    )


def _band(strip: SlabStripSpec, opening: Sequence[Point2]) -> tuple[float, float, float, float]:
    """Extent of ``opening`` along and across ``strip``: ``(s0, s1, t0, t1)``."""
    length = math.dist(strip.start, strip.end)
    ux = (strip.end[0] - strip.start[0]) / length
    uy = (strip.end[1] - strip.start[1]) / length
    along = [(x - strip.start[0]) * ux + (y - strip.start[1]) * uy for x, y in opening]
    across = [-(x - strip.start[0]) * uy + (y - strip.start[1]) * ux for x, y in opening]
    return min(along), max(along), min(across), max(across)


def _interrupted(strip: SlabStripSpec, opening: Sequence[Point2]) -> float:
    """Width of ``strip`` that ``opening`` takes (0 when it is not in it)."""
    s0, s1, t0, t1 = _band(strip, opening)
    if s1 <= 0.0 or s0 >= math.dist(strip.start, strip.end):
        return 0.0
    return max(min(t1, strip.width_left) - max(t0, -strip.width_right), 0.0)


def _crosses(a: SlabStripSpec, b: SlabStripSpec) -> bool:
    ax, ay = a.end[0] - a.start[0], a.end[1] - a.start[1]
    bx, by = b.end[0] - b.start[0], b.end[1] - b.start[1]
    return abs(ax * by - ay * bx) > 0.5 * math.hypot(ax, ay) * math.hypot(bx, by)


def opening_rows(
    design: SlabDesign, region: SlabRegion, bars: Mapping[str, tuple[int, int]]
) -> list[OpeningRow]:
    """The bars every opening interrupts in every strip it cuts."""
    out = []
    for number, opening in enumerate(region.openings, start=1):
        xs, ys = [p[0] for p in opening], [p[1] for p in opening]
        cut = [(s, w) for s in design.strips if (w := _interrupted(s, opening)) > 0.0]
        for strip, width in cut:
            total = strip.width_left + strip.width_right
            others = [o.kind for o, _w in cut if _crosses(strip, o)]
            limit = math.inf
            if strip.kind == "column":
                limit = 1.0 / 8.0 if "column" in others else 1.0 / 4.0
            elif "column" in others:
                limit = 1.0 / 4.0
            bottom, top = bars.get(strip.name, (0, 0))
            share = width / total
            out.append(
                OpeningRow(
                    number,
                    ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0),
                    (max(xs) - min(xs), max(ys) - min(ys)),
                    strip.name,
                    width,
                    share,
                    limit,
                    math.ceil(bottom * share - 1e-9),
                    math.ceil(top * share - 1e-9),
                )
            )
    return out


def punching_section(
    project: Any, column: SlabColumnSpec, region: SlabRegion, h: float, d: float, scale: float
) -> ReducedSection | None:
    """The column's critical section less what the openings near it take (22.6.4.3).

    ``h`` and ``d`` in mm, ``scale`` the project's length unit in mm. None when no
    opening is near. The free side of an edge column is where the slab is missing.
    """
    if not region.openings:
        return None
    x, y = project.node(column.node_id).coords[:2]
    local = [[((px - x) * scale, (py - y) * scale) for px, py in o] for o in region.openings]

    def free(axis: int, side: float) -> int:
        step = [0.0, 0.0]
        step[axis] = side
        other = 1e-3 * min(column.c_x, column.c_y)
        plus = region.reaches((x + step[0] + other, y + step[1] + other)) or region.reaches(
            (x + step[0] - other, y + step[1] - other)
        )
        return -1 if plus else 1

    positions: dict[str, tuple[Position, Position]] = {
        "interior": ("interior", "interior"),
        "corner": ("corner", "corner"),
        "edge_x": ("edge", "edge_parallel"),
        "edge_y": ("edge_parallel", "edge"),
    }
    position_x, position_y = positions[column.position]
    return section_with_openings(
        column.c_x * scale,
        column.c_y * scale,
        d,
        h,
        local,
        position_x=position_x,
        position_y=position_y,
        free_x=free(0, column.c_x),
        free_y=free(1, column.c_y),
    )


# ───────────────────────────── table ─────────────────────────────
OPENING_HEADERS = [
    "Opening",
    "Centre",
    "Size",
    "Strip",
    "Interrupted",
    "8.5.4.2 limit",
    "Bottom bars cut",
    "Top bars cut",
    "Add each side",
]


def opening_table(rows: Sequence[OpeningRow]) -> list[list[str]]:
    """The rows as text: the bars to add are ``bottom + top`` at each side."""
    return [
        [
            str(r.opening),
            f"{format_number(r.centre[0])}, {format_number(r.centre[1])}",
            f"{format_number(r.size[0])} × {format_number(r.size[1])}",
            r.strip,
            f"{100.0 * r.fraction:.0f} %",
            "—" if math.isinf(r.limit) else f"{100.0 * r.limit:.0f} %",
            str(r.bottom),
            str(r.top),
            f"{r.each_side(r.bottom)} + {r.each_side(r.top)}",
        ]
        for r in rows
    ]


__all__ = [
    "OPENING_HEADERS",
    "OpeningRow",
    "SlabRegion",
    "opening_rows",
    "opening_table",
    "punching_section",
    "slab_region",
]
