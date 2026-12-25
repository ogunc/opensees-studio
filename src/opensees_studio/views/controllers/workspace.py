"""The workspace picker of the status bar and the contextual tab it shows."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from opensees_studio.commands.project_info import SetWorkspaceCommand
from opensees_studio.core.workspaces import DEFAULT_WORKSPACE, WORKSPACES, workspace_of
from opensees_studio.views.controllers.shell import Shell
from opensees_studio.views.i18n import tr

if TYPE_CHECKING:
    from opensees_studio.views.ribbon import RibbonBar


class WorkspaceController(QObject):
    """Which contextual ribbon tab the project shows (``core.workspaces``).

    The choice is ``project.meta.workspace``: a wizard sets it when it builds
    the model, and :attr:`widget` (the picker the window puts in the status
    bar) changes it as one undo step. ``ribbon`` is the window's ribbon, asked
    for each time because the window builds it after its controllers.
    """

    def __init__(self, shell: Shell, *, ribbon: Callable[[], RibbonBar | None]) -> None:
        super().__init__(shell.window)
        self._vm = shell.vm
        self._log = shell.log
        self._ribbon = ribbon
        self.combo = QComboBox()
        for workspace in WORKSPACES.values():
            self.combo.addItem(tr(workspace.label), workspace.key)
            self.combo.setItemData(self.combo.count() - 1, tr(workspace.summary), 3)
        self.combo.setToolTip(
            tr("Workspace: the ribbon tab for the kind of structure. The menus never change.")
        )
        self.combo.currentIndexChanged.connect(self._on_combo_changed)
        #: Label and picker, as one widget for the status bar.
        self.widget = QWidget()
        row = QHBoxLayout(self.widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel(tr("Workspace:")))
        row.addWidget(self.combo)
        self._vm.projectChanged.connect(lambda _project: self.sync())
        self._vm.modelMutated.connect(self.sync)

    def current(self) -> str:
        """The key of the project's workspace (``general`` with no project)."""
        project = self._vm.project
        return DEFAULT_WORKSPACE if project is None else project.meta.workspace

    def set(self, key: str) -> None:
        """Switch the project to workspace ``key``, as one undo step."""
        project = self._vm.project
        if project is None or key == project.meta.workspace:
            return
        self._vm.apply_command(SetWorkspaceCommand(self._vm, key))
        self._log(tr("Workspace: {name}.").format(name=tr(workspace_of(key).label)))

    def sync(self) -> None:
        """Show the project's workspace in the picker and its tab in the ribbon."""
        key = self.current()
        index = self.combo.findData(workspace_of(key).key)
        if index >= 0 and index != self.combo.currentIndex():
            self.combo.blockSignals(True)
            self.combo.setCurrentIndex(index)
            self.combo.blockSignals(False)
        self.combo.setEnabled(self._vm.project is not None)
        ribbon = self._ribbon()
        if ribbon is not None:
            ribbon.set_workspace(workspace_of(key).key)

    def _on_combo_changed(self, _index: int) -> None:
        key = self.combo.currentData()
        if isinstance(key, str):
            self.set(key)
