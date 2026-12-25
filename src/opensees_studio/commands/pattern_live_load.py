"""Command behind Define → Pattern Live Load."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from opensees_studio.commands.base import ProjectCommand

if TYPE_CHECKING:
    from opensees_studio.core.pattern_live_load import PatternLivePlan
    from opensees_studio.viewmodels import ProjectViewModel


class SetPatternLiveLoadCommand(ProjectCommand):
    """Put a plan's patterns, cases, combinations and design settings in the project."""

    def __init__(self, vm: ProjectViewModel, plan: PatternLivePlan) -> None:
        super().__init__(vm, "Pattern live load")
        self._plan = plan
        self._old: tuple[list[Any], list[Any], list[Any], Any] | None = None

    def redo(self) -> None:
        project = self.project
        self._old = (
            list(project.load_patterns),
            list(project.analyses),
            list(project.combinations),
            project.design,
        )
        self._plan.apply(project)
        self._notify()

    def undo(self) -> None:
        if self._old is None:
            return
        project = self.project
        project.load_patterns[:], project.analyses[:], project.combinations[:] = self._old[:3]
        project.design = self._old[3]
        self._notify()


__all__ = ["SetPatternLiveLoadCommand"]
