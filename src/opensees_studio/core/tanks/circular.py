"""A circular reinforced concrete tank on the ground (ACI 350-20, phase T5).

:class:`CircularTankSpec` describes a cylindrical tank (one cell): the
diameter between the centre lines of the wall, the wall height and the liquid
depth, the thicknesses, the backfill and the ground water.
:func:`build_circular_tank` meshes it with ``ShellMITC4``:

* the wall: ``N`` shells around (``N`` a multiple of 8, the arc of each at
  most ``mesh_size``) by the levels of
  :meth:`~opensees_studio.core.tanks.concrete.ConcreteTankSpec.mesh_z`, the
  first side of each shell along the hoop (counter-clockwise seen from
  above), so its axis 1 is the hoop direction and its normal points out;
* the bottom slab, and the roof slab of a covered tank: an O-grid, a square of
  ``N/4 × N/4`` shells in the middle (half side ``0.45 R``) and rings of
  shells from its edge out to the wall, every shell with its normal up.

It is planned by :func:`~opensees_studio.core.tanks.concrete.plan_concrete_tank`
like a rectangular tank: the same cases (the liquid as the pressure normal to
the wall and down on the slab, the soil and ground water pushing in, the
uplift), the same combinations, the same flotation check, and the earthquake
of ACI 350.3-20 9.3
(:func:`~opensees_studio.core.tanks.concrete_seismic.plan_circular_seismic`). Without an
earthquake the slab's centre joint is held in X and Y and the joint at
``+R`` on the X axis in Y, the least that stops it sliding and turning.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from opensees_studio.core.geometry.elements import ShellMITC4Element
from opensees_studio.core.geometry.node import Node, Restraint6
from opensees_studio.core.tanks.concrete import (
    CONCRETE_TANK_GROUPS,
    MAX_SHELLS,
    ConcreteTank,
    ConcreteTankError,
    ConcreteTankSpec,
)
from opensees_studio.core.warehouse import portable

#: Half side of the middle square of the slab's O-grid, over the radius.
SQUARE_HALF_SIDE = 0.45

_FREE: Restraint6 = (False, False, False, False, False, False)
_HOLD_XY: Restraint6 = (True, True, False, False, False, False)
_HOLD_Y: Restraint6 = (False, True, False, False, False, False)


@dataclass(frozen=True)
class CircularTankSpec:
    """The geometry of a circular tank, in project units."""

    diameter: float = 12.0
    """Between the centre lines of the wall."""
    wall_height: float = 4.0
    """From the middle of the bottom slab to the middle of the roof (or the top of the wall)."""
    water_depth: float = 3.5
    """Depth of liquid at the maximum level, above the middle of the bottom slab."""
    wall_thickness: float = 0.30
    bottom_thickness: float = 0.35
    roof_thickness: float = 0.20
    """0 for an open tank."""
    mesh_size: float = 0.5
    """The longest side of a shell (the arc of the wall's shells)."""
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0)
    """The centre of the tank, on the middle of the bottom slab."""
    backfill_height: float = 0.0
    """Height of the soil against the wall, above the middle of the bottom slab."""
    groundwater_height: float = 0.0
    """Height of the ground water level above the middle of the bottom slab (0: none)."""

    # One cell, no partitions: what the planner asks of every tank.
    cells_x = 1
    cells_y = 1
    partition_thickness = 0.0

    @property
    def radius(self) -> float:
        return self.diameter / 2.0

    @property
    def covered(self) -> bool:
        return self.roof_thickness > 0.0

    @property
    def cells(self) -> int:
        return 1

    def check(self) -> None:
        if min(self.diameter, self.wall_height) <= 0.0:
            raise ConcreteTankError("The diameter and the wall height must be positive.")
        if not 0.0 < self.water_depth <= self.wall_height:
            raise ConcreteTankError("The water depth must be positive and within the walls.")
        if min(self.wall_thickness, self.bottom_thickness) <= 0.0:
            raise ConcreteTankError("The walls and the bottom slab need a thickness.")
        if self.wall_thickness >= self.diameter / 2.0:
            raise ConcreteTankError("The wall leaves no room inside the tank.")
        if not 0.0 <= self.backfill_height <= self.wall_height:
            raise ConcreteTankError("The backfill must be within the height of the walls.")
        if not 0.0 <= self.groundwater_height <= self.backfill_height:
            raise ConcreteTankError(
                "The ground water level must be at or below the top of the backfill."
            )
        if self.roof_thickness < 0.0:
            raise ConcreteTankError("The roof thickness cannot be negative (0 is an open tank).")
        if self.mesh_size <= 0.0:
            raise ConcreteTankError("The mesh size must be positive.")
        if self.shell_count() > MAX_SHELLS:
            raise ConcreteTankError(
                f"The mesh would make more than {MAX_SHELLS} shells: take a larger mesh size."
            )

    # ── the mesh ─────────────────────────────────────────────────────
    def around(self) -> int:
        """Shells around the wall: a multiple of 8, at least 16, the arc at most the mesh."""
        n = math.ceil(math.pi * self.diameter / self.mesh_size - 1e-9)
        return max(16, 8 * math.ceil(n / 8))

    def rings(self) -> int:
        """Rings of the slab's O-grid between the middle square and the wall."""
        return max(1, math.ceil((1.0 - SQUARE_HALF_SIDE) * self.radius / self.mesh_size - 1e-9))

    def mesh_z(self) -> list[float]:
        return ConcreteTankSpec.mesh_z(self)  # type: ignore[arg-type]

    def _divided(self, stops: list[float]) -> list[float]:
        return ConcreteTankSpec._divided(self, stops)  # type: ignore[arg-type]

    def shell_count(self) -> int:
        n = self.around()
        slab = (n // 4) ** 2 + n * self.rings()
        walls = n * (len(self.mesh_z()) - 1)
        return walls + slab * (2 if self.covered else 1)

    # ── what the planner reads ───────────────────────────────────────
    def plan_area(self) -> float:
        """Inside the wall's centre line, project units²."""
        return math.pi * self.radius**2

    def outer_area(self) -> float:
        """Inside the wall's outer face, project units²."""
        return math.pi * (self.radius + self.wall_thickness / 2.0) ** 2

    def areas(self) -> dict[str, float]:
        """Area of each group (walls, partitions, bottom, roof), project units²."""
        return {
            "walls": math.pi * self.diameter * self.wall_height,
            "partitions": 0.0,
            "bottom": self.plan_area(),
            "roof": self.plan_area() if self.covered else 0.0,
        }

    def capacity(self, metres: float) -> float:
        """Liquid within the wall's centre line, m³."""
        return self.plan_area() * self.water_depth * metres**3

    def describe(self) -> str:
        from opensees_studio.core.number_format import format_number

        return (
            f"Circular concrete tank, diameter {format_number(self.diameter)}, height "
            f"{format_number(self.wall_height)}"
        )

    def build(
        self,
        sections: Mapping[str, int],
        *,
        first_node_id: int = 1,
        first_element_id: int = 1,
        hold_horizontally: bool = True,
    ) -> ConcreteTank:
        return build_circular_tank(
            self,
            sections,
            first_node_id=first_node_id,
            first_element_id=first_element_id,
            hold_horizontally=hold_horizontally,
        )


def _slab_points(spec: CircularTankSpec) -> tuple[list[list[tuple[float, float]]], int]:
    """The O-grid of a slab: ``rows`` of plan points (square rows first, then rings).

    Returns the points of the middle square as rows ``[j][i]`` (``m + 1`` each),
    followed by one list per ring layer (``N`` points around, layer 0 on the
    square's edge is not repeated: it is the square's boundary), and ``m``.
    """
    n = spec.around()
    m = n // 4
    r = spec.radius
    a = SQUARE_HALF_SIDE * r
    square = [
        [(-a + 2.0 * a * i / m, -a + 2.0 * a * j / m) for i in range(m + 1)] for j in range(m + 1)
    ]
    return square, m


def _square_boundary(m: int) -> list[tuple[int, int]]:
    """``(i, j)`` of the square's edge, counter-clockwise from the corner at -45°."""
    out: list[tuple[int, int]] = []
    out += [(m, j) for j in range(m)]  # right side, up
    out += [(m - i, m) for i in range(m)]  # top, left
    out += [(0, m - j) for j in range(m)]  # left side, down
    out += [(i, 0) for i in range(m)]  # bottom, right
    return out


def build_circular_tank(
    spec: CircularTankSpec,
    sections: Mapping[str, int],
    *,
    first_node_id: int = 1,
    first_element_id: int = 1,
    hold_horizontally: bool = True,
) -> ConcreteTank:
    """Joints and shells of ``spec`` (section id by group key)."""
    spec.check()
    ox, oy, oz = spec.origin
    zs = spec.mesh_z()
    n = spec.around()
    rings = spec.rings()
    square, m = _slab_points(spec)
    boundary = _square_boundary(m)
    r = spec.radius
    nodes: list[Node] = []
    elements: list[ShellMITC4Element] = []
    members: dict[str, list[int]] = {key: [] for key in CONCRETE_TANK_GROUPS}
    counter = {"node": first_node_id, "element": first_element_id}
    ids: dict[tuple[object, ...], int] = {}

    def add(key: tuple[object, ...], x: float, y: float, z: float) -> int:
        if key not in ids:
            ids[key] = counter["node"]
            counter["node"] += 1
            point = (portable(ox + x), portable(oy + y), portable(oz + z))
            nodes.append(Node(id=ids[key], coords=point, restraint=_FREE))
        return ids[key]

    def angle(k: int) -> float:
        return -math.pi / 4.0 + 2.0 * math.pi * (k % n) / n

    def rim(k: int, level: int) -> int:
        t = angle(k)
        return add(("rim", k % n, level), r * math.cos(t), r * math.sin(t), zs[level])

    def slab_node(level: int, ring: int, k: int) -> int:
        """Ring ``ring`` (0 the square's edge, ``rings`` the wall) at boundary point ``k``."""
        if ring == rings:
            return rim(k, level)
        i, j = boundary[k % n]
        if ring == 0:
            x, y = square[j][i]
            return add(("sq", level, i, j), x, y, zs[level])
        sx, sy = square[j][i]
        t = angle(k)
        cx, cy = r * math.cos(t), r * math.sin(t)
        f = ring / rings
        return add(("ring", level, ring, k % n), sx + (cx - sx) * f, sy + (cy - sy) * f, zs[level])

    def shell(group: str, corners: tuple[int, int, int, int]) -> int:
        element_id = counter["element"]
        counter["element"] += 1
        elements.append(
            ShellMITC4Element(id=element_id, nodes=corners, section_id=int(sections[group]))
        )
        members[group].append(element_id)
        return element_id

    def slab(group: str, level: int) -> None:
        def sq(i: int, j: int) -> int:
            x, y = square[j][i]
            return add(("sq", level, i, j), x, y, zs[level])

        for j in range(m):
            for i in range(m):
                shell(group, (sq(i, j), sq(i + 1, j), sq(i + 1, j + 1), sq(i, j + 1)))
        for ring in range(rings):
            for k in range(n):
                # Out along the ray, then counter-clockwise: the normal is up.
                shell(
                    group,
                    (
                        slab_node(level, ring, k),
                        slab_node(level, ring + 1, k),
                        slab_node(level, ring + 1, k + 1),
                        slab_node(level, ring, k + 1),
                    ),
                )

    slab("bottom", 0)
    top = len(zs) - 1
    walls: list[tuple[int, int]] = []
    for level in range(top):
        for k in range(n):
            # Along the hoop, then up: axis 1 is the hoop, the normal points out.
            sid = shell(
                "walls",
                (rim(k, level), rim(k + 1, level), rim(k + 1, level + 1), rim(k, level + 1)),
            )
            walls.append((sid, 1))
    if spec.covered:
        slab("roof", top)

    if hold_horizontally:
        centre = ids[("sq", 0, m // 2, m // 2)]
        east = rim(n // 8, 0)  # the angle -45° + 45° = 0: the +X axis
        held = {centre: _HOLD_XY, east: _HOLD_Y}
        for k, node in enumerate(nodes):
            if node.id in held:
                nodes[k] = node.model_copy(update={"restraint": held[node.id]})

    return ConcreteTank(
        nodes=nodes,
        elements=elements,
        members=members,
        bottom=list(members["bottom"]),
        cell_walls={0: walls},
        cell_bottom={0: list(members["bottom"])},
        outline=circular_outline(spec),
    )


def circular_outline(
    spec: CircularTankSpec, segments: int = 48
) -> list[tuple[str, tuple[float, float, float], tuple[float, float, float]]]:
    """``(group, start, end)`` of the edges of the wall and slabs, for a preview."""
    ox, oy, oz = spec.origin
    h, r = spec.wall_height, spec.radius
    lines: list[tuple[str, tuple[float, float, float], tuple[float, float, float]]] = []
    points = [
        (
            ox + r * math.cos(2.0 * math.pi * k / segments),
            oy + r * math.sin(2.0 * math.pi * k / segments),
        )
        for k in range(segments)
    ]
    for (xa, ya), (xb, yb) in zip(points, points[1:] + points[:1], strict=True):
        lines.append(("bottom", (xa, ya, oz), (xb, yb, oz)))
        lines.append(("roof" if spec.covered else "walls", (xa, ya, oz + h), (xb, yb, oz + h)))
    for k in range(0, segments, segments // 8):
        x, y = points[k]
        lines.append(("walls", (x, y, oz), (x, y, oz + h)))
    return lines


__all__ = [
    "SQUARE_HALF_SIDE",
    "CircularTankSpec",
    "build_circular_tank",
    "circular_outline",
]
