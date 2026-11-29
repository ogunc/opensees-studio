"""SelectWallsTool — click masonry walls in the viewport to select them.

A wall is a design object, not an element, so the canvas's own selection does
not see it. While this tool is armed a click finds the wall whose outline on
screen is under the pointer (or within a few pixels of it, so a wall seen edge
on in plan is still a target): a click on a wall adds it to the selection or
takes it out, a click on nothing clears it. The chosen walls are drawn in the
selection colour, and Masonry → Move, Replicate and Delete Walls act on them.
Esc clears the selection; the tool stays armed.

The selection itself belongs to ``MasonryController`` (``selected``): the tool
only reports a click through ``on_pick``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

import numpy as np

from opensees_studio.core.masonry.geometry import wall_outline
from opensees_studio.views.tools.base import CanvasTool

if TYPE_CHECKING:
    from PySide6.QtCore import QObject

    from opensees_studio.core import Project
    from opensees_studio.viewmodels import ProjectViewModel
    from opensees_studio.views.canvas3d import ModelCanvas

#: How far from a wall's outline, in logical pixels, a click still picks it.
PICK_REACH_PX = 8.0


def _inside_and_edge(polygon: np.ndarray, x: float, y: float) -> tuple[bool, float]:
    """Whether ``(x, y)`` is inside the polygon (Nx2), and its distance to the nearest edge."""
    inside = False
    n = len(polygon)
    best = float("inf")
    for i in range(n):
        ax, ay = polygon[i]
        bx, by = polygon[(i + 1) % n]
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            inside = not inside
        dx, dy = bx - ax, by - ay
        length2 = dx * dx + dy * dy
        t = 0.0 if length2 == 0 else min(max(((x - ax) * dx + (y - ay) * dy) / length2, 0.0), 1.0)
        best = min(best, float(np.hypot(ax + t * dx - x, ay + t * dy - y)))
    return inside, best


def wall_at(canvas: ModelCanvas, project: Project, x: float, y: float) -> int | None:
    """Id of the wall drawn under the logical pixel ``(x, y)``, or None.

    Of several walls under the point, the one whose outline edge is nearest
    the pointer wins (then the lowest id): it is the one the user aimed at.
    """
    best: tuple[float, float, int] | None = None
    for wall in project.masonry_walls:
        screen = canvas.to_logical_pixels(np.array(wall_outline(wall)))
        if screen is None:
            continue
        inside, edge = _inside_and_edge(screen, x, y)
        if not inside and edge > PICK_REACH_PX:
            continue
        key = (0.0 if inside else edge, edge, wall.id)
        if best is None or key < best:
            best = key
    return None if best is None else best[2]


class SelectWallsTool(CanvasTool):
    """Click walls to select them; ``on_pick`` gets the wall id, or None for nothing."""

    name = "Select Walls"
    consumes_picks = True

    def __init__(
        self,
        canvas: ModelCanvas,
        vm: ProjectViewModel,
        on_pick: Callable[[int | None], None],
        on_clear: Callable[[], None],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(canvas, vm, parent)
        self._on_pick = on_pick
        self._on_clear = on_clear

    def prompt(self) -> str:
        return (
            "Select Walls: click a wall to add it or take it out; a click on nothing "
            "clears (Esc too). Masonry → Move, Replicate or Delete Walls act on them."
        )

    def reset(self) -> None:
        """Esc: clear the selection."""
        self._on_clear()

    def deactivate(self) -> None:
        # The selection outlives the tool: Move Walls and the others use it.
        self._active = False

    def on_node_picked(self, node_id: int) -> None:
        self._click()

    def on_element_picked(self, element_id: int) -> None:
        self._click()

    def on_empty_clicked(self, x: float, y: float, z: float, snapped: bool = True) -> None:
        self._click()

    def _click(self) -> None:
        project = self._vm.project
        position = self._canvas.last_click_pos
        if project is None or position is None:
            return
        self._on_pick(wall_at(self._canvas, project, *position))


__all__ = ["PICK_REACH_PX", "SelectWallsTool", "wall_at"]
