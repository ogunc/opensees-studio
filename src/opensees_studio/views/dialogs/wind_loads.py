"""Define → Wind Loads: wind on any model as storey forces (RNC-07, ASCE 7-16).

The dialog takes the code's wind inputs, previews the net pressure and the
force of every level in each direction asked for (see
:mod:`opensees_studio.core.storey_wind`), and on OK writes one Plain load
pattern with a linear static case per direction — ``WIND X``, ``WIND Y`` and,
with torsion, ``WIND X +e`` / ``WIND X -e`` … — as one undo step. A pattern of
that name already in the model gets its nodal loads replaced.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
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
    WIND_LOAD_CODES,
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
from opensees_studio.views.dialogs.warehouse_wizard import WIND_EXPOSURES, WIND_TOPOGRAPHIES
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea
from opensees_studio.views.table_copy import enable_full_copy, rounded, table_item


def _field(value: float, lo: float = 0.0, hi: float = 1e6) -> FloatField:
    field = FloatField()
    field.setRange(lo, hi)
    field.setValue(value)
    return field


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
        self.code = QComboBox()
        for key, label in WIND_LOAD_CODES.items():
            self.code.addItem(tr(label), key)
        form.addRow("Code:", self.code)

        # RNC-07
        self.zone = QComboBox()
        for zone in (1, 2, 3):
            self.zone.addItem(tr("Zone {n}").format(n=zone), zone)
        self.group = QComboBox()
        self.group.addItem(tr("Group B (50 years)"), "B")
        self.group.addItem(tr("Group A (200 years)"), "A")
        self.roughness = QComboBox()
        for key, label in WIND_EXPOSURES["rnc07"]:
            self.roughness.addItem(tr(label), key)
        self.roughness.setCurrentIndex(1)
        self.topography = QComboBox()
        for key, label in WIND_TOPOGRAPHIES:
            self.topography.addItem(tr(label), key)
        self.topography.setCurrentIndex(2)
        self._rnc_rows: list[QWidget] = []
        rnc: tuple[tuple[str, QWidget], ...] = (
            ("Wind zone:", self.zone),
            ("Group:", self.group),
            ("Terrain roughness:", self.roughness),
            ("Topography:", self.topography),
        )
        for label, widget in rnc:
            caption = QLabel(label)
            form.addRow(caption, widget)
            self._rnc_rows += [caption, widget]

        # ASCE 7-16
        self.speed = _field(50.0, 0.0, 200.0)
        self.exposure = QComboBox()
        for key, label in WIND_EXPOSURES["asce7"]:
            self.exposure.addItem(tr(label), key)
        self.exposure.setCurrentIndex(1)
        self.kzt = _field(1.0, 0.01, 10.0)
        self.kd = _field(0.85, 0.01, 10.0)
        self.ke = _field(1.0, 0.01, 10.0)
        self.gust = _field(0.85, 0.01, 10.0)
        self._asce_rows: list[QWidget] = []
        asce: tuple[tuple[str, QWidget], ...] = (
            ("Basic wind speed V [m/s]:", self.speed),
            ("Exposure:", self.exposure),
            ("Kzt:", self.kzt),
            ("Kd:", self.kd),
            ("Ke:", self.ke),
            ("Gust factor G:", self.gust),
        )
        for label, widget in asce:
            caption = QLabel(label)
            form.addRow(caption, widget)
            self._asce_rows += [caption, widget]

        self.tributary = _field(0.0, 0.0, 1e6)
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
        self.torsion_factor = _field(ASCE7_TORSION_FACTOR, 0.0, 1.0)
        self.torsion_ratio = _field(ASCE7_TORSION_RATIO, 0.0, 0.5)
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
        for combo in (self.zone, self.group, self.roughness, self.topography, self.exposure):
            combo.currentIndexChanged.connect(self.refresh)
        for number in (
            self.speed, self.kzt, self.kd, self.ke, self.gust, self.tributary,
            self.torsion_factor, self.torsion_ratio,
        ):  # fmt: skip
            number.valueChanged.connect(self.refresh)
        for box in (*self.directions.values(), self.torsion):
            box.toggled.connect(self.refresh)
        self._on_code_changed()

    # ── inputs ───────────────────────────────────────────────────────
    def code_key(self) -> str:
        return str(self.code.currentData())

    def _on_code_changed(self) -> None:
        asce = self.code_key() == "asce7_16"
        for widget in self._rnc_rows:
            widget.setEnabled(not asce)
        for widget in self._asce_rows:
            widget.setEnabled(asce)
        if self._ndm == 3:
            self.torsion.setChecked(asce)
        self.refresh()

    def parameters(self) -> WindLoadParameters:
        return WindLoadParameters(
            code=self.code_key(),
            zone=int(self.zone.currentData()),
            group=str(self.group.currentData()),
            roughness=str(self.roughness.currentData()),
            topography=str(self.topography.currentData()),
            speed=self.speed.value(),
            exposure=str(self.exposure.currentData()),
            kzt=self.kzt.value(),
            kd=self.kd.value(),
            ke=self.ke.value(),
            gust=self.gust.value(),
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
