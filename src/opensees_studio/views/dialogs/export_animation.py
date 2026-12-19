"""Display → Export Time-History Animation: the range, the frames and the one scale."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.services.transient_shapes import TransientShapes
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog

#: A video of about this many frames is what the dialog starts from.
TARGET_FRAMES = 150


@dataclass(frozen=True)
class AnimationOptions:
    """What to export: steps ``first`` to ``last``, every ``every``-th, at one ``scale``."""

    first: int
    last: int
    every: int
    scale: float

    @property
    def steps(self) -> list[int]:
        """The steps that become frames."""
        return list(range(self.first, self.last + 1, self.every))


class ExportAnimationDialog(FittedDialog):
    """Asks for the time range, the frame decimation and the deformation scale.

    The scale is one number for the whole video: the automatic one, from the
    largest response of the range, or the one typed in.
    """

    def __init__(self, shapes: TransientShapes, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export Time-History Animation")
        self._shapes = shapes
        self._time = shapes.time[: shapes.n_steps]
        layout = QVBoxLayout(self)
        note = QLabel("One scale for every frame, so the amplitudes can be compared.")
        note.setWordWrap(True)
        layout.addWidget(note)
        form = QFormLayout()
        start, end = float(self._time[0]), float(self._time[-1])
        self._from = FloatField()
        self._to = FloatField()
        for field, value in ((self._from, start), (self._to, end)):
            field.setRange(min(0.0, start), end)
            field.setValue(value)
            field.valueChanged.connect(self._refresh)
        self._from.setValue(start)
        form.addRow("From time (s):", self._from)
        form.addRow("To time (s):", self._to)
        self._every = QSpinBox()
        self._every.setRange(1, max(1, len(self._time)))
        self._every.setValue(max(1, len(self._time) // TARGET_FRAMES))
        self._every.valueChanged.connect(self._refresh)
        form.addRow("Take every Nth step:", self._every)
        self._auto = QCheckBox("Automatic scale")
        self._auto.setChecked(True)
        self._auto.toggled.connect(self._refresh)
        form.addRow(self._auto)
        self._scale = FloatField()
        self._scale.setRange(1e-12, 1e12)
        form.addRow("Deformation scale:", self._scale)
        self._frames = QLabel("")
        form.addRow("Video frames:", self._frames)
        layout.addLayout(form)
        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        layout.addWidget(self._buttons)
        self._refresh()

    def set_range(self, start: float, end: float) -> None:
        """Export from ``start`` to ``end`` seconds."""
        self._from.setValue(start)
        self._to.setValue(end)

    def set_every(self, every: int) -> None:
        """Take one step out of ``every``."""
        self._every.setValue(every)

    def set_scale(self, scale: float) -> None:
        """Use this scale instead of the automatic one."""
        self._auto.setChecked(False)
        self._scale.setValue(scale)

    def options(self) -> AnimationOptions:
        """The export as the fields describe it."""
        first, last = self._range()
        return AnimationOptions(first, last, int(self._every.value()), float(self._scale.value()))

    def _range(self) -> tuple[int, int]:
        """The first and last step inside the times asked for (at least one step)."""
        tolerance = 1e-9 * max(1.0, abs(float(self._time[-1])))
        n = len(self._time)
        first = int(np.searchsorted(self._time, self._from.value() - tolerance))
        last = int(np.searchsorted(self._time, self._to.value() + tolerance)) - 1
        first = min(max(first, 0), n - 1)
        return first, min(max(last, first), n - 1)

    def _refresh(self, *_args: object) -> None:
        first, last = self._range()
        self._scale.setEnabled(not self._auto.isChecked())
        if self._auto.isChecked():
            self._scale.setValue(self._shapes.auto_scale(first, last))
        count = len(range(first, last + 1, int(self._every.value())))
        self._frames.setText(tr("{n} of {steps} steps").format(n=count, steps=last - first + 1))
        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setEnabled(self._from.value() <= self._to.value() and self._scale.value() > 0.0)


def ask_animation_options(
    shapes: TransientShapes, parent: QWidget | None
) -> AnimationOptions | None:
    """Run the dialog; ``None`` when it was cancelled."""
    dialog = ExportAnimationDialog(shapes, parent)
    try:
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.options()
    finally:
        dialog.deleteLater()
