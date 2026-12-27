"""A slab of any outline with openings, meshed around what it rests on.

Define → Slab with Openings draws a horizontal slab from its outline in plan,
its openings and its zones (a drop panel, a thicker band: another shell
section), and this module turns it into shells (:mod:`core.plan_mesh` makes the
cells). Two ways in:

* a **new slab**: the outline is typed or read from the selected joints;
* a **meshed slab** (:func:`read_slab`): the outline, the openings and the
  zones are read back from the selected shells. Planning it again with an
  opening more replaces those shells; their loads, groups and springs follow
  (:mod:`commands.slab_outline`). Nothing about the outline is stored in the
  project: the mesh is the record.

What the slab meets decides joints of the mesh: every joint at its elevation
that something else uses (a column, a beam's end, a support, a load), the
beams that lie in its plane (cell edges follow them, and Run divides the beam
at the new joints) and the edges of walls and of other slabs, whose joints are
kept as they are unless the wall is itself meshed by Run.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from opensees_studio.core.duplicates import default_tolerance
from opensees_studio.core.geometry.elements import (
    FRAME_ELEMENT_CLASSES,
    SHELL_ELEMENT_CLASSES,
    CorotTrussElement,
    ShellDKGTElement,
    ShellMITC4Element,
    ShellNLDKGTElement,
    TrussElement,
    with_shell_formulation,
)
from opensees_studio.core.geometry.node import Node, Restraint6
from opensees_studio.core.mesh import FREE_RESTRAINT, MeshPlan, inherit_restraint
from opensees_studio.core.plan_mesh import (
    PlanMeshError,
    Point2,
    Segment,
    boundary_loops,
    contains,
    mesh_plan,
    point_segment,
    polygon_area,
    simplified,
)
from opensees_studio.core.project import Project
from opensees_studio.core.sections import LayeredShellSection

#: The triangle that goes with each quadrilateral formulation.
_TRIANGLE_OF = {
    "ShellMITC4": "ShellDKGT",
    "ShellDKGQ": "ShellDKGT",
    "ShellNLDKGQ": "ShellNLDKGT",
}
_QUAD_OF = {"ShellDKGT": "ShellMITC4", "ShellNLDKGT": "ShellNLDKGQ"}


class SlabOutlineError(ValueError):
    """The slab cannot be read or built; the message says why."""


def rectangle(centre: Point2, side_x: float, side_y: float) -> list[Point2]:
    """The corners of a rectangle parallel to X and Y, counter-clockwise."""
    x, y = centre
    a, b = side_x / 2.0, side_y / 2.0
    return [(x - a, y - b), (x + a, y - b), (x + a, y + b), (x - a, y + b)]


def circle(centre: Point2, diameter: float, size: float) -> list[Point2]:
    """A circle as a polygon of the same area, its sides no longer than ``size`` (12 to 48)."""
    n = min(max(12, 4 * math.ceil(math.pi * diameter / size / 4.0 - 1e-9)), 48)
    r = diameter / 2.0 * math.sqrt(2.0 * math.pi / n / math.sin(2.0 * math.pi / n))
    return [
        (
            centre[0] + r * math.cos(2.0 * math.pi * (k + 0.5) / n),
            centre[1] + r * math.sin(2.0 * math.pi * (k + 0.5) / n),
        )
        for k in range(n)
    ]


@dataclass(frozen=True)
class SlabZone:
    """A part of the slab with a section of its own (a drop panel, a solid head)."""

    outline: tuple[Point2, ...]
    section_id: int


@dataclass(frozen=True)
class SlabOutline:
    """A horizontal slab: its outline and openings in plan, in project units."""

    elevation: float
    outline: tuple[Point2, ...]
    section_id: int
    size: float
    """Largest cell side."""
    openings: tuple[tuple[Point2, ...], ...] = ()
    zones: tuple[SlabZone, ...] = ()
    """Where two zones overlap, the later one wins."""
    formulation: str = "ShellMITC4"
    supported_edges: bool = False
    """A new joint on the outline between two supported joints takes the
    restraints both have, as meshing a shell does."""
    axis_angle: float = 0.0
    """Degrees from global X to the shells' local axis 1, along which a ribbed or a
    deck section has its ribs. A cell takes the side closest to it."""

    @property
    def area(self) -> float:
        """Net plan area."""
        return abs(polygon_area(self.outline)) - sum(abs(polygon_area(o)) for o in self.openings)


@dataclass
class SlabPlan:
    """What building the slab changes: the mesh plan and the joints that go."""

    mesh: MeshPlan
    removed_node_ids: list[int] = field(default_factory=list)
    """Joints only the replaced shells used."""
    quads: int = 0
    triangles: int = 0
    area: float = 0.0
    axis_deviation: float = 0.0
    """Largest angle between local axis 1 and the one asked for, degrees, over the
    shells of a section stiffer one way (0 when there are none)."""

    @property
    def element_ids(self) -> list[int]:
        return [e.id for e in self.mesh.new_elements]


# ───────────────────────────── reading ─────────────────────────────
def _coords(project: Project) -> dict[int, np.ndarray]:
    return {n.id: np.asarray(n.coords, dtype=float) for n in project.nodes}


def _tolerance(project: Project) -> float:
    return max(100.0 * default_tolerance(project), 1e-9)


def _is_flat(element: Any, coords: dict[int, np.ndarray], z: float, tol: float) -> bool:
    return isinstance(element, SHELL_ELEMENT_CLASSES) and all(
        abs(coords[n][2] - z) <= tol for n in element.nodes
    )


def slab_shells(project: Project, element_ids: Collection[int]) -> list[Any]:
    """The shells of ``element_ids``, checked to be one horizontal level."""
    chosen = set(element_ids)
    shells = [
        e for e in project.elements if e.id in chosen and isinstance(e, SHELL_ELEMENT_CLASSES)
    ]
    if not shells:
        return []
    coords, tol = _coords(project), _tolerance(project)
    z = float(coords[shells[0].nodes[0]][2])
    if not all(_is_flat(e, coords, z, tol) for e in shells):
        raise SlabOutlineError("The selected shells are not a horizontal slab at one elevation.")
    return shells


def _rings(
    shells: Sequence[Any], coords: dict[int, np.ndarray], tol: float
) -> tuple[list[Point2], list[list[Point2]]]:
    """The outline and the openings of a set of shells."""
    loops = [
        simplified([(float(coords[n][0]), float(coords[n][1])) for n in loop], tol)
        for loop in boundary_loops([e.nodes for e in shells])
    ]
    loops = sorted(
        (loop if polygon_area(loop) > 0.0 else loop[::-1] for loop in loops if len(loop) >= 3),
        key=lambda loop: -polygon_area(loop),
    )
    if not loops:
        raise SlabOutlineError("The selected shells have no outline.")
    outer, holes = loops[0], loops[1:]
    if not all(contains(outer, _inner_point(hole)) for hole in holes):
        raise SlabOutlineError(
            "The selected shells are in separate parts: select one connected slab."
        )
    return outer, holes


def plan_rings(
    shells: Sequence[Any], coords: dict[int, np.ndarray], tol: float
) -> tuple[list[list[Point2]], list[list[Point2]]]:
    """``(outlines, openings)`` of a level that may hold several separate slabs."""
    outlines: list[list[Point2]] = []
    openings: list[list[Point2]] = []
    for part in _parts(shells):
        try:
            outer, holes = _rings(part, coords, tol)
        except SlabOutlineError:  # parts that touch at a joint only, or no area
            continue
        outlines.append(outer)
        openings += holes
    return outlines, openings


def _inner_point(polygon: Sequence[Point2]) -> Point2:
    """A point strictly inside ``polygon``, near one of its edges."""
    a, b = max(
        ((polygon[k - 1], polygon[k]) for k in range(len(polygon))), key=lambda s: math.dist(*s)
    )
    length = math.dist(a, b)
    step = 1e-4 * length if polygon_area(polygon) > 0.0 else -1e-4 * length
    return (
        (a[0] + b[0]) / 2.0 - step * (b[1] - a[1]) / length,
        (a[1] + b[1]) / 2.0 + step * (b[0] - a[0]) / length,
    )


def read_slab(project: Project, element_ids: Collection[int]) -> SlabOutline:
    """The outline, the openings, the zones and the cell size of shells already meshed."""
    shells = slab_shells(project, element_ids)
    if not shells:
        raise SlabOutlineError("Select the shells of a horizontal slab first.")
    coords, tol = _coords(project), _tolerance(project)
    outer, holes = _rings(shells, coords, tol)

    areas: dict[int, float] = {}
    sides: list[float] = []
    for shell in shells:
        corners = [(float(coords[n][0]), float(coords[n][1])) for n in shell.nodes]
        area = abs(polygon_area(corners))
        areas[shell.section_id] = areas.get(shell.section_id, 0.0) + area
        # A right triangle is half a square of the same side.
        sides.append(math.sqrt(area if len(corners) == 4 else 2.0 * area))
    main = max(sorted(areas), key=lambda s: areas[s])
    zones = [
        SlabZone(tuple(_rings(part, coords, tol)[0]), section_id)
        for section_id in sorted(areas)
        if section_id != main
        for part in _parts([e for e in shells if e.section_id == section_id])
    ]
    mesh_sizes = [e.mesh_size for e in shells if getattr(e, "mesh_size", None) is not None]
    angles = [
        round(local_axis_angle([_plan_point(coords[n]) for n in e.nodes])) % 180
        for e in shells
        if len(e.nodes) == 4
    ]
    kinds = [e.type for e in shells]
    kind = max(sorted(set(kinds)), key=kinds.count)
    return SlabOutline(
        elevation=float(coords[shells[0].nodes[0]][2]),
        outline=tuple(outer),
        section_id=main,
        size=float(min(mesh_sizes)) if mesh_sizes else float(np.percentile(sides, 90)),
        openings=tuple(tuple(h) for h in holes),
        zones=tuple(zones),
        formulation=_QUAD_OF.get(kind, kind),
        supported_edges=True,
        axis_angle=float(max(sorted(set(angles)), key=angles.count)) if angles else 0.0,
    )


def _parts(shells: Sequence[Any]) -> list[list[Any]]:
    """Groups of shells joined along edges."""
    by_edge: dict[frozenset[int], list[int]] = {}
    for index, shell in enumerate(shells):
        for k in range(len(shell.nodes)):
            by_edge.setdefault(frozenset((shell.nodes[k - 1], shell.nodes[k])), []).append(index)
    neighbours: dict[int, set[int]] = {k: set() for k in range(len(shells))}
    for users in by_edge.values():
        for a in users:
            neighbours[a] |= set(users)
    out, seen = [], set()
    for start in range(len(shells)):
        if start in seen:
            continue
        stack, part = [start], []
        seen.add(start)
        while stack:
            here = stack.pop()
            part.append(here)
            for other in sorted(neighbours[here] - seen):
                seen.add(other)
                stack.append(other)
        out.append([shells[k] for k in sorted(part)])
    return out


def outline_of_joints(project: Project, node_ids: Collection[int]) -> tuple[float, list[Point2]]:
    """``(elevation, outline)`` around selected joints of one level.

    A selection has no order, so the outline is the joints' convex hull; a
    slab with a re-entrant corner is completed in the dialog's table.
    """
    coords, tol = _coords(project), _tolerance(project)
    points = [coords[n] for n in sorted(set(node_ids)) if n in coords]
    if len(points) < 3:
        raise SlabOutlineError("Select three or more joints of one level, or the shells of a slab.")
    z = float(points[0][2])
    if any(abs(p[2] - z) > tol for p in points):
        raise SlabOutlineError("The selected joints are not at one elevation.")
    ordered = sorted({(float(p[0]), float(p[1])) for p in points})

    def half(items: Sequence[Point2]) -> list[Point2]:
        chain: list[Point2] = []
        for p in items:
            while len(chain) >= 2 and polygon_area([chain[-2], chain[-1], p]) <= 0.0:
                chain.pop()
            chain.append(p)
        return chain[:-1]

    hull = simplified([*half(ordered), *half(ordered[::-1])], tol)
    if len(hull) < 3:
        raise SlabOutlineError("The selected joints are in line.")
    return z, hull


# ───────────────────────────── planning ─────────────────────────────
def _used_nodes(project: Project, replaced: set[int]) -> set[int]:
    """Joints that something besides the ``replaced`` shells needs."""
    used = {n for e in project.elements if e.id not in replaced for n in e.nodes}
    for node in project.nodes:
        if node.is_restrained or node.has_spring or any(node.mass):
            used.add(node.id)
    used |= {n for c in project.mp_constraints for n in (c.retained_node, c.constrained_node)}
    used |= {n for k in project.rigid_links for n in (k.retained_node, k.constrained_node)}
    used |= {d.retained_node for d in project.diaphragms}
    used |= {n for group in project.groups for n in group.node_ids}
    for pattern in project.load_patterns:
        used |= {load.node_id for load in getattr(pattern, "nodal_loads", ())}
        used |= {load.node_id for load in getattr(pattern, "imposed_displacements", ())}
        used |= {n for load in getattr(pattern, "floor_loads", ()) for n in load.nodes}
        used |= set(getattr(pattern, "node_ids", ()))
    if project.design is not None:
        used |= {c.node_id for slab in project.design.slabs for c in slab.columns}
    return used


def _plan_point(point: np.ndarray) -> Point2:
    return float(point[0]), float(point[1])


def plan_slab(project: Project, slab: SlabOutline, replaced_ids: Collection[int] = ()) -> SlabPlan:
    """The joints and shells of ``slab``; ``replaced_ids`` are the shells it takes the place of."""
    replaced = slab_shells(project, replaced_ids)
    gone = {e.id for e in replaced}
    coords, tol = _coords(project), _tolerance(project)
    z = slab.elevation
    if slab.formulation not in _TRIANGLE_OF:
        raise SlabOutlineError(f"{slab.formulation} is not a shell formulation.")
    known = {s.id for s in project.sections}
    if missing := {slab.section_id, *(zone.section_id for zone in slab.zones)} - known:
        raise SlabOutlineError(f"Section {min(missing)} does not exist.")

    used = _used_nodes(project, gone)
    # A diaphragm's centre-of-mass joint that no element touches is not a slab joint.
    floating = {d.retained_node for d in project.diaphragms} - {
        n for e in project.elements for n in e.nodes
    }
    level = {i: p for i, p in coords.items() if abs(p[2] - z) <= tol and i not in floating}
    fixed = [_plan_point(level[i]) for i in sorted(level) if i in used]
    lines: list[Segment] = []
    whole: list[Segment] = []
    others: list[tuple[int, Point2]] = []
    for element in project.elements:
        if element.id in gone:
            continue
        nodes = element.nodes
        if isinstance(element, SHELL_ELEMENT_CLASSES):
            stays = getattr(element, "mesh_size", None) is None
            for k in range(len(nodes)):
                a, b = nodes[k - 1], nodes[k]
                if a in level and b in level:
                    (whole if stays else lines).append(
                        (_plan_point(level[a]), _plan_point(level[b]))
                    )
            if all(n in level for n in nodes):
                middle = np.mean([level[n] for n in nodes], axis=0)
                others.append((element.id, _plan_point(middle)))
        elif (
            isinstance(element, (*FRAME_ELEMENT_CLASSES, TrussElement, CorotTrussElement))
            and nodes[0] in level
            and nodes[1] in level
        ):
            lines.append((_plan_point(level[nodes[0]]), _plan_point(level[nodes[1]])))
    for element_id, centre in others:
        if contains(slab.outline, centre) and not any(contains(o, centre) for o in slab.openings):
            raise SlabOutlineError(
                f"Shell {element_id} already covers part of this slab: select it too, so the new "
                "slab replaces it, or delete it."
            )
    for zone in slab.zones:
        ring = simplified(zone.outline, tol)
        if len(ring) < 3:
            raise SlabOutlineError("A zone needs three points that are not in line.")
        lines += [(ring[k - 1], ring[k]) for k in range(len(ring))]

    try:
        mesh = mesh_plan(
            slab.outline,
            slab.openings,
            size=slab.size,
            fixed=fixed,
            lines=lines,
            whole_lines=whole,
            tolerance=tol,
        )
    except PlanMeshError as exc:
        raise SlabOutlineError(str(exc)) from exc
    return _build(project, slab, mesh.points, mesh.cells, replaced, level, used)


def _build(
    project: Project,
    slab: SlabOutline,
    points: list[Point2],
    cells: list[tuple[int, ...]],
    replaced: list[Any],
    level: dict[int, np.ndarray],
    used: set[int],
) -> SlabPlan:
    tol = _tolerance(project)
    reusable = sorted(level)
    where = np.array([level[i][:2] for i in reusable]).reshape(-1, 2)
    # Of two joints at one place, the one something uses.
    first = np.array([0 if i in used else 1 for i in reusable])
    ids: list[int] = []
    new_nodes: list[Node] = []
    next_node = project.next_node_id()
    for x, y in points:
        found = np.array([], dtype=int)
        if len(reusable):
            found = np.flatnonzero(np.hypot(where[:, 0] - x, where[:, 1] - y) <= 2.0 * tol)
        if len(found):
            ids.append(reusable[int(found[np.argmin(first[found])])])
            continue
        new_nodes.append(Node(id=next_node, coords=(x, y, slab.elevation)))
        ids.append(next_node)
        next_node += 1

    down = bool(replaced) and _faces_down(replaced, level)
    layered = {s.id for s in project.sections if isinstance(s, LayeredShellSection)}
    deviation = 0.0
    turned = 0
    elements: list[Any] = []
    replacements: dict[int, list[int]] = {e.id: [] for e in replaced}
    source = _Sources(replaced, level)
    next_element = project.next_element_id()
    quads = 0
    for cell in cells:
        corners = [points[k] for k in cell]
        centre = (
            sum(p[0] for p in corners) / len(corners),
            sum(p[1] for p in corners) / len(corners),
        )
        section_id = slab.section_id
        for zone in slab.zones:
            if contains(zone.outline, centre):
                section_id = zone.section_id
        ordered, off = _turned(cell[::-1] if down else cell, points, slab.axis_angle)
        if section_id in layered:
            deviation = max(deviation, off)
            turned += off > 10.0
        nodes: Any = tuple(ids[k] for k in ordered)
        shell: Any
        if len(nodes) == 4:
            quads += 1
            shell = ShellMITC4Element(id=next_element, nodes=nodes, section_id=section_id)
            if slab.formulation != "ShellMITC4":
                shell = with_shell_formulation(shell, slab.formulation)
        else:
            triangle = (
                ShellNLDKGTElement
                if _TRIANGLE_OF[slab.formulation] == "ShellNLDKGT"
                else ShellDKGTElement
            )
            shell = triangle(id=next_element, nodes=nodes, section_id=section_id)
        elements.append(shell)
        origin = source.at(centre)
        if origin is not None:
            replacements[origin].append(next_element)
        next_element += 1

    if slab.supported_edges and new_nodes:
        new_nodes = _with_edge_supports(project, new_nodes, elements, level)
    kept = {n for e in elements for n in e.nodes} | used
    old_nodes = {n for e in replaced for n in e.nodes}
    notes = [
        f"Slab: {quads} quadrilateral and {len(elements) - quads} triangular shell(s), "
        f"{len(new_nodes)} new joint(s)."
    ]
    if turned:
        notes.append(
            f"{turned} shell(s) of a ribbed section have their local axis 1 more than 10° away "
            "from the ribs: their stiffness is turned with them."
        )
    return SlabPlan(
        mesh=MeshPlan(
            new_nodes=new_nodes,
            new_elements=elements,
            removed_element_ids=sorted(replacements),
            replacements=replacements,
            notes=notes,
        ),
        removed_node_ids=sorted(old_nodes - kept),
        quads=quads,
        triangles=len(elements) - quads,
        area=slab.area,
        axis_deviation=deviation,
    )


def local_axis_angle(corners: Sequence[Point2]) -> float:
    """Degrees from global X to local axis 1 of a horizontal shell, from its corners in order.

    OpenSees takes the line between the middles of sides 4-1 and 2-3 of a
    quadrilateral, and the first side of a triangle.
    """
    if len(corners) == 3:
        (ax, ay), (bx, by) = corners[:2]
        return math.degrees(math.atan2(by - ay, bx - ax))
    (x1, y1), (x2, y2), (x3, y3), (x4, y4) = corners
    return math.degrees(math.atan2(y2 + y3 - y1 - y4, x2 + x3 - x1 - x4))


def _turned(
    cell: Sequence[int], points: Sequence[Point2], angle: float
) -> tuple[tuple[int, ...], float]:
    """``cell`` started where its local axis 1 is closest to ``angle``, and how far it is."""

    def off(start: int) -> float:
        corners = [points[k] for k in (*cell[start:], *cell[:start])]
        return abs((local_axis_angle(corners) - angle + 180.0) % 360.0 - 180.0)

    def line(start: int) -> float:  # the ribs have no sense: 180 degrees off is on the line
        return min(off(start), 180.0 - off(start))

    best = min(range(len(cell)), key=lambda k: (round(line(k), 6), round(off(k), 6), k))
    return (*cell[best:], *cell[:best]), line(best)


def _faces_down(shells: Sequence[Any], level: dict[int, np.ndarray]) -> bool:
    """Whether most of the slab is wound clockwise seen from above (its normal is -Z)."""
    return sum(polygon_area([_plan_point(level[n]) for n in e.nodes]) for e in shells) < 0.0


class _Sources:
    """The replaced shell each new cell takes its loads and groups from."""

    def __init__(self, shells: Sequence[Any], level: dict[int, np.ndarray]) -> None:
        self._ids: list[int] = [e.id for e in shells]
        self._rings = [[_plan_point(level[n]) for n in e.nodes] for e in shells]
        self._centres = np.array(
            [np.mean(ring, axis=0) for ring in self._rings], dtype=float
        ).reshape(-1, 2)

    def at(self, p: Point2) -> int | None:
        """The shell under ``p``; the nearest one where the slab grew."""
        if not self._ids:
            return None
        distance = np.hypot(self._centres[:, 0] - p[0], self._centres[:, 1] - p[1])
        order = np.argsort(distance, kind="stable")
        for k in order[:16]:
            if contains(self._rings[int(k)], p):
                return self._ids[int(k)]
        inside = next((k for k, ring in enumerate(self._rings) if contains(ring, p)), None)
        return self._ids[int(order[0]) if inside is None else inside]


def _with_edge_supports(
    project: Project, new_nodes: list[Node], elements: list[Any], level: dict[int, np.ndarray]
) -> list[Node]:
    """New joints on a straight edge between two supported joints take their common restraints."""
    restraint = {n.id: n.restraint for n in project.nodes}
    position = {i: _plan_point(p) for i, p in level.items()}
    position |= {n.id: (n.coords[0], n.coords[1]) for n in new_nodes}
    fresh = {n.id for n in new_nodes}
    tol = _tolerance(project)
    given: dict[int, Restraint6] = {}
    for loop in boundary_loops([e.nodes for e in elements]):
        anchors = [k for k, n in enumerate(loop) if n not in fresh]
        for a, b in zip(anchors, [*anchors[1:], *anchors[:1]], strict=True):
            first, last = restraint[loop[a]], restraint[loop[b]]
            common = inherit_restraint(first, last)
            if common == FREE_RESTRAINT or a == b:
                continue
            stop = b if b > a else b + len(loop)
            between = [loop[k % len(loop)] for k in range(a + 1, stop)]
            ends = position[loop[a]], position[loop[b]]
            if all(point_segment(position[n], *ends)[0] <= tol for n in between):
                given |= dict.fromkeys(between, common)
    return [
        n.model_copy(update={"restraint": given[n.id]}) if n.id in given else n for n in new_nodes
    ]


def column_joints(project: Project, elevation: float) -> list[tuple[int, Point2]]:
    """``(joint, plan point)`` where a vertical frame member ends at ``elevation``."""
    coords, tol = _coords(project), _tolerance(project)
    found: set[int] = set()
    for element in project.elements:
        if not isinstance(element, FRAME_ELEMENT_CLASSES):
            continue
        a, b = (coords[n] for n in element.nodes)
        if math.hypot(b[0] - a[0], b[1] - a[1]) > 0.1 * abs(b[2] - a[2]):
            continue
        found |= {n for n in element.nodes if abs(coords[n][2] - elevation) <= tol}
    return [(n, _plan_point(coords[n])) for n in sorted(found)]


def _touches(ring: Sequence[Point2], p: Point2, tol: float) -> bool:
    """Whether ``p`` is inside ``ring`` or on it."""
    return contains(ring, p) or any(
        point_segment(p, ring[k - 1], ring[k])[0] <= 2.0 * tol for k in range(len(ring))
    )


def with_solid_heads(
    project: Project, slab: SlabOutline, side: float, section_id: int
) -> SlabOutline:
    """``slab`` with a square zone of ``section_id`` around every column under or on it.

    Where the square crosses the outline it ends there: only the part on the slab
    is meshed. A head that is already there is replaced.
    """
    if side <= 0.0:
        raise SlabOutlineError("The side of the solid heads must be positive.")
    tol = _tolerance(project)
    columns = [
        p for _node, p in column_joints(project, slab.elevation) if _touches(slab.outline, p, tol)
    ]
    if not columns:
        raise SlabOutlineError("No column ends at the slab: there is nowhere to put a solid head.")
    zones = tuple(
        z
        for z in slab.zones
        if z.section_id != section_id or not any(_touches(z.outline, p, tol) for p in columns)
    )
    heads = tuple(SlabZone(tuple(rectangle(p, side, side)), section_id) for p in columns)
    return replace(slab, zones=zones + heads)


def with_opening(slab: SlabOutline, opening: Sequence[Point2]) -> SlabOutline:
    """``slab`` with one opening more."""
    return replace(slab, openings=(*slab.openings, tuple(opening)))


__all__ = [
    "SlabOutline",
    "SlabOutlineError",
    "SlabPlan",
    "SlabZone",
    "circle",
    "column_joints",
    "local_axis_angle",
    "outline_of_joints",
    "plan_rings",
    "plan_slab",
    "read_slab",
    "rectangle",
    "slab_shells",
    "with_opening",
    "with_solid_heads",
]
