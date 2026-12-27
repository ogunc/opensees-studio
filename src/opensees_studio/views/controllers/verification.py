"""Help → Verify Calculations: the program checked on the user's own computer."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt

from opensees_studio.views.controllers.shell import Shell

if TYPE_CHECKING:
    from opensees_studio.views.dialogs.verification import VerificationDialog


class VerificationController(QObject):
    """Opens the verification window, one at a time. It needs no project."""

    def __init__(self, shell: Shell) -> None:
        super().__init__(shell.window)
        self._shell = shell
        self.dialog: VerificationDialog | None = None

    def show(self) -> None:
        """Help → Verify Calculations."""
        # The catalogue of cases loads the whole design package: not at start-up.
        from opensees_studio.views.dialogs.verification import VerificationDialog

        if self.dialog is None:
            self.dialog = VerificationDialog(self._shell.window, log=self._shell.log)
            self.dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self.dialog.destroyed.connect(self._forget)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def _forget(self) -> None:
        self.dialog = None
