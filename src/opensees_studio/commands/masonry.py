"""Commands for the masonry walls (Tools → Draw Wall, Define → Masonry Walls)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from opensees_studio.commands.base import ProjectCommand
from opensees_studio.core.masonry import MasonryWall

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


__all__ = ["SetMasonryWallsCommand"]
