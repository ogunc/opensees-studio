"""Assign → Frame → Auto Mesh, for area objects: the largest cell Run meshes a shell into."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog


class AreaMeshDialog(FittedDialog):
    """Whether the selected shells are area objects, and the size of their cells."""

    def __init__(
        self, n_selected: int, current: float | None, default: float, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Auto Mesh Areas")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("Apply to <b>{n}</b> selected shell(s).").format(n=n_selected)))
        self.enabled = QCheckBox("Mesh into a grid before each run")
        self.enabled.setChecked(current is not None)
        self.cell_size = FloatField()
        self.cell_size.setRange(1e-9, 1e12)
        self.cell_size.setValue(current if current is not None else default)
        form = QFormLayout()
        form.addRow(self.enabled)
        form.addRow("Maximum cell size:", self.cell_size)
        layout.addLayout(form)
        note = QLabel(
            tr(
                "Run replaces each area by a grid of cells no larger than this. Areas that "
                "share an edge get the same divisions on it, and every joint on an edge and "
                "every beam along it becomes a grid line, so the slab and its beams connect."
            )
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.enabled.toggled.connect(self.cell_size.setEnabled)
        self.cell_size.setEnabled(self.enabled.isChecked())

    def mesh_size(self) -> float | None:
        """The cell size, or ``None`` when the shells stay as drawn."""
        return float(self.cell_size.value()) if self.enabled.isChecked() else None


__all__ = ["AreaMeshDialog"]
