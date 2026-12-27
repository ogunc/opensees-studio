"""Write generated lateral loads (seismic, wind) as Plain load patterns, one undo step.

A pattern whose name is already in the model (the combination generator's
empty ``EQ X``, or an earlier run) gets its loads replaced, so the cases
and combinations that use it stay as they are; every other name gets a new
pattern and a linear static case.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from opensees_studio.commands import (
    AddAnalysisCasesCommand,
    AddLoadPatternCommand,
    AddTimeSeriesCommand,
    SetPatternLoadsCommand,
)
from opensees_studio.core import NodalLoad, PlainLoadPattern, make_load_cases
from opensees_studio.viewmodels import ProjectViewModel


def write_nodal_patterns(
    vm: ProjectViewModel, planned: Sequence[tuple[str, list[NodalLoad]]], title: str
) -> list[str]:
    """Write ``(pattern name, nodal loads)`` pairs as one macro called ``title``; returns the names."""
    return write_patterns(vm, [(name, {"nodal_loads": loads}) for name, loads in planned], title)


def write_patterns(
    vm: ProjectViewModel, planned: Sequence[tuple[str, dict[str, list[Any]]]], title: str
) -> list[str]:
    """Write ``(pattern name, {load list: loads})`` pairs as one macro; returns the names.

    An existing pattern gets the lists named replaced, and keeps the others.
    """
    project = vm.project
    assert project is not None
    existing = {
        p.name: p for p in project.load_patterns if isinstance(p, PlainLoadPattern) and p.name
    }
    stack = vm.undo_stack
    stack.beginMacro(f"{title}: {', '.join(n for n, _ in planned)}")
    try:
        new = [name for name, _ in planned if name not in existing]
        series, patterns, cases = make_load_cases(project, new)
        fresh = {p.name: p for p in patterns}
        for ts in series:
            vm.apply_command(AddTimeSeriesCommand(vm, ts))
        for name, loads in planned:
            if name in existing:
                vm.apply_command(SetPatternLoadsCommand(vm, existing[name].id, loads))
            else:
                pattern = fresh[name].model_copy(update=loads)
                vm.apply_command(AddLoadPatternCommand(vm, pattern))
        if cases:
            vm.apply_command(AddAnalysisCasesCommand(vm, list(cases)))
    finally:
        stack.endMacro()
    return [name for name, _ in planned]
