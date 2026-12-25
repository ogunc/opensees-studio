"""Define → Wind Loads: wind on any model as storey forces (RNC-07, ASCE 7-16).

The dialog takes the code's wind inputs, previews the net pressure and the
force of every level in each direction asked for (see
:mod:`opensees_studio.core.storey_wind`), and on OK writes one Plain load
pattern with a linear static case per direction — ``WIND X``, ``WIND Y`` and,
with torsion, ``WIND X +e`` / ``WIND X -e`` … — as one undo step. A pattern of
that name already in the model gets its nodal loads replaced.
"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtWidgets import (
    QCheckBox,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import NodalLoad
from opensees_studio.core.mass_source import effective_nodal_masses
from opensees_studio.core.number_format import format_number
from opensees_studio.core.storey_wind import (
    ASCE7_TORSION_FACTOR,
    ASCE7_TORSION_RATIO,
    AXES,
    WindError,
    WindLoadParameters,
    WindResult,
    storey_wind_forces,
    wind_nodal_forces,
    wind_pattern_names,
)
from opensees_studio.core.units import labels_for
from opensees_studio.viewmodels import ProjectViewModel
from opensees_studio.views.dialogs.lateral_patterns import write_nodal_patterns
from opensees_studio.views.dialogs.wind_code_fields import WindCodeFields, wind_field
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea
from opensees_studio.views.table_copy import enable_full_copy, rounded, table_item


class WindLoadsDialog(FittedDialog):
    """Storey wind forces of RNC-07 Título IV or ASCE 7-16 chapter 27 on any model."""

    def __init__(self, vm: ProjectViewModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Wind Loads (Storey Forces)")
        self._vm = vm
        self.written: list[str] = []
        project = vm.project
        assert project is not None
        self._ndm = project.ndm
        self._labels = labels_for(project.meta.units)
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Wind on the walls of the box around the model (windward plus leeward), "
            "gathered at each storey and applied to its diaphragm or its joints. One load "
            "pattern and static case per direction; a pattern of the same name is refilled."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        self.fields = WindCodeFields(form)
        # The names the dialog's own code and its tests use.
        self.code, self.zone, self.group = self.fields.code, self.fields.zone, self.fields.group
        self.roughness, self.topography = self.fields.roughness, self.fields.topography
        self.speed, self.exposure, self.kzt = (
            self.fields.speed, self.fields.exposure, self.fields.kzt
        )  # fmt: skip
        self.kd, self.ke, self.gust = self.fields.kd, self.fields.ke, self.fields.gust

        self.tributary = wind_field(0.0, 0.0, 1e6)
        self.tributary.setToolTip("Width of building this 2D frame takes the wind of.")
        self._tributary_label = QLabel(f"Tributary width [{self._labels.length}]:")
        form.addRow(self._tributary_label, self.tributary)
        if self._ndm == 3:
            self.tributary.setEnabled(False)
            self._tributary_label.setEnabled(False)

        self.directions = {axis: QCheckBox(axis) for axis in AXES}
        direction_row = QHBoxLayout()
        for axis, box in self.directions.items():
            box.setChecked(axis == "X" or self._ndm == 3)
            direction_row.addWidget(box)
        if self._ndm == 2:
            self.directions["Y"].setEnabled(False)
            self.directions["Y"].setToolTip("A 2D model lives in the X-Z plane: X only.")
        form.addRow("Directions:", direction_row)
        self.torsion = QCheckBox("Torsion cases ±e")
        self.torsion.setToolTip(
            "ASCE 7-16 Figure 27.3-8, Case 2: 75 % of the wind acting 0.15 B off the centre."
        )
        self.torsion_factor = wind_field(ASCE7_TORSION_FACTOR, 0.0, 1.0)
        self.torsion_ratio = wind_field(ASCE7_TORSION_RATIO, 0.0, 0.5)
        torsion_row = QHBoxLayout()
        torsion_row.addWidget(self.torsion)
        torsion_row.addWidget(self.torsion_factor)
        torsion_row.addWidget(QLabel("× wind, e ="))
        torsion_row.addWidget(self.torsion_ratio)
        torsion_row.addWidget(QLabel("× B"))
        if self._ndm == 2:
            for item in (self.torsion, self.torsion_factor, self.torsion_ratio):
                item.setEnabled(False)
        form.addRow(torsion_row)
        layout.addLayout(form)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Storey", "Height", "Net pressure", "Force"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        enable_full_copy(self.table)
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

        self.code.currentIndexChanged.connect(self._on_code_changed)
        self.fields.connect_changes(self.refresh)
        for number in (self.tributary, self.torsion_factor, self.torsion_ratio):
            number.valueChanged.connect(self.refresh)
        for box in (*self.directions.values(), self.torsion):
            box.toggled.connect(self.refresh)
        self._on_code_changed()

    # ── inputs ───────────────────────────────────────────────────────
    def code_key(self) -> str:
        return self.fields.code_key()

    def _on_code_changed(self) -> None:
        asce = self.code_key() == "asce7_16"
        if self._ndm == 3:
            self.torsion.setChecked(asce)
        self.refresh()

    def parameters(self) -> WindLoadParameters:
        return replace(
            self.fields.parameters(),
            tributary_width=self.tributary.value(),
            torsion_factor=self.torsion_factor.value(),
            torsion_ratio=self.torsion_ratio.value(),
        )

    def chosen_axes(self) -> list[str]:
        return [a for a, box in self.directions.items() if box.isChecked() and box.isEnabled()]

    # ── preview ──────────────────────────────────────────────────────
    def results(self) -> dict[str, WindResult]:
        """One result per chosen direction; raises :class:`WindError` on bad input."""
        project = self._vm.project
        assert project is not None
        params = self.parameters()
        return {
            axis: storey_wind_forces(project, AXES.index(axis), params)
            for axis in self.chosen_axes()
        }

    def refresh(self) -> None:
        self.table.setRowCount(0)
        try:
            results = self.results()
        except (WindError, ValueError) as exc:
            self.summary.setText("")
            self.message.show_message(str(exc), "error")
            self._ok.setEnabled(False)
            return
        if not results:
            self.message.show_message("Choose at least one direction.", "error")
            self._ok.setEnabled(False)
            return
        self.message.show_message("")
        self._ok.setEnabled(True)
        lines: list[str] = []
        for axis, result in results.items():
            for name, height, pressure, force in result.table():
                row = self.table.rowCount()
                self.table.insertRow(row)
                cells = (
                    f"{name} ({axis})",
                    *(rounded("{}", value) for value in (height, pressure, force)),
                )
                for col, text in enumerate(cells):
                    self.table.setItem(row, col, table_item(text))
            lines.append(
                tr("{axis}: base shear {v} {force}, B = {b}, L = {d} {length}.").format(
                    axis=axis,
                    v=format_number(result.base_shear),
                    force=self._labels.force,
                    b=format_number(result.width),
                    d=format_number(result.depth),
                    length=self._labels.length,
                )
            )
        first = next(iter(results.values()))
        lines += first.notes
        for result in list(results.values())[1:]:
            lines += [n for n in result.notes[1:] if n not in lines]
        self.summary.setText("\n".join(lines))

    # ── write ────────────────────────────────────────────────────────
    def _on_ok(self) -> None:
        try:
            names = self.apply()
        except (WindError, ValueError) as exc:
            self.message.show_message(str(exc), "error")
            return
        self.written = names
        self.accept()

    def apply(self) -> list[str]:
        """Write the patterns (one undo step); returns their names."""
        project = self._vm.project
        assert project is not None
        results = self.results()
        params = self.parameters()
        torsion = self.torsion.isChecked() and self.torsion.isEnabled()
        masses = effective_nodal_masses(project)
        planned: list[tuple[str, list[NodalLoad]]] = []
        for axis, result in results.items():
            for name, sign in wind_pattern_names(axis, torsion):
                forces = wind_nodal_forces(project, result, sign, params, masses=masses)
                loads = [NodalLoad(node_id=n, forces=f) for n, f in sorted(forces.items())]
                planned.append((name, loads))
        return write_nodal_patterns(self._vm, planned, "Wind loads")
