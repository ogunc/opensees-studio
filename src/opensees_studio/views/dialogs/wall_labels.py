"""Assign → Area → Pier and Spandrel Labels: which wall member the selected shells are."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog


class WallLabelsDialog(FittedDialog):
    """A pier and a spandrel label for the selected shells; an unticked one is left as it is."""

    def __init__(
        self,
        shells: Sequence[Any],
        labels: Mapping[str, Sequence[str]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Pier and Spandrel Labels"))
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("Apply to <b>{n}</b> selected shell(s).").format(n=len(shells))))
        form = QFormLayout()
        self._rows: dict[str, tuple[QCheckBox, QComboBox]] = {}
        for kind, text in (("pier", tr("Pier label")), ("spandrel", tr("Spandrel label"))):
            tick, box = QCheckBox(text), QComboBox()
            box.setEditable(True)
            box.addItem("")
            box.addItems(list(labels.get(kind, ())))
            current = {getattr(s, kind) for s in shells}
            shared = current.pop() if len(current) == 1 else None
            box.setCurrentText(shared or "")
            box.setToolTip(tr("Empty: takes the label off."))
            tick.setChecked(shared is not None)
            box.setEnabled(tick.isChecked())
            tick.toggled.connect(box.setEnabled)
            form.addRow(tick, box)
            self._rows[kind] = (tick, box)
        if not any(tick.isChecked() for tick, _box in self._rows.values()):
            self._rows["pier"][0].setChecked(True)
        layout.addLayout(form)
        note = QLabel(
            tr(
                "A pier is every shell with its label within a storey, so one label serves the "
                "whole height of a wall. A spandrel is the beam over an opening: every connected "
                "set of shells with its label. The results give the axial force, shear and moment "
                "of each one."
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

    def fields(self) -> dict[str, str | None]:
        """The labels to set (None: take it off), only those ticked."""
        return {
            kind: box.currentText().strip()[:64] or None
            for kind, (tick, box) in self._rows.items()
            if tick.isChecked()
        }


__all__ = ["WallLabelsDialog"]
