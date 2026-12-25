"""Build a slab from its outline and openings, or replace a meshed one, in one undo step."""

from __future__ import annotations

from typing import TYPE_CHECKING

from opensees_studio.commands.buildings import constraints_without_nodes
from opensees_studio.commands.mesh import MeshCommand
from opensees_studio.core.groups import Group, colour_for, prune_groups
from opensees_studio.core.joint_patterns import prune_joint_patterns
from opensees_studio.core.slab_outline import SlabPlan
from opensees_studio.core.support_springs import prune_support_springs

if TYPE_CHECKING:
    from opensees_studio.viewmodels import ProjectViewModel


class BuildSlabCommand(MeshCommand):
    """The shells of a :class:`SlabPlan`, with what :class:`MeshCommand` carries over.

    On top of the mesh: the joints only the replaced shells used go, a diaphragm
    that listed joints of the old mesh lists the new ones, and a new slab gets
    a group with its ``group_name``.
    """

    def __init__(self, vm: ProjectViewModel, plan: SlabPlan, *, group_name: str = "") -> None:
        super().__init__(vm, plan.mesh, text=f"Slab: {len(plan.mesh.new_elements)} shell(s)")
        self._slab = plan
        self._group_name = group_name

    def _replace(self) -> None:
        project = self.project
        super()._replace()
        replaced = set(self._slab.mesh.removed_element_ids)
        before = (self._before or {}).get("elements", ())
        old = {n for e in before if e.id in replaced for n in e.nodes}
        new = tuple(n.id for n in self._slab.mesh.new_nodes)
        for k, diaphragm in enumerate(project.diaphragms):
            if new and old & set(diaphragm.constrained_nodes):
                project.diaphragms[k] = diaphragm.model_copy(
                    update={"constrained_nodes": (*diaphragm.constrained_nodes, *new)}
                )
        gone = set(self._slab.removed_node_ids)
        if gone:
            equal, links, diaphragms = constraints_without_nodes(project, gone)
            project.mp_constraints[:] = equal
            project.rigid_links[:] = links
            project.diaphragms[:] = diaphragms
            project.nodes[:] = [n for n in project.nodes if n.id not in gone]
        prune_groups(project)
        prune_joint_patterns(project)
        prune_support_springs(project)
        if self._group_name:
            project.groups.append(
                Group(
                    id=max((g.id for g in project.groups), default=0) + 1,
                    name=self._group_name,
                    element_ids=self._slab.element_ids,
                    colour=colour_for(len(project.groups)),
                )
            )


__all__ = ["BuildSlabCommand"]
