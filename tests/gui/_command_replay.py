"""Build a project again through the commands the interface pushes on its undo stack.

``replay`` starts a blank project the way File → New does (``new_project`` with
the dimensions and units of the target) and adds what the target holds with the
command each dialog or tool uses: the project information, the material and
section libraries, nodes drawn bare and then given their restraints and masses
(Assign → Joint), elements, equal-DOF constraints, ground-motion records, time series, load patterns
and their loads (Assign → Joint Loads, Frame Loads, imposed displacements),
and the analysis cases (Analyze → Cases). Saving the result must give the bytes
of the target: what does not come out the same is something the interface
cannot express.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from opensees_studio.commands.analysis import AddAnalysisCasesCommand
from opensees_studio.commands.constraints import AddEqualDOFConstraintCommand
from opensees_studio.commands.elements import AddElementsCommand
from opensees_studio.commands.ground_motions import AddGroundMotionCommand
from opensees_studio.commands.loads import (
    AddElementLoadsCommand,
    AddNodalLoadsCommand,
    AddPatternLoadsCommand,
)
from opensees_studio.commands.materials import AddMaterialsCommand
from opensees_studio.commands.nodes import AddNodesCommand, SetMassCommand, SetRestraintCommand
from opensees_studio.commands.project_info import SetProjectMetaCommand
from opensees_studio.commands.sections import AddSectionsCommand
from opensees_studio.commands.series_and_patterns import (
    AddLoadPatternCommand,
    AddTimeSeriesCommand,
)
from opensees_studio.core import Node, PlainLoadPattern, Project

FREE = (False,) * 6
NO_MASS = (0.0,) * 6


def _groups(items: list[Any], key: Any) -> dict[Any, list[int]]:
    """``items`` grouped by ``key(item)``, in the order each key first appears."""
    out: dict[Any, list[int]] = defaultdict(list)
    for item in items:
        out[key(item)].append(item)
    return out


def replay(vm: Any, target: Project) -> Project:
    """Build ``target`` in ``vm`` command by command; returns the view model's project."""
    vm.new_project(target.ndm, target.ndf, units=target.meta.units)
    vm.apply_command(SetProjectMetaCommand(vm, target.meta.model_copy(deep=True)))
    if target.materials:
        vm.apply_command(AddMaterialsCommand(vm, [m.model_copy() for m in target.materials]))
    if target.sections:
        vm.apply_command(AddSectionsCommand(vm, [s.model_copy() for s in target.sections]))

    bare = [Node(id=n.id, name=n.name, coords=n.coords) for n in target.nodes]
    vm.apply_command(AddNodesCommand(vm, bare))
    for restraint, nodes in _groups(target.nodes, lambda n: n.restraint).items():
        if restraint != FREE:
            vm.apply_command(SetRestraintCommand(vm, {n.id for n in nodes}, restraint))
    for mass, nodes in _groups(target.nodes, lambda n: n.mass).items():
        if mass != NO_MASS:
            vm.apply_command(SetMassCommand(vm, {n.id for n in nodes}, mass))

    if target.elements:
        vm.apply_command(AddElementsCommand(vm, [e.model_copy() for e in target.elements]))
    for constraint in target.mp_constraints:
        vm.apply_command(AddEqualDOFConstraintCommand(vm, constraint.model_copy()))
    for record in target.ground_motions:
        vm.apply_command(AddGroundMotionCommand(vm, record.model_copy()))
    for series in target.time_series:
        vm.apply_command(AddTimeSeriesCommand(vm, series.model_copy(deep=True)))

    for pattern in target.load_patterns:
        if not isinstance(pattern, PlainLoadPattern):
            vm.apply_command(AddLoadPatternCommand(vm, pattern.model_copy(deep=True)))
            continue
        empty = pattern.model_copy(
            update={"nodal_loads": [], "element_loads": [], "imposed_displacements": []}
        )
        vm.apply_command(AddLoadPatternCommand(vm, empty))
        for forces, loads in _groups(pattern.nodal_loads, lambda x: x.forces).items():
            vm.apply_command(
                AddNodalLoadsCommand(vm, {x.node_id for x in loads}, forces, pattern_id=pattern.id)
            )
        for (wy, wz, wx), loads in _groups(
            pattern.element_loads, lambda x: (x.wy, x.wz, x.wx)
        ).items():
            vm.apply_command(
                AddElementLoadsCommand(
                    vm, {x.element_id for x in loads}, wy, wz, wx, pattern_id=pattern.id
                )
            )
        if pattern.imposed_displacements:
            vm.apply_command(
                AddPatternLoadsCommand(
                    vm,
                    "imposed_displacements",
                    [x.model_copy() for x in pattern.imposed_displacements],
                    pattern_id=pattern.id,
                )
            )

    if target.analyses:
        vm.apply_command(AddAnalysisCasesCommand(vm, [c.model_copy() for c in target.analyses]))
    project: Project = vm.project
    return project
