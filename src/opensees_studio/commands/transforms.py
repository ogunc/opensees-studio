"""Geometric transformation commands.

- :class:`MoveNodesCommand`     — translate nodes in place.
- :class:`ReplicateCommand`     — copy nodes (and elements connecting them)
  ``n_copies`` times along an offset.
- :class:`MirrorCommand`        — copy nodes (and connecting elements)
  reflected across a global plane (XY, YZ, or XZ).

For Replicate and Mirror, only elements whose **all** endpoint nodes
fall in the selected set are duplicated — partial-cut elements are
silently skipped, matching SAP/ETABS behavior.

All copies inherit the source node's restraint, mass, and name, and the
replicate carries the loads of the copied nodes and elements with it —
otherwise a copy of a loaded floor comes back empty.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from opensees_studio.commands.base import ProjectCommand
from opensees_studio.core import NodalLoad, PlainLoadPattern, PointElementLoad, UniformElementLoad
from opensees_studio.core.element_order import turned_round
from opensees_studio.core.joint_patterns import copy_to_new_nodes
from opensees_studio.core.support_springs import copy_support_springs

if TYPE_CHECKING:
    from opensees_studio.viewmodels import ProjectViewModel


# ─────────────────────────── Move ───────────────────────────
class MoveNodesCommand(ProjectCommand):
    """Translate selected nodes in place by ``offset``."""

    def __init__(
        self,
        vm: ProjectViewModel,
        node_ids: set[int],
        offset: tuple[float, float, float],
    ) -> None:
        super().__init__(vm, f"Move {len(node_ids)} node(s)")
        self._node_ids = set(node_ids)
        self._offset = offset
        self._previous: dict[int, tuple[float, float, float]] = {}

    def changes_nothing(self) -> bool:
        return not any(self._offset)

    def redo(self) -> None:
        dx, dy, dz = self._offset
        self._previous.clear()
        for i, n in enumerate(self.project.nodes):
            if n.id in self._node_ids:
                self._previous[n.id] = n.coords
                self.project.nodes[i] = n.model_copy(
                    update={"coords": (n.coords[0] + dx, n.coords[1] + dy, n.coords[2] + dz)}
                )
        self._notify()

    def undo(self) -> None:
        for i, n in enumerate(self.project.nodes):
            if n.id in self._previous:
                self.project.nodes[i] = n.model_copy(update={"coords": self._previous[n.id]})
        self._notify()


# ─────────────────────────── Replicate ───────────────────────────
class ReplicateCommand(ProjectCommand):
    """Copy selected nodes (and connecting elements) ``n_copies`` times."""

    def __init__(
        self,
        vm: ProjectViewModel,
        node_ids: set[int],
        element_ids: set[int],
        offset: tuple[float, float, float],
        n_copies: int = 1,
    ) -> None:
        if n_copies < 1:
            raise ValueError("n_copies must be ≥ 1.")
        super().__init__(vm, f"Replicate × {n_copies}")
        self._node_ids = set(node_ids)
        self._element_ids = set(element_ids)
        self._offset = offset
        self._n_copies = n_copies
        self._added_node_ids: set[int] = set()
        self._added_element_ids: set[int] = set()
        self._added_nodal_loads: list[tuple[PlainLoadPattern, NodalLoad]] = []
        self._added_element_loads: list[tuple[PlainLoadPattern, UniformElementLoad]] = []
        self._added_point_loads: list[tuple[PlainLoadPattern, PointElementLoad]] = []
        self._added_distributed_loads: list[tuple[PlainLoadPattern, Any]] = []
        # Surface, floor and imposed-displacement loads: (pattern, list name, load).
        self._added_area_loads: list[tuple[PlainLoadPattern, str, Any]] = []
        self._joint_patterns: list[Any] | None = None
        self._springs: tuple[list[Any], list[Any], list[Any]] | None = None

    def redo(self) -> None:
        dx, dy, dz = self._offset
        self._joint_patterns = list(self.project.joint_patterns)
        self._springs = (
            list(self.project.area_springs),
            list(self.project.line_springs),
            list(self.project.edge_springs),
        )
        # Snapshot the source nodes/elements once (won't change during redo).
        src_nodes = [n for n in self.project.nodes if n.id in self._node_ids]
        src_elements = [
            e
            for e in self.project.elements
            if e.id in self._element_ids and all(nid in self._node_ids for nid in e.nodes)
        ]
        next_node_id = self.project.next_node_id()
        next_elem_id = self.project.next_element_id()
        self._added_node_ids.clear()
        self._added_element_ids.clear()
        self._added_nodal_loads.clear()
        self._added_element_loads.clear()
        self._added_point_loads.clear()
        self._added_distributed_loads.clear()
        self._added_area_loads.clear()

        for k in range(1, self._n_copies + 1):
            mapping: dict[int, int] = {}
            for source_node in src_nodes:
                new_node = source_node.model_copy(
                    update={
                        "id": next_node_id,
                        "coords": (
                            source_node.coords[0] + k * dx,
                            source_node.coords[1] + k * dy,
                            source_node.coords[2] + k * dz,
                        ),
                    }
                )
                self.project.nodes.append(new_node)
                self._added_node_ids.add(next_node_id)
                mapping[source_node.id] = next_node_id
                next_node_id += 1
            element_mapping: dict[int, int] = {}
            for source_element in src_elements:
                new_elem = source_element.model_copy(
                    update={
                        "id": next_elem_id,
                        "nodes": tuple(mapping[nid] for nid in source_element.nodes),
                    }
                )
                self.project.elements.append(new_elem)
                self._added_element_ids.add(next_elem_id)
                element_mapping[source_element.id] = next_elem_id
                next_elem_id += 1
            self._copy_loads(mapping, element_mapping)
            copy_to_new_nodes(self.project, mapping)
            copy_support_springs(self.project, element_mapping)
        self._notify()

    def _copy_loads(self, node_mapping: dict[int, int], element_mapping: dict[int, int]) -> None:
        """Re-create the loads that sit on the copied nodes and elements.

        A copy of a loaded frame that comes back unloaded is not a copy of it:
        the nodes and elements are new, so their loads have to be created again
        against the new ids. Masses and restraints need nothing here — they are
        node fields, and ``model_copy`` already carried them over.

        Ground-motion and imposed-support patterns are deliberately left alone:
        copying a frame should not multiply a base motion.
        """
        for pattern in self.project.load_patterns:
            if not isinstance(pattern, PlainLoadPattern):
                continue
            for nodal_load in list(pattern.nodal_loads):
                if nodal_load.node_id in node_mapping:
                    copied_nodal_load = NodalLoad(
                        node_id=node_mapping[nodal_load.node_id],
                        forces=nodal_load.forces,
                    )
                    pattern.nodal_loads.append(copied_nodal_load)
                    self._added_nodal_loads.append((pattern, copied_nodal_load))
            for element_load in list(pattern.element_loads):
                if element_load.element_id in element_mapping:
                    copied_element_load = UniformElementLoad(
                        element_id=element_mapping[element_load.element_id],
                        wy=element_load.wy,
                        wz=element_load.wz,
                        wx=element_load.wx,
                    )
                    pattern.element_loads.append(copied_element_load)
                    self._added_element_loads.append((pattern, copied_element_load))
            for point_load in list(pattern.point_loads):
                if point_load.element_id in element_mapping:
                    copied_point_load = point_load.model_copy(
                        update={"element_id": element_mapping[point_load.element_id]}
                    )
                    pattern.point_loads.append(copied_point_load)
                    self._added_point_loads.append((pattern, copied_point_load))
            for dload in list(pattern.distributed_loads):
                if dload.element_id in element_mapping:
                    copied = dload.model_copy(
                        update={"element_id": element_mapping[dload.element_id]}
                    )
                    pattern.distributed_loads.append(copied)
                    self._added_distributed_loads.append((pattern, copied))
            for tload in list(pattern.temperature_loads):
                if tload.element_id in element_mapping:
                    copied_t = tload.model_copy(
                        update={"element_id": element_mapping[tload.element_id]}
                    )
                    pattern.temperature_loads.append(copied_t)
                    self._added_area_loads.append((pattern, "temperature_loads", copied_t))
            for sload in list(pattern.surface_loads):
                if sload.element_id in element_mapping:
                    copied_s = sload.model_copy(
                        update={"element_id": element_mapping[sload.element_id]}
                    )
                    pattern.surface_loads.append(copied_s)
                    self._added_area_loads.append((pattern, "surface_loads", copied_s))
            for fload in list(pattern.floor_loads):
                if all(n in node_mapping for n in fload.nodes):
                    copied_f = fload.model_copy(
                        update={"nodes": tuple(node_mapping[n] for n in fload.nodes)}
                    )
                    pattern.floor_loads.append(copied_f)
                    self._added_area_loads.append((pattern, "floor_loads", copied_f))
            for imposed in list(pattern.imposed_displacements):
                if imposed.node_id in node_mapping:
                    copied_i = imposed.model_copy(update={"node_id": node_mapping[imposed.node_id]})
                    pattern.imposed_displacements.append(copied_i)
                    self._added_area_loads.append((pattern, "imposed_displacements", copied_i))

    def undo(self) -> None:
        self.project.nodes[:] = [n for n in self.project.nodes if n.id not in self._added_node_ids]
        self.project.elements[:] = [
            e for e in self.project.elements if e.id not in self._added_element_ids
        ]
        # By identity, not by equality: two loads on the same node can be equal.
        for pattern, nodal_load in self._added_nodal_loads:
            pattern.nodal_loads[:] = [x for x in pattern.nodal_loads if x is not nodal_load]
        for pattern, element_load in self._added_element_loads:
            pattern.element_loads[:] = [x for x in pattern.element_loads if x is not element_load]
        for pattern, point_load in self._added_point_loads:
            pattern.point_loads[:] = [x for x in pattern.point_loads if x is not point_load]
        for pattern, dload in self._added_distributed_loads:
            pattern.distributed_loads[:] = [x for x in pattern.distributed_loads if x is not dload]
        for pattern, name, load in self._added_area_loads:
            items = getattr(pattern, name)
            items[:] = [x for x in items if x is not load]
        self._added_area_loads.clear()
        if self._joint_patterns is not None:
            self.project.joint_patterns[:] = self._joint_patterns
            self._joint_patterns = None
        if self._springs is not None:
            (
                self.project.area_springs[:],
                self.project.line_springs[:],
                self.project.edge_springs[:],
            ) = self._springs
            self._springs = None
        self._added_node_ids.clear()
        self._added_element_ids.clear()
        self._added_nodal_loads.clear()
        self._added_element_loads.clear()
        self._added_point_loads.clear()
        self._notify()


# ─────────────────────────── Mirror ───────────────────────────
Plane = Literal["XY", "YZ", "XZ"]


class MirrorCommand(ProjectCommand):
    """Copy selected nodes (and connecting elements) reflected across a global plane.

    Plane → axis flipped:
        - "XY" plane (z=0) → flips z
        - "YZ" plane (x=0) → flips x
        - "XZ" plane (y=0) → flips y
    """

    def __init__(
        self,
        vm: ProjectViewModel,
        node_ids: set[int],
        element_ids: set[int],
        plane: Plane,
    ) -> None:
        super().__init__(vm, f"Mirror across {plane} plane")
        self._node_ids = set(node_ids)
        self._element_ids = set(element_ids)
        self._plane = plane
        self._added_node_ids: set[int] = set()
        self._added_element_ids: set[int] = set()

    @staticmethod
    def _reflect(coords: tuple[float, float, float], plane: Plane) -> tuple[float, float, float]:
        x, y, z = coords
        if plane == "XY":
            return (x, y, -z)
        if plane == "YZ":
            return (-x, y, z)
        return (x, -y, z)  # XZ

    def _joints_of(self, element: Any) -> tuple[int, ...]:
        """The joints of the mirror image: a plane or solid element goes round the other way.

        A 2D element lies in X-Z, so a mirror across that plane leaves it as it is.
        """
        in_its_plane = self._plane == "XZ" and element.type != "Brick"
        return tuple(element.nodes) if in_its_plane else turned_round(element)

    def redo(self) -> None:
        src_nodes = [n for n in self.project.nodes if n.id in self._node_ids]
        src_elements = [
            e
            for e in self.project.elements
            if e.id in self._element_ids and all(nid in self._node_ids for nid in e.nodes)
        ]
        next_node_id = self.project.next_node_id()
        next_elem_id = self.project.next_element_id()
        self._added_node_ids.clear()
        self._added_element_ids.clear()
        mapping: dict[int, int] = {}

        for source_node in src_nodes:
            new_node = source_node.model_copy(
                update={
                    "id": next_node_id,
                    "coords": self._reflect(source_node.coords, self._plane),
                }
            )
            self.project.nodes.append(new_node)
            self._added_node_ids.add(next_node_id)
            mapping[source_node.id] = next_node_id
            next_node_id += 1
        for source_element in src_elements:
            new_elem = source_element.model_copy(
                update={
                    "id": next_elem_id,
                    "nodes": tuple(mapping[nid] for nid in self._joints_of(source_element)),
                }
            )
            self.project.elements.append(new_elem)
            self._added_element_ids.add(next_elem_id)
            next_elem_id += 1
        self._notify()

    def undo(self) -> None:
        self.project.nodes[:] = [n for n in self.project.nodes if n.id not in self._added_node_ids]
        self.project.elements[:] = [
            e for e in self.project.elements if e.id not in self._added_element_ids
        ]
        self._added_node_ids.clear()
        self._added_element_ids.clear()
        self._notify()
