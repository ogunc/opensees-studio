"""The masonry walls on the canvas: panels, confining columns and bond beams.

A wall is a design object, not an element, so it is drawn on its own: its
panels (``core.masonry.geometry.panel_outlines``) as one translucent surface, the
confining columns (castillos) as red lines and the bond beams (dalas) as blue
ones, where the masonry code of the project puts them, and each wall's name
(View → Visibility → Wall Labels). The walls Masonry → Select Walls chose are
drawn again on top, in the selection colour. Nothing is pickable: a wall is
found under the pointer by its outline on screen
(``core.masonry.geometry.wall_outline``).
Nothing is drawn for a project without walls.
"""

from __future__ import annotations

import contextlib
from collections.abc import Collection, Sequence
from typing import TYPE_CHECKING, Any

import numpy as np
import pyvista as pv

from opensees_studio.core.masonry import project_confinement
from opensees_studio.core.masonry.geometry import outline_points, panel_outlines, wall_outline

if TYPE_CHECKING:
    from opensees_studio.core import Project
    from opensees_studio.core.masonry import MasonryWall

PANEL_COLOR = (0.85, 0.80, 0.72)
CASTILLO_COLOR = (0.84, 0.15, 0.16)
DALA_COLOR = (0.12, 0.47, 0.71)


def _lines(segments: Sequence[tuple[Sequence[float], Sequence[float]]]) -> pv.PolyData:
    points = np.array([p for segment in segments for p in segment], dtype=float)
    cells = np.hstack([[2, 2 * i, 2 * i + 1] for i in range(len(segments))])
    return pv.PolyData(points, lines=cells)


def _label_point(wall: MasonryWall) -> tuple[float, float, float]:
    mid = wall.length / 2
    return (*wall.point_at(mid), wall.base + 0.5 * wall.height_at(mid))


def selected_mesh(project: Project, ids: Collection[int]) -> pv.PolyData | None:
    """The outlines of the walls in ``ids``, as filled quads; None when there is none."""
    points: list[tuple[float, float, float]] = []
    faces: list[int] = []
    for wall in project.masonry_walls:
        if wall.id in ids:
            faces.extend([4, *range(len(points), len(points) + 4)])
            points.extend(wall_outline(wall))
    if not points:
        return None
    return pv.PolyData(np.array(points, dtype=float), faces=np.array(faces))


def add_selected_actor(
    plotter: Any, project: Project, ids: Collection[int], color: str = "#00ffff"
) -> Any:
    """Draw the walls in ``ids`` in the selection colour; the actor, or None."""
    with contextlib.suppress(Exception):
        plotter.remove_actor("masonry_selected", render=False)
    mesh = selected_mesh(project, ids)
    if mesh is None:
        return None
    return plotter.add_mesh(
        mesh,
        color=color,
        opacity=0.35,
        show_edges=True,
        edge_color=color,
        line_width=3,
        pickable=False,
        name="masonry_selected",
    )


def masonry_meshes(project: Project) -> dict[str, pv.PolyData]:
    """The meshes to draw, by name: ``walls``, ``castillos``, ``dalas`` (when any)."""
    if not project.masonry_walls:
        return {}
    layout = project_confinement(project)
    points: list[tuple[float, float, float]] = []
    faces: list[int] = []
    for wall in project.masonry_walls:
        for outline in panel_outlines(wall, layout):
            faces.extend([len(outline), *range(len(points), len(points) + len(outline))])
            points.extend(outline_points(wall, outline))
    meshes: dict[str, pv.PolyData] = {}
    if points:
        meshes["walls"] = pv.PolyData(np.array(points, dtype=float), faces=np.array(faces))
    castillos = [((*c.point, c.z0), (*c.point, c.z1)) for c in layout.castillos]
    if castillos:
        meshes["castillos"] = _lines(castillos)
    by_id = {w.id: w for w in project.masonry_walls}
    dalas = [
        (
            (*by_id[d.wall_id].point_at(d.s0), d.z),
            (*by_id[d.wall_id].point_at(d.s1), d.z_at(d.s1)),
        )
        for d in layout.dalas
    ]
    if dalas:
        meshes["dalas"] = _lines(dalas)
    return meshes


def add_masonry_actors(
    plotter: Any,
    project: Project,
    *,
    labels: bool = False,
    selected: Collection[int] = (),
    selected_color: str = "#00ffff",
    label_size: int = 12,
) -> list[Any]:
    """Add the walls to ``plotter``; the actors, for the renderer to remove later."""
    actors: list[Any] = []
    if labels and project.masonry_walls:
        actors.append(
            plotter.add_point_labels(
                np.array([_label_point(w) for w in project.masonry_walls], dtype=float),
                [w.name or f"Wall {w.id}" for w in project.masonry_walls],
                font_size=label_size,
                text_color=(0.45, 0.25, 0.10),
                shape_opacity=0.2,
                point_size=1,
                always_visible=True,
                pickable=False,
                name="masonry_labels",
            )
        )
    chosen = add_selected_actor(plotter, project, selected, selected_color)
    if chosen is not None:
        actors.append(chosen)
    for name, mesh in masonry_meshes(project).items():
        if name == "walls":
            actor = plotter.add_mesh(
                mesh,
                color=PANEL_COLOR,
                opacity=0.45,
                show_edges=True,
                edge_color=(0.55, 0.51, 0.45),
                pickable=False,
                name="masonry_walls",
            )
        else:
            actor = plotter.add_mesh(
                mesh,
                color=CASTILLO_COLOR if name == "castillos" else DALA_COLOR,
                line_width=5,
                pickable=False,
                name=f"masonry_{name}",
            )
        actors.append(actor)
    return actors


__all__ = ["add_masonry_actors", "add_selected_actor", "masonry_meshes", "selected_mesh"]
