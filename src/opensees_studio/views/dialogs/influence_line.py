"""Display → Influence Line: one response of an influence-line case, and a vehicle on it.

The case walked a load along a path; this dialog plots any joint displacement,
reaction or member end force against the distance along that path (for a unit
load in the sense of the case's load) and moves a vehicle — axle loads and
their distances behind the front axle — across it in both directions, reporting
the largest and smallest effect and where the front axle stood. **HL-93**
puts the AASHTO LRFD design truck or tandem and the lane load on it instead,
and **Maintenance vehicle** the H5 or H10 truck of the AASHTO pedestrian bridge
Guide (Art. 3.2).
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.analysis import Axle, InfluenceLineCase
from opensees_studio.core.bridges.pedestrian import MAINTENANCE_VEHICLES
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import labels_for
from opensees_studio.services.influence import (
    FORCE_COMPONENTS,
    dof_labels,
    hl93_envelope,
    influence_line,
    maintenance_vehicle_envelope,
    vehicle_envelope,
)
from opensees_studio.services.results import InfluenceLineResults
from opensees_studio.views.float_field import format_float
from opensees_studio.views.i18n import tr
from opensees_studio.views.plot_style import axis_label, readable_plot
from opensees_studio.views.screen_fit import FittedDialog, MessageArea

_QUANTITIES = [
    ("Joint displacement", "displacement"),
    ("Reaction", "reaction"),
    ("Member end force", "force"),
]


class InfluenceLineDialog(FittedDialog):
    """Plot an influence line and envelope a vehicle on it."""

    def __init__(
        self, project: Any, results: InfluenceLineResults, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._results = results
        self._line: Any = None
        self.setWindowTitle(f"Influence Line — {results.case_name}")
        self.setProperty(TOPIC_PROPERTY, "display.influence_line")
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                f"A unit load along {results.direction} walked over {results.n_steps} stops. "
                "Pick a response; the curve is its value with the load at each distance "
                "along the path."
            )
        )
        form = QFormLayout()
        self._quantity = QComboBox()
        for label, key in _QUANTITIES:
            self._quantity.addItem(tr(label), key)
        self._quantity.currentIndexChanged.connect(self._on_quantity)
        form.addRow("Response:", self._quantity)
        row = QHBoxLayout()
        self._target = QSpinBox()
        self._target.setRange(1, 10**9)
        self._component = QComboBox()
        self._end = QComboBox()
        self._end.addItems(["i", "j"])
        row.addWidget(QLabel("Joint / member:"))
        row.addWidget(self._target)
        row.addWidget(QLabel("Component:"))
        row.addWidget(self._component)
        row.addWidget(QLabel("End:"))
        row.addWidget(self._end)
        form.addRow(row)
        layout.addLayout(form)
        for widget in (self._target, self._component, self._end):
            signal = (
                widget.valueChanged if isinstance(widget, QSpinBox) else widget.currentIndexChanged
            )
            signal.connect(self.refresh)

        self._plot = readable_plot()
        length = labels_for(project.meta.units).length
        self._plot.setLabel("bottom", axis_label("Distance along the path", length))
        self._plot.setMinimumHeight(240)
        layout.addWidget(self._plot, 1)

        layout.addWidget(
            QLabel(
                "<b>Vehicle</b> (axle load in the sense of the case's load; "
                "offset behind the front axle)"
            )
        )
        self._axles = QTableWidget(0, 2)
        self._axles.setHorizontalHeaderLabels(["Axle load", f"Offset [{length}]"])
        self._axles.setMaximumHeight(140)
        layout.addWidget(self._axles)
        buttons_row = QHBoxLayout()
        add = QPushButton("Add axle")
        add.clicked.connect(lambda: self._add_axle(1.0, 0.0))
        remove = QPushButton("Remove axle")
        remove.clicked.connect(self._remove_axle)
        run = QPushButton("Envelope")
        run.clicked.connect(self.envelope)
        for button in (add, remove, run):
            buttons_row.addWidget(button)
        buttons_row.addStretch(1)
        layout.addLayout(buttons_row)
        hl93_row = QHBoxLayout()
        self._lanes = QSpinBox()
        self._lanes.setRange(1, 12)
        self._lanes.setToolTip(
            "Loaded lanes, each taken to load this line alike: the one-lane effect "
            "times the lanes and the multiple presence factor m (Table 3.6.1.1.2-1)."
        )
        self._im = QComboBox()
        self._im.addItem(tr("IM 33 %"), 0.33)
        self._im.addItem(tr("IM 75 % (deck joints)"), 0.75)
        self._im.setToolTip(
            "Dynamic load allowance of Table 3.6.2.1-1, on the truck and tandem only."
        )
        self._negative = QCheckBox("Two trucks (negative moment, pier reaction)")
        self._negative.setToolTip(
            "Art. 3.6.1.3.1: also 90 % of two trucks 50 ft or more apart with 90 % of "
            "the lane load, for negative moment between points of contraflexure and "
            "reactions at interior piers."
        )
        hl93 = QPushButton("HL-93 (AASHTO LRFD)")
        hl93.setToolTip(
            "Design truck (rear spacing 14 to 30 ft) or tandem times 1 + IM, plus the "
            "lane load where the line has the same sign (AASHTO LRFD 9th ed. 3.6.1.3.1)."
        )
        hl93.clicked.connect(self.hl93)
        hl93_row.addWidget(QLabel("Lanes:"))
        hl93_row.addWidget(self._lanes)
        hl93_row.addWidget(self._im)
        hl93_row.addWidget(self._negative)
        hl93_row.addWidget(hl93)
        hl93_row.addStretch(1)
        layout.addLayout(hl93_row)
        vehicle_row = QHBoxLayout()
        self._vehicle = QComboBox()
        for name in MAINTENANCE_VEHICLES:
            self._vehicle.addItem(name, name)
        self._vehicle.setToolTip("Table 3.2-1: H5 for a clear deck of 7 to 10 ft, H10 over 10 ft.")
        maintenance = QPushButton("Maintenance vehicle (pedestrian Guide)")
        maintenance.setToolTip(
            "AASHTO Guide Specifications for Pedestrian Bridges Art. 3.2: one H5 or H10 "
            "truck (0.2 W and 0.8 W, 14 ft apart), no IM, Strength I only and never with "
            "the pedestrian load."
        )
        maintenance.clicked.connect(self.maintenance)
        vehicle_row.addWidget(self._vehicle)
        vehicle_row.addWidget(maintenance)
        vehicle_row.addStretch(1)
        layout.addLayout(vehicle_row)
        self._summary = MessageArea()
        layout.addWidget(self._summary)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        layout.addWidget(close)

        case = next((c for c in project.analyses if c.id == results.case_id), None)
        axles = (
            case.axles if isinstance(case, InfluenceLineCase) and case.axles else [Axle(load=1.0)]
        )
        for axle in axles:
            self._add_axle(axle.load, axle.offset)
        if isinstance(case, InfluenceLineCase):
            self._target.setValue(case.path[0])
        self._quantity.setCurrentIndex(2)
        self._on_quantity()

    # ── controls ────────────────────────────────────────────────────
    def _on_quantity(self) -> None:
        key = self._quantity.currentData()
        self._component.blockSignals(True)
        self._component.clear()
        if key == "force":
            three_d = self._project.ndm == 3
            names = [
                k for k, (i3, i2) in FORCE_COMPONENTS.items() if (i3 if three_d else i2) is not None
            ]
            self._component.addItems(names)
            self._component.setCurrentText("M2" if three_d else "M3")
        else:
            self._component.addItems(dof_labels(self._project))
        self._component.blockSignals(False)
        self._end.setEnabled(key == "force")
        self.refresh()

    def _add_axle(self, load: float, offset: float) -> None:
        row = self._axles.rowCount()
        self._axles.insertRow(row)
        self._axles.setItem(row, 0, QTableWidgetItem(format_float(load)))
        self._axles.setItem(row, 1, QTableWidgetItem(format_float(offset)))

    def _remove_axle(self) -> None:
        if self._axles.rowCount() > 1:
            self._axles.removeRow(self._axles.rowCount() - 1)

    def axles(self) -> list[Axle]:
        out = []
        for row in range(self._axles.rowCount()):
            load_item, offset_item = self._axles.item(row, 0), self._axles.item(row, 1)
            try:
                load = float(load_item.text()) if load_item else 0.0
                offset = float(offset_item.text()) if offset_item else 0.0
            except ValueError:
                continue
            out.append(Axle(load=load, offset=max(offset, 0.0)))
        return out

    # ── computing ───────────────────────────────────────────────────
    def line(self) -> Any:
        return self._line

    def refresh(self) -> None:
        self._plot.clear()
        try:
            self._line = influence_line(
                self._project,
                self._results,
                self._quantity.currentData(),
                self._target.value(),
                self._component.currentText(),
                end=self._end.currentText(),  # type: ignore[arg-type]
            )
        except KeyError as exc:
            self._line = None
            self._summary.show_message(str(exc.args[0] if exc.args else exc), level="warning")
            return
        self._plot.plot(self._results.distances, self._line, symbol="o", symbolSize=4)
        self._plot.setLabel("left", f"{self._component.currentText()} per unit load")
        self._summary.show_message(
            f"Largest {format_number(self._line.max())} at {format_number(self._results.distances[self._line.argmax()])}, "
            f"smallest {format_number(self._line.min())} at {format_number(self._results.distances[self._line.argmin()])}."
        )

    def envelope(self) -> Any:
        if self._line is None:
            return None
        axles = self.axles()
        if not axles:
            self._summary.show_message("The vehicle has no axles.", level="warning")
            return None
        found = vehicle_envelope(self._results, self._line, axles)
        way = {False: "forward", True: "backward"}
        self._summary.show_message(
            f"Vehicle of {len(axles)} axle(s): maximum {format_number(found.maximum)} with the front axle "
            f"at {format_number(found.front_at_maximum)} ({way[found.reversed_at_maximum]}), minimum "
            f"{format_number(found.minimum)} at {format_number(found.front_at_minimum)} "
            f"({way[found.reversed_at_minimum]})."
        )
        return found

    def hl93(self) -> Any:
        """The HL-93 extremes of the line on screen (AASHTO LRFD 9th ed. 3.6.1.3.1)."""
        if self._line is None:
            return None
        lanes = self._lanes.value()
        try:
            one, factor = hl93_envelope(
                self._project,
                self._results,
                self._line,
                lanes=lanes,
                im=self._im.currentData(),
                negative_moment=self._negative.isChecked(),
            )
        except ValueError as exc:
            self._summary.show_message(tr(str(exc)), level="warning")
            return None
        vehicles = {"truck": tr("truck"), "tandem": tr("tandem"), "dual trucks": tr("two trucks")}
        self._summary.show_message(
            tr(
                "HL-93, one lane: maximum {high} ({vehicle_high}), minimum {low} ({vehicle_low}). "
                "With {lanes} lane(s) and m: maximum {high_m}, minimum {low_m} (factor {factor})."
            ).format(
                high=format_number(one.maximum),
                vehicle_high=vehicles[one.governs_maximum],
                low=format_number(one.minimum),
                vehicle_low=vehicles[one.governs_minimum],
                lanes=lanes,
                high_m=format_number(one.maximum * factor),
                low_m=format_number(one.minimum * factor),
                factor=format_number(factor),
            )
        )
        return one, factor

    def maintenance(self) -> Any:
        """The H5 / H10 extremes of the line on screen (pedestrian Guide Art. 3.2)."""
        if self._line is None:
            return None
        name = self._vehicle.currentData()
        try:
            found = maintenance_vehicle_envelope(self._project, self._results, self._line, name)
        except ValueError as exc:
            self._summary.show_message(tr(str(exc)), level="warning")
            return None
        self._summary.show_message(
            tr(
                "{vehicle} maintenance vehicle, no IM: maximum {high} with the front axle at "
                "{at_high}, minimum {low} at {at_low}. Strength I only (1.75), never with the "
                "pedestrian load."
            ).format(
                vehicle=name,
                high=format_number(found.maximum),
                at_high=format_number(found.front_at_maximum),
                low=format_number(found.minimum),
                at_low=format_number(found.front_at_minimum),
            )
        )
        return found
