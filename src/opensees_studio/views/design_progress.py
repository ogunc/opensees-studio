"""A progress bar with Cancel for a design check that runs on the GUI thread.

The steel check and the auto select call ``progress(done, total)`` as they go;
an instance of :class:`DesignProgress` is that callback. It shows the dialog
once the work lasts a moment, keeps the window painting, and raises
:exc:`~opensees_studio.services.steel_design.CheckCancelledError` when the user
presses Cancel, which the caller catches.
"""

from __future__ import annotations

from types import TracebackType

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QProgressDialog, QWidget

from opensees_studio.services.steel_design import CheckCancelledError
from opensees_studio.views.i18n import tr


class DesignProgress:
    """``progress(done, total)`` for a check, shown as a modal bar with Cancel."""

    def __init__(self, parent: QWidget | None, title: str, label: str) -> None:
        self._label = label
        self._dialog = QProgressDialog(label, tr("Cancel"), 0, 0, parent)
        self._dialog.setWindowTitle(title)
        self._dialog.setWindowModality(Qt.WindowModality.WindowModal)
        self._dialog.setMinimumDuration(400)
        self._dialog.setAutoClose(False)
        self._dialog.setAutoReset(False)

    def __call__(self, done: int, total: int) -> None:
        self._dialog.setMaximum(max(total, 1))
        self._dialog.setValue(min(done, max(total, 1)))
        self._dialog.setLabelText(f"{self._label} {done} / {total}")
        QApplication.processEvents()
        if self._dialog.wasCanceled():
            raise CheckCancelledError

    def __enter__(self) -> DesignProgress:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        return self

    def __exit__(
        self,
        _type: type[BaseException] | None,
        _value: BaseException | None,
        _traceback: TracebackType | None,
    ) -> None:
        QApplication.restoreOverrideCursor()
        self._dialog.close()
        self._dialog.deleteLater()
