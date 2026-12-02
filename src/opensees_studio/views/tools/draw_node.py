"""DrawNodeTool — click on the canvas to create a node.

Each empty-space click is unprojected onto the Z=0 plane by the canvas
and forwarded here. If the project has a :class:`GridSystem`, the
world point is snapped to the nearest grid intersection before the
node is created; otherwise the raw point is used.

Picking an existing node deactivates the tool and reports its id (so
the user doesn't accidentally create an overlapping duplicate).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from opensees_studio.commands import AddNodesCommand
from opensees_studio.core import Node
from opensees_studio.core.geometry import CoordinateGridSystem
from opensees_studio.core.number_format import format_number
from opensees_studio.views.tools.base import CanvasTool

if TYPE_CHECKING:
    from PySide6.QtCore import QObject

    from opensees_studio.viewmodels import ProjectViewModel
    from opensees_studio.views.canvas3d import ModelCanvas


def _snap_across_systems(
    world: tuple[float, float, float],
    systems: list[CoordinateGridSystem],
) -> tuple[float, float, float]:
    """Return the world point closest to ``world`` across all visible grids.

    Returns the original point if no visible system has any grid lines.
    For off-grid rejection logic, prefer :func:`_snap_with_distance`.
    """
    snapped, _ = _snap_with_distance(world, systems)
    return snapped if snapped is not None else world


def _snap_with_distance(
    world: tuple[float, float, float],
    systems: list[CoordinateGridSystem],
) -> tuple[tuple[float, float, float] | None, float]:
    """Return (snapped_world_point, distance_in_world_units).

    ``None`` in the first slot means **no visible grid with any lines** —
    caller should reject the click. Otherwise the distance lets callers
    decide whether the click was close enough to commit.
    """
    best: tuple[float, float, float] | None = None
    best_d2 = float("inf")
    for cs in systems:
        grid = cs.grid
        if not grid.shown:
            continue
        candidate = cs.coord.local_to_world(grid.snap_local(cs.coord.world_to_local(world)))
        d2 = (
            (candidate[0] - world[0]) ** 2
            + (candidate[1] - world[1]) ** 2
            + (candidate[2] - world[2]) ** 2
        )
        if d2 < best_d2:
            best = candidate
            best_d2 = d2
    return best, (best_d2**0.5) if best is not None else float("inf")


def _min_grid_spacing(systems: list[CoordinateGridSystem]) -> float | None:
    """Return the smallest gap between adjacent grid lines across all
    visible systems, or ``None`` if no visible grid is defined. Used as
    the yardstick for the snap-rejection tolerance (half the smallest
    spacing — so clicks in a grid cell's dead-centre get no action)."""
    smallest: float | None = None
    for cs in systems:
        grid = cs.grid
        if not grid.shown:
            continue
        radial, angular, levels = grid.visible_ordinates()
        # An angle is not a length: a cylindrical grid measures rings and levels only.
        for lines in (radial, levels) if grid.is_cylindrical else (radial, angular, levels):
            for i in range(1, len(lines)):
                d = abs(lines[i] - lines[i - 1])
                if d > 0 and (smallest is None or d < smallest):
                    smallest = d
    return smallest


class DrawNodeTool(CanvasTool):
    """Left-click anywhere on the canvas to create a node."""

    name = "Draw Node"
    consumes_picks = True

    def __init__(
        self,
        canvas: ModelCanvas,
        vm: ProjectViewModel,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(canvas, vm, parent)

    def activate(self) -> None:
        # The camera is the user's: arming a tool must not move the view.
        # Clicks are resolved in screen space against whatever the camera shows
        # (grid intersections when close, the working plane otherwise), so the
        # tool works in plan, elevation or isometric alike.
        self._canvas.set_snap_reference(None)
        self._canvas.set_snap_preview_enabled(True)
        super().activate()

    def deactivate(self) -> None:
        self._canvas.set_snap_preview_enabled(False)
        super().deactivate()

    def prompt(self) -> str:
        return (
            "Draw Node: click a grid intersection, or anywhere on the working "
            "plane, to place a node. Esc cancels; Select finishes." + self.grid_hint()
        )

    def on_node_picked(self, node_id: int) -> None:
        self.statusChanged.emit(f"Draw Node: node {node_id} already exists at that spot.")

    def on_empty_clicked(self, x: float, y: float, z: float, snapped: bool = True) -> None:
        """Place a node at the point the canvas resolved.

        The canvas has already decided *which* point: a grid intersection when
        one was within a few pixels, otherwise where the click met the working
        plane. Our remaining job is to avoid a duplicate at that spot.
        """
        project = self._vm.project
        if project is None:
            return
        if project.ndm == 2:
            y = 0.0  # a 2D model lives in the X-Z plane (core.plane)
        # Skip duplicates at the snapped intersection.
        for n in project.nodes:
            if (
                abs(n.coords[0] - x) <= 1e-6
                and abs(n.coords[1] - y) <= 1e-6
                and abs(n.coords[2] - z) <= 1e-6
            ):
                self.statusChanged.emit(
                    f"Draw Node: node {n.id} already exists at that intersection."
                )
                return

        nid = project.next_node_id()
        node = Node(id=nid, coords=(x, y, z))
        self._vm.apply_command(AddNodesCommand(self._vm, [node], text=f"Add node {nid}"))
        member_snaps = {
            "midpoint": "at the member midpoint",
            "perpendicular": "at the perpendicular foot on the member",
            "on_element": "on the member",
        }
        kind = self._canvas.last_snap_kind()
        where = member_snaps.get(kind, "on the grid" if snapped else "on the working plane")
        self.statusChanged.emit(
            f"Draw Node: added node {nid} at ({format_number(x)}, {format_number(y)}, {format_number(z)}) {where}."
        )
