"""Insert a planned building (``core.building.plan_building``) as one undo step.

The plan is checked against the project *before* anything is pushed, and goes
in whole, as one macro, or raises without touching the project. Both come from
:mod:`opensees_studio.commands.generated`, which every generator shares; this
module only says which parts of a :class:`BuildingPlan` are which.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from opensees_studio.commands.generated import insert_generated, model_problems
from opensees_studio.core.building import BuildingPlan
from opensees_studio.core.generated import GeneratedModel

if TYPE_CHECKING:
    from opensees_studio.core.project import Project
    from opensees_studio.viewmodels import ProjectViewModel


def generated_model(plan: BuildingPlan) -> GeneratedModel:
    """``plan`` as the model the shared insertion takes.

    The retained node of each diaphragm is a joint like any other: it goes in
    with the building's, before the diaphragm that names it.
    """
    return GeneratedModel(
        sections=plan.sections,
        nodes=[*plan.building.nodes, *plan.retained_nodes],
        elements=plan.building.elements,
        groups=plan.groups,
        storeys=plan.storeys,
        diaphragms=plan.diaphragms,
        grid=plan.grid,
        time_series=plan.time_series,
        patterns=plan.patterns,
        cases=plan.cases,
        pattern_loads=plan.pattern_loads,
        combinations=plan.combinations,
        mass_source=plan.mass_source,
        notes=plan.notes,
        workspace="building",
    )


def plan_problems(project: Project, plan: BuildingPlan) -> list[str]:
    """Why ``plan`` cannot be inserted into ``project`` as it is; empty when it can."""
    return model_problems(project, generated_model(plan))


def insert_building_plan(
    vm: ProjectViewModel, plan: BuildingPlan, *, text: str = "Create building"
) -> None:
    """Push ``plan`` into the open project as one undoable macro.

    Raises:
        ValueError: when the plan does not fit the project (nothing is pushed).
    """
    insert_generated(vm, generated_model(plan), text=text)


__all__ = ["generated_model", "insert_building_plan", "plan_problems"]
