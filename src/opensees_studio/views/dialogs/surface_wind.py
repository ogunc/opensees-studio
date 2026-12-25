"""Define → Wind on Roof and Cladding: wind on the members and shells of any model.

The dialog takes which elements carry the roof and the cladding, the code's wind
inputs and one of two winds (the main system with the uplift of the roof, or
components and cladding), previews every case with its pressures and its
resultant (see :mod:`opensees_studio.core.surface_wind`), and on OK writes one
Plain load pattern with a linear static case each, as one undo step. A pattern
of that name already in the model gets its loads replaced.
"""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.area_loads import AreaLoadError
from opensees_studio.core.number_format import format_number
from opensees_studio.core.surface_wind import (
    CLADDING,
    MAIN,
    ROOF,
    WALLS_AS_STOREYS,
    WALLS_NONE,
    WALLS_ON_MEMBERS,
    SurfaceWindParameters,
    SurfaceWindResult,
    surface_wind,
)
from opensees_studio.core.units import labels_for
from opensees_studio.core.wind import DIRECTIONS, OPENINGS, WindError
from opensees_studio.viewmodels import ProjectViewModel
from opensees_studio.views.dialogs.lateral_patterns import write_patterns
from opensees_studio.views.dialogs.warehouse_wizard import WIND_OPENINGS
from opensees_studio.views.dialogs.wind_code_fields import WindCodeFields, wind_field
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea

_SELECTED, _ALL = "selected", "all"


class SurfaceWindDialog(FittedDialog):
    """Roof uplift and wind on the cladding, RNC-07 or ASCE 7-16, on any 3D model."""

    def __init__(
        self,
        vm: ProjectViewModel,
        selected: Iterable[int] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Wind on Roof and Cladding")
        self._vm = vm
        self.written: list[str] = []
        project = vm.project
        assert project is not None
        self._selected = sorted(selected)
        self._labels = labels_for(project.meta.units)
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Wind pressures on the members the roof and the cladding rest on (purlins, girts, "
            "rafters, columns), each by the strip it carries, or on the shells that are the "
            "envelope. One load pattern and static case per line of the table; a pattern of the "
            "same name is refilled."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        self.elements = QComboBox()
        if self._selected:
            self.elements.addItem(
                tr("Selected elements ({n})").format(n=len(self._selected)), (_SELECTED, 0)
            )
        self.elements.addItem(tr("All elements"), (_ALL, 0))
        for group in project.groups:
            if group.element_ids:
                self.elements.addItem(
                    tr("Group {name}").format(name=group.name or group.id), ("group", group.id)
                )
        self.elements.setToolTip(
            "Of the elements chosen, only the ones on the roof or on a wall are loaded; where "
            "purlins and rafters are both chosen, the purlins carry the roof."
        )
        form.addRow("Elements:", self.elements)

        self.action = QComboBox()
        self.action.addItem(tr("Main system, with the uplift of the roof"), MAIN)
        self.action.addItem(tr("Components and cladding (purlins, girts, sheets)"), CLADDING)
        form.addRow("Wind for:", self.action)
        self.roof = QCheckBox("Load the roof")
        self.roof.setChecked(True)
        form.addRow(self.roof)
        self.walls = QComboBox()
        self.walls.addItem(tr("On the members or shells of the walls"), WALLS_ON_MEMBERS)
        self.walls.addItem(tr("As storey forces, in the same case"), WALLS_AS_STOREYS)
        self.walls.addItem(tr("Not loaded"), WALLS_NONE)
        form.addRow("Walls:", self.walls)

        self.fields = WindCodeFields(form)
        self.openings = QComboBox()
        for key, label in zip(OPENINGS, WIND_OPENINGS, strict=True):
            self.openings.addItem(tr(label), key)
        form.addRow("Openings:", self.openings)
        self.directions = {d: QCheckBox(d) for d in DIRECTIONS}
        row = QHBoxLayout()
        for box in self.directions.values():
            box.setChecked(True)
            row.addWidget(box)
        self._directions_label = QLabel("Wind towards:")
        form.addRow(self._directions_label, row)
        self.area = wind_field(0.0, 0.0, 1e9)
        self.area.setToolTip(
            "Area the coefficients of components and cladding are read for. 0 takes each "
            "element's own: its length times the strip it carries. Type the area of the whole "
            "member when it is modelled in several pieces."
        )
        self._area_label = QLabel(f"{tr('Effective area')} [{self._labels.length}²]:")
        form.addRow(self._area_label, self.area)
        layout.addLayout(form)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Case", "Roof pressure", "Wall pressure", "Fx", "Fy", "Fz"]
        )
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self.table.setMinimumSize(680, 160)
        layout.addWidget(self.table)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.message = MessageArea(self)
        layout.addWidget(self.message)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self._on_ok)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)

        self.fields.connect_changes(self.refresh)
        for combo in (self.elements, self.walls, self.openings, self.fields.code):
            combo.currentIndexChanged.connect(self.refresh)
        self.action.currentIndexChanged.connect(self._on_action_changed)
        self.area.valueChanged.connect(self.refresh)
        for box in (self.roof, *self.directions.values()):
            box.toggled.connect(self.refresh)
        self._on_action_changed()

    # ── inputs ───────────────────────────────────────────────────────
    def _on_action_changed(self) -> None:
        cladding = self.action.currentData() == CLADDING
        for widget in (*self.directions.values(), self._directions_label):
            widget.setEnabled(not cladding)
        self.area.setEnabled(cladding)
        self._area_label.setEnabled(cladding)
        self.refresh()

    def element_ids(self) -> list[int]:
        project = self._vm.project
        assert project is not None
        kind, group_id = self.elements.currentData()
        if kind == _SELECTED:
            return self._selected
        if kind == _ALL:
            return [e.id for e in project.elements]
        return next((list(g.element_ids) for g in project.groups if g.id == group_id), [])

    def parameters(self) -> SurfaceWindParameters:
        return SurfaceWindParameters(
            wind=self.fields.parameters(),
            action=str(self.action.currentData()),
            roof=self.roof.isChecked(),
            walls=str(self.walls.currentData()),
            openings=str(self.openings.currentData()),
            directions=tuple(d for d, box in self.directions.items() if box.isChecked()),
            area=self.area.value(),
        )

    # ── preview ──────────────────────────────────────────────────────
    def results(self) -> SurfaceWindResult:
        """The cases of the inputs; raises :class:`WindError` on bad input."""
        project = self._vm.project
        assert project is not None
        return surface_wind(project, self.element_ids(), self.parameters())

    def refresh(self) -> None:
        self.table.setRowCount(0)
        try:
            found = self.results()
        except (WindError, AreaLoadError, ValueError) as exc:
            self.summary.setText("")
            self.message.show_message(str(exc), "error")
            self._ok.setEnabled(False)
            return
        self.message.show_message("")
        self._ok.setEnabled(True)
        for case in found.cases:
            row = self.table.rowCount()
            self.table.insertRow(row)
            cells = [case.name]
            for key in (ROOF, "walls"):
                low, high = case.pressures.get(key, (None, None))
                if low is None or high is None:
                    cells.append("—")
                elif format_number(low) == format_number(high):
                    cells.append(format_number(low))
                else:
                    cells.append(
                        tr("{a} to {b}").format(a=format_number(low), b=format_number(high))
                    )
            cells += [format_number(f) for f in case.resultant]
            for col, text in enumerate(cells):
                self.table.setItem(row, col, QTableWidgetItem(text))
        lines = [tr(text).format(**values) for text, values in found.notes]
        lines.append(
            tr(
                "Pressures in {force}/{length}², positive pushing on the surface; forces in {force}."
            ).format(force=self._labels.force, length=self._labels.length)
        )
        self.summary.setText("\n".join(lines))

    # ── write ────────────────────────────────────────────────────────
    def _on_ok(self) -> None:
        try:
            self.written = self.apply()
        except (WindError, AreaLoadError, ValueError) as exc:
            self.message.show_message(str(exc), "error")
            return
        self.accept()

    def apply(self) -> list[str]:
        """Write the patterns (one undo step); returns their names."""
        planned = [(case.name, case.lists()) for case in self.results().cases]
        return write_patterns(self._vm, planned, "Wind on roof and cladding")
