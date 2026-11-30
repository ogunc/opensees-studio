"""Commands for the masonry walls and their quick check (the Masonry menu)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from opensees_studio.commands.base import ProjectCommand
from opensees_studio.core.masonry import MasonryWall
from opensees_studio.core.masonry.simplified import SimplifiedCheckSettings

if TYPE_CHECKING:
    from opensees_studio.viewmodels import ProjectViewModel


class SetMasonryWallsCommand(ProjectCommand):
    """Replace the project's masonry walls: one undo step for a drawn wall or a dialog."""

    def __init__(
        self, vm: ProjectViewModel, walls: list[MasonryWall], text: str | None = None
    ) -> None:
        super().__init__(vm, text or f"Set {len(walls)} masonry wall(s)")
        self._new = list(walls)
        self._old: list[MasonryWall] = []

    def check(self) -> None:
        seen: set[int] = set()
        for wall in self._new:
            if wall.id in seen:
                raise ValueError(f"Two masonry walls have the id {wall.id}.")
            seen.add(wall.id)

    def redo(self) -> None:
        self._old = list(self.project.masonry_walls)
        self.project.masonry_walls[:] = self._new
        self._notify()

    def undo(self) -> None:
        self.project.masonry_walls[:] = self._old
        self._notify()


class SetMasonryCheckCommand(ProjectCommand):
    """Set the settings of Masonry → Simplified Check (``Project.masonry_check``)."""

    def __init__(self, vm: ProjectViewModel, settings: SimplifiedCheckSettings | None) -> None:
        super().__init__(vm, "Set the masonry simplified check")
        self._new = settings
        self._old: SimplifiedCheckSettings | None = None

    def redo(self) -> None:
        self._old = self.project.masonry_check
        self.project.masonry_check = self._new
        self._notify()

    def undo(self) -> None:
        self.project.masonry_check = self._old
        self._notify()


__all__ = ["SetMasonryCheckCommand", "SetMasonryWallsCommand"]
