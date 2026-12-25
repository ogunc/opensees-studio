"""The Masonry menu and ribbon tab: the walls, their selection, and moving them.

* Masonry Walls (``edit_walls``) edits every wall, its doors, windows and
  hand-placed columns, and shows its confinement.
* Select Walls (``select_walls``) arms the tool that picks walls in the
  viewport (``views.tools.select_walls``); the walls chosen are
  :attr:`MasonryController.selected`, drawn in the selection colour.
* Simplified Check (``simplified_check``) runs the quick check of the walls
  with the NTC-M 2023 simplified method (``core.masonry.simplified``) and
  keeps its data in ``Project.masonry_check``.
* Reinforced Walls (``reinforced_walls``) designs the reinforced walls with
  TMS 402 (``core.masonry.tms402_check``) and keeps its data in
  ``Project.masonry_check.tms402``.
* Move, Replicate and Delete Walls act on that selection, each in one undo
  step (``core.masonry.edit``). Edit → Delete (Del) deletes the selected
  walls too, with the joints and elements selected
  (``ModelToolsController.delete_selection``).

Draw Wall is ``DrawingController.draw_wall``, a tool of the window's tool group.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import QObject
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QDialog, QMenu, QMessageBox

from opensees_studio.commands.masonry import SetMasonryCheckCommand, SetMasonryWallsCommand
from opensees_studio.core.masonry import MasonryWall
from opensees_studio.core.masonry.edit import delete_walls, move_walls, replicate_walls
from opensees_studio.core.units import labels_for
from opensees_studio.views.controllers.shell import Shell
from opensees_studio.views.dialogs.masonry_offset import WallOffsetDialog
from opensees_studio.views.dialogs.masonry_simplified import SimplifiedCheckDialog
from opensees_studio.views.dialogs.masonry_tms402 import ReinforcedWallsDialog
from opensees_studio.views.dialogs.masonry_walls import MasonryWallsDialog
from opensees_studio.views.i18n import tr
from opensees_studio.views.tools import ToolController
from opensees_studio.views.tools.select_walls import SelectWallsTool


class MasonryController(QObject):
    """Edits ``Project.masonry_walls``; owns the selection of walls.

    ``tools`` is the window's ``ToolController``; ``check_select`` ticks the
    Select button of the tool group when Select Walls gives up; ``action`` is
    the window's ``action(id)``, for the commands :meth:`build_menu` lays out.
    """

    def __init__(
        self,
        shell: Shell,
        *,
        tools: ToolController | None = None,
        check_select: Callable[[], None] | None = None,
        action: Callable[[str], QAction] | None = None,
    ) -> None:
        super().__init__(shell.window)
        self._shell = shell
        self._vm = shell.vm
        self._window = shell.window
        self._tools = tools
        self._check_select = check_select
        self._action = action
        #: The ids of the walls chosen with Select Walls (or Select All Walls).
        self.selected: set[int] = set()
        self.select_tool: SelectWallsTool | None = None
        self._vm.modelMutated.connect(self._prune)
        self._vm.projectChanged.connect(lambda *_: self.clear_selection())

    def build_menu(
        self, menu: QMenu, *, tools: Sequence[QAction], toggles: Sequence[QAction]
    ) -> None:
        """Lay out the Masonry menu: the two tools, the walls, the selection, what shows."""
        assert self._action is not None
        menu.addActions(list(tools))
        menu.addSeparator()
        menu.addAction(self._action("masonry.masonry_walls"))
        menu.addAction(self._action("masonry.simplified_check"))
        menu.addAction(self._action("masonry.reinforced_walls"))
        menu.addSeparator()
        for name in ("select_all_walls", "clear_wall_selection"):
            menu.addAction(self._action(f"masonry.{name}"))
        menu.addSeparator()
        for name in ("move_walls", "replicate_walls", "delete_walls"):
            menu.addAction(self._action(f"masonry.{name}"))
        menu.addSeparator()
        menu.addActions(list(toggles))

    # ── the dialog ──────────────────────────────────────────────────
    def edit_walls(self) -> None:
        """Masonry → Masonry Walls."""
        project = self._vm.project
        if project is None:
            return
        dlg = MasonryWallsDialog(project, self._window)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        walls = dlg.walls()
        if walls == list(project.masonry_walls):
            return
        self._apply(walls, None, f"Masonry walls set: {len(walls)}.")

    def simplified_check(self) -> None:
        """Masonry → Simplified Check: the walls against the NTC-M simplified method."""
        project = self._vm.project
        if project is None:
            return
        if not project.masonry_walls:
            QMessageBox.information(
                self._window,
                tr("Masonry"),
                tr("Draw the walls first: Masonry → Draw Wall or Masonry Walls."),
            )
            return
        dlg = SimplifiedCheckDialog(project, self._window)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            settings = dlg.settings()
        except ValueError:
            return
        if settings == (project.masonry_check or type(settings)()):
            return
        try:
            self._vm.apply_command(SetMasonryCheckCommand(self._vm, settings))
            self._shell.log("Masonry simplified check data saved.")
        except Exception as exc:
            QMessageBox.critical(self._window, tr("Masonry"), str(exc))

    def reinforced_walls(self) -> None:
        """Masonry → Reinforced Walls: the TMS 402 design of the reinforced walls."""
        project = self._vm.project
        if project is None:
            return
        if not any(w.kind == "reinforced" for w in project.masonry_walls):
            QMessageBox.information(
                self._window,
                tr("Masonry"),
                tr("No wall is reinforced masonry: set the kind of a wall in Masonry Walls."),
            )
            return
        dlg = ReinforcedWallsDialog(project, self._window)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            settings = dlg.settings()
        except ValueError:
            return
        if settings == (project.masonry_check or type(settings)()):
            return
        try:
            self._vm.apply_command(SetMasonryCheckCommand(self._vm, settings))
            self._shell.log("Reinforced masonry wall data saved.")
        except Exception as exc:
            QMessageBox.critical(self._window, tr("Masonry"), str(exc))

    # ── selection ───────────────────────────────────────────────────
    def select_walls(self) -> None:
        """Masonry → Select Walls: arm the tool that picks walls in the viewport."""
        if self._vm.project is None or self._tools is None:
            self._give_up()
            return
        canvas = self._shell.canvas()
        if self.select_tool is None or self.select_tool.canvas is not canvas:
            self.select_tool = SelectWallsTool(
                canvas, self._vm, self.toggle, self.clear_selection, self._window
            )
            self.select_tool.statusChanged.connect(
                lambda msg: self._window.statusBar().showMessage(msg)
            )
        self._tools.set_active(self.select_tool)
        self._show()

    def toggle(self, wall_id: int | None) -> None:
        """A click of Select Walls: the wall in or out; None (nothing) clears."""
        if wall_id is None:
            self.selected.clear()
        elif wall_id in self.selected:
            self.selected.discard(wall_id)
        else:
            self.selected.add(wall_id)
        self._show()
        self._window.statusBar().showMessage(self._summary(), 5000)

    def select_all(self) -> None:
        """Masonry → Select All Walls."""
        project = self._vm.project
        self.selected = {w.id for w in project.masonry_walls} if project is not None else set()
        self._show()
        self._window.statusBar().showMessage(self._summary(), 5000)

    def clear_selection(self) -> None:
        """Masonry → Clear Wall Selection (and Esc in Select Walls)."""
        self.selected.clear()
        self._show()

    # ── edits of the selection ──────────────────────────────────────
    def move_walls(self) -> None:
        """Masonry → Move Walls: by an offset, with their openings."""
        offset = self._ask_offset(copies=False)
        if offset is None:
            return
        project = self._vm.project
        assert project is not None
        walls = move_walls(project.masonry_walls, self.selected, offset[0])
        self._apply(walls, f"Move {len(self.selected)} wall(s)", "Walls moved.")

    def replicate_walls(self) -> None:
        """Masonry → Replicate Walls: copies at an offset, each from the last."""
        offset = self._ask_offset(copies=True)
        if offset is None:
            return
        project = self._vm.project
        assert project is not None
        walls = replicate_walls(project.masonry_walls, self.selected, offset[0], offset[1])
        added = len(walls) - len(project.masonry_walls)
        self._apply(walls, f"Replicate {len(self.selected)} wall(s)", f"{added} wall(s) added.")

    def delete_walls(self) -> None:
        """Masonry → Delete Walls."""
        project = self._vm.project
        if project is None or not self._needs_selection():
            return
        count = len(self.selected)
        walls = delete_walls(project.masonry_walls, self.selected)
        self.selected.clear()
        self._apply(walls, f"Delete {count} wall(s)", f"{count} wall(s) deleted.")

    # ── helpers ─────────────────────────────────────────────────────
    def _needs_selection(self) -> bool:
        if self.selected:
            return True
        QMessageBox.information(
            self._window,
            tr("Masonry"),
            tr("Select the walls first: Masonry → Select Walls, then click them."),
        )
        return False

    def _ask_offset(self, *, copies: bool) -> tuple[tuple[float, float, float], int] | None:
        project = self._vm.project
        if project is None or not self._needs_selection():
            return None
        dlg = WallOffsetDialog(
            len(self.selected),
            copies=copies,
            length_unit=labels_for(project.meta.units).length,
            parent=self._window,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return dlg.offset(), dlg.n_copies()

    def _apply(self, walls: list[MasonryWall], text: str | None, message: str) -> None:
        try:
            self._vm.apply_command(SetMasonryWallsCommand(self._vm, walls, text=text))
            self._shell.log(message)
        except Exception as exc:
            QMessageBox.critical(self._window, tr("Masonry Walls"), str(exc))
        self._show()

    def _prune(self, *_args: object) -> None:
        """An undo or an edit may have removed walls the selection names."""
        project = self._vm.project
        ids = {w.id for w in project.masonry_walls} if project is not None else set()
        if self.selected - ids:
            self.selected &= ids
            self._show()

    def _show(self) -> None:
        self._shell.canvas().set_masonry_selection(self.selected)
        self._shell.refresh_actions()  # Edit → Delete follows the walls too

    def _summary(self) -> str:
        if not self.selected:
            return tr("No wall selected.")
        return tr("{n} wall(s) selected.").format(n=len(self.selected))

    def _give_up(self) -> None:
        if self._check_select is not None:
            self._check_select()
        if self._tools is not None:
            self._tools.set_active(None)
