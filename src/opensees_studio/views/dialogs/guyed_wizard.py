"""Guyed mast wizard: the telecom tower wizard with a page of guy levels.

The mast is a straight lattice (the geometry page starts straight, three legs);
the Guys page lists the guy levels: the elevation on the mast, the radius and
elevation of the anchors, the strand and its initial tension as a percentage
of the breaking strength. The plan is
:func:`opensees_studio.core.towers.guyed.plan_guyed`.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from opensees_studio.core.towers.guyed import STRANDS, GuyLevel
from opensees_studio.core.warehouse import length_from_m
from opensees_studio.views.dialogs.parametric_wizard import CompletablePage, check_text
from opensees_studio.views.dialogs.tower_wizard import TowerWizard
from opensees_studio.views.float_field import format_float
from opensees_studio.views.i18n import tr

_HEADERS = ("Elevation", "Anchor radius", "Anchor elevation", "Strand", "Initial tension (%)")


class GuyedWizard(TowerWizard):
    """Collects a guyed mast: the tower pages plus its guy levels."""

    TITLE = "Guyed Mast Wizard"
    TOPIC = "define.guyed"

    def __init__(self, sections: list[Any], **kwargs: Any) -> None:
        self._guy_error = ""
        super().__init__(sections, **kwargs)
        self._taper.setValue(0.0)
        self._base_width.setValue(self._top_width.value())
        self._panels.setValue(20)
        m = length_from_m(1.0, self._units)
        self.add_guy(15.0 * m, 18.0 * m, "EHS 3/8")
        self.add_guy(self._height.value(), 18.0 * m, "EHS 1/2")
        self._refresh()

    def _extra_pages(self) -> tuple[Any, ...]:
        page = CompletablePage()
        page.complete_check = lambda: not self._guy_error
        page.setTitle("Guys")
        page.setSubTitle(
            "One guy per leg at each level, out to an anchor in the direction of the leg."
        )
        layout = QVBoxLayout(page)
        self.guys_table = QTableWidget(0, len(_HEADERS))
        self.guys_table.setHorizontalHeaderLabels([tr(h) for h in _HEADERS])
        self.guys_table.itemChanged.connect(self._refresh_guys)
        layout.addWidget(self.guys_table)
        buttons = QHBoxLayout()
        add = QPushButton(tr("Add Level"))
        add.clicked.connect(
            lambda: self.add_guy(self._height.value(), length_from_m(18.0, self._units), "EHS 1/2")
        )
        remove = QPushButton(tr("Remove Level"))
        remove.clicked.connect(self._remove_guy)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self._guy_note = QLabel()
        self._guy_note.setWordWrap(True)
        layout.addWidget(self._guy_note)
        self._page_guys = page
        return (page,)

    def add_guy(self, elevation: float, radius: float, strand: str, tension: float = 10.0) -> None:
        table = self.guys_table
        row = table.rowCount()
        table.blockSignals(True)
        table.insertRow(row)
        for col, value in ((0, elevation), (1, radius), (2, 0.0), (4, tension)):
            table.setItem(row, col, QTableWidgetItem(format_float(value)))
        combo = QComboBox()
        for name in STRANDS:
            combo.addItem(name, userData=name)
        combo.setCurrentIndex(max(combo.findData(strand), 0))
        combo.currentIndexChanged.connect(self._refresh_guys)
        table.setCellWidget(row, 3, combo)
        table.blockSignals(False)
        self._refresh_guys()

    def _remove_guy(self) -> None:
        row = self.guys_table.currentRow()
        if row < 0:
            row = self.guys_table.rowCount() - 1
        if row >= 0:
            self.guys_table.removeRow(row)
            self._refresh_guys()

    def _refresh_guys(self, *_args: object) -> None:
        try:
            levels = self.guys()
        except ValueError as exc:
            self._guy_error = str(exc)
        else:
            self._guy_error = "" if levels else tr("Add at least one level of guys.")
        self._guy_note.setText(check_text(self._guy_error) if self._guy_error else "")
        self._page_guys.completeChanged.emit()
        self._refresh_plan()

    def _extra_ready(self) -> bool:
        return not self._guy_error

    def guys(self) -> tuple[GuyLevel, ...]:
        """The guy levels of the table.

        Raises:
            ValueError: when a cell is not a number.
        """
        table = self.guys_table
        levels: list[GuyLevel] = []
        for row in range(table.rowCount()):
            values = []
            for col in (0, 1, 2, 4):
                item = table.item(row, col)
                try:
                    values.append(float(item.text()) if item is not None else 0.0)
                except ValueError:
                    raise ValueError(
                        tr("Row {row}: {column} is not a number.").format(
                            row=row + 1, column=tr(_HEADERS[col])
                        )
                    ) from None
            combo = table.cellWidget(row, 3)
            strand = combo.currentData() if isinstance(combo, QComboBox) else "EHS 1/2"
            elevation, radius, anchor, tension = values
            levels.append(GuyLevel(elevation, radius, strand, tension, anchor))
        return tuple(levels)


__all__ = ["GuyedWizard"]
