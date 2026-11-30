"""Geometry of the walls for the screen and the draw tool.

* :func:`wall_panels` — the panels of a wall between its columns, beams and
  openings, as rectangles in the wall's coordinates; the openings are left out.
* :func:`panel_outlines` — the same panels as polygons, cut by the top of a
  wall whose top slopes (trapezoids and triangles under a gable).
* :func:`panel_corners` and :func:`outline_points` — a rectangle or a polygon of
  a wall in global coordinates.
* :func:`default_wall_height` and :func:`default_wall_thickness` — what a wall
  drawn with Draw Wall gets when nothing else says.
* :func:`drawing_levels` — level 0 and the storeys, where Draw Wall draws.

Lengths are the project's. No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
from typing import TYPE_CHECKING

from opensees_studio.core.masonry.layout import TOLERANCE_M, ConfinementLayout
from opensees_studio.core.masonry.walls import MasonryWall
from opensees_studio.core.units import metres_per_unit

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

#: A wall drawn with no storey above it: 2.70 m.
DEFAULT_HEIGHT_M = 2.7
#: The first wall drawn in a project: a 15 cm block.
DEFAULT_THICKNESS_M = 0.15


def _cuts(values: set[float], low: float, high: float, tol: float) -> list[float]:
    kept: list[float] = []
    for v in sorted(v for v in values if low - tol <= v <= high + tol):
        if not kept or v - kept[-1] > tol:
            kept.append(min(max(v, low), high))
    return kept


def wall_panels(
    wall: MasonryWall, layout: ConfinementLayout | None = None, tol: float = 1e-9
) -> list[tuple[float, float, float, float]]:
    """``(s0, s1, z0, z1)`` of every panel of ``wall``, heights over its base.

    The panels are cut at the wall's ends, its columns and the edges of its
    openings along the wall, and at its level beams and the sills and tops of
    its openings up the wall. A rectangle inside an opening is not a panel. On
    a wall whose top slopes the rectangles reach its highest point, and those
    wholly above the top are left out: :func:`panel_outlines` cuts the rest.
    """
    top = wall.max_height
    s_cuts = {0.0, wall.length}
    z_cuts = {0.0, top}
    for opening in wall.openings:
        s_cuts |= {opening.x, opening.end}
        z_cuts |= {opening.sill, opening.top}
    if layout is not None:
        s_cuts |= {c.s for c in layout.castillos_of(wall.id)}
        z_cuts |= {d.z - wall.base for d in layout.dalas_of(wall.id) if d.z_end is None}
    ss = _cuts(s_cuts, 0.0, wall.length, tol)
    zs = _cuts(z_cuts, 0.0, top, tol)
    panels: list[tuple[float, float, float, float]] = []
    for (s0, s1), (z0, z1) in itertools.product(itertools.pairwise(ss), itertools.pairwise(zs)):
        sm, zm = (s0 + s1) / 2, (z0 + z1) / 2
        if any(o.x < sm < o.end and o.sill < zm < o.top for o in wall.openings):
            continue
        if z0 >= max(wall.height_at(s0), wall.height_at(s1)) - tol:
            continue
        panels.append((s0, s1, z0, z1))
    return panels


def _clip_under_top(
    wall: MasonryWall, polygon: list[tuple[float, float]], tol: float
) -> list[tuple[float, float]]:
    """The part of ``polygon`` (``(s, z)`` points) under the wall's top line."""

    def above(p: tuple[float, float]) -> float:
        return p[1] - wall.height_at(p[0])

    kept: list[tuple[float, float]] = []
    for p, q in zip(polygon, [*polygon[1:], polygon[0]], strict=True):
        dp, dq = above(p), above(q)
        if dp <= tol:
            kept.append(p)
        if (dp < -tol and dq > tol) or (dp > tol and dq < -tol):
            t = dp / (dp - dq)
            kept.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return kept


def panel_outlines(
    wall: MasonryWall, layout: ConfinementLayout | None = None, tol: float = 1e-9
) -> list[list[tuple[float, float]]]:
    """Every panel of ``wall`` as a polygon of ``(s, z)`` points, counter-clockwise.

    The panels of :func:`wall_panels`, cut by the top of a sloped wall.
    """
    outlines: list[list[tuple[float, float]]] = []
    for s0, s1, z0, z1 in wall_panels(wall, layout, tol):
        rectangle = [(s0, z0), (s1, z0), (s1, z1), (s0, z1)]
        polygon = _clip_under_top(wall, rectangle, tol) if wall.sloped else rectangle
        if len(polygon) >= 3:
            outlines.append(polygon)
    return outlines


def outline_points(
    wall: MasonryWall, outline: list[tuple[float, float]]
) -> list[tuple[float, float, float]]:
    """The points ``(s, z)`` of a polygon of the wall in global X, Y, Z."""
    return [(*wall.point_at(s), wall.base + z) for s, z in outline]


def panel_corners(
    wall: MasonryWall, s0: float, s1: float, z0: float, z1: float
) -> list[tuple[float, float, float]]:
    """The four corners, counter-clockwise seen from the wall's left, in global X, Y, Z."""
    a, b = wall.point_at(s0), wall.point_at(s1)
    return [
        (a[0], a[1], wall.base + z0),
        (b[0], b[1], wall.base + z0),
        (b[0], b[1], wall.base + z1),
        (a[0], a[1], wall.base + z1),
    ]


def wall_outline(wall: MasonryWall) -> list[tuple[float, float, float]]:
    """The four corners of the whole wall (its top may slope), in global X, Y, Z."""
    top_end = wall.height_at(wall.length)
    return outline_points(
        wall, [(0.0, 0.0), (wall.length, 0.0), (wall.length, top_end), (0.0, wall.height)]
    )


def default_wall_height(project: Project, base: float) -> float:
    """From ``base`` to the next storey above it, or 2.70 m without one."""
    tol = TOLERANCE_M / metres_per_unit(project.meta.units)
    above = sorted(float(s.elevation) for s in project.storeys if s.elevation > base + tol)
    if above:
        return above[0] - base
    return DEFAULT_HEIGHT_M / metres_per_unit(project.meta.units)


def drawing_levels(project: Project) -> list[tuple[str | None, float]]:
    """The levels Draw Wall offers, lowest first: ``(storey name, elevation)``.

    Level 0 (no name) always comes first, then every storey; a storey at
    level 0 takes its place rather than listing it twice.
    """
    tol = TOLERANCE_M / metres_per_unit(project.meta.units)
    levels: list[tuple[str | None, float]] = [(None, 0.0)]
    for storey in sorted(project.storeys, key=lambda s: float(s.elevation)):
        z = float(storey.elevation)
        same = next((i for i, (_, e) in enumerate(levels) if abs(e - z) <= tol), None)
        if same is None:
            levels.append((storey.name, z))
        elif levels[same][0] is None:
            levels[same] = (storey.name, levels[same][1])
    return sorted(levels, key=lambda level: level[1])


def default_wall_thickness(project: Project) -> float:
    """The thickness of the last wall drawn, or 15 cm in the first one."""
    if project.masonry_walls:
        return project.masonry_walls[-1].thickness
    return DEFAULT_THICKNESS_M / metres_per_unit(project.meta.units)


__all__ = [
    "DEFAULT_HEIGHT_M",
    "DEFAULT_THICKNESS_M",
    "default_wall_height",
    "default_wall_thickness",
    "drawing_levels",
    "outline_points",
    "panel_corners",
    "panel_outlines",
    "wall_outline",
    "wall_panels",
]
