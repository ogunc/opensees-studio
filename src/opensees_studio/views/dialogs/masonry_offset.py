"""Masonry → Move Walls and Replicate Walls: the offset, and how many copies."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog


class WallOffsetDialog(FittedDialog):
    """dX, dY, dZ for the selected walls; with ``copies`` also the number of copies."""

    def __init__(
        self,
        n_walls: int,
        *,
        copies: bool = False,
        length_unit: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Replicate Walls" if copies else "Move Walls")
        self.setProperty(TOPIC_PROPERTY, "masonry.select_walls")
        layout = QVBoxLayout(self)
        text = (
            tr("Replicate <b>{n}</b> selected wall(s), with their doors and windows.")
            if copies
            else tr("Move <b>{n}</b> selected wall(s), with their doors and windows.")
        )
        layout.addWidget(QLabel(text.format(n=n_walls)))
        form = QFormLayout()
        self._fields: list[FloatField] = []
        for label in ("dX:", "dY:", "dZ:"):
            field = FloatField()
            field.setRange(-1e9, 1e9)
            if length_unit:
                field.setSuffix(f" {length_unit}")
            form.addRow(label, field)
            self._fields.append(field)
        self._copies = QSpinBox()
        self._copies.setRange(1, 200)
        self._copies.setValue(1)
        if copies:
            form.addRow("Number of copies:", self._copies)
        layout.addLayout(form)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def offset(self) -> tuple[float, float, float]:
        dx, dy, dz = (field.value() for field in self._fields)
        return (dx, dy, dz)

    def set_offset(self, dx: float, dy: float, dz: float) -> None:
        for field, value in zip(self._fields, (dx, dy, dz), strict=True):
            field.setValue(value)

    def n_copies(self) -> int:
        return self._copies.value()


__all__ = ["WallOffsetDialog"]
