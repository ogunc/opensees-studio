"""Wire loads from the conductors (ASCE MOP 74): fills one load tree of the transmission wizard.

The weather (speed, exposure, Kzt, ice), the spans and the line angle are
fields; one row per attachment takes the wire's diameter, weight, horizontal
tension in that weather and the weight of its insulator or hardware. The
loads come from :func:`opensees_studio.core.towers.mop74.attachment_loads_kn`
at the average height of the attachments that have a wire; the dialog only
collects the numbers. SI, whatever the project's units: the load tree is in kN.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.number_format import format_number
from opensees_studio.core.towers import mop74
from opensees_studio.views.dialogs.parametric_wizard import check_text, number_field
from opensees_studio.views.float_field import format_float
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog

WIRE_COLUMNS = ("Attachment", "Diameter [mm]", "Weight [N/m]", "Tension H [kN]", "Hardware [kN]")
AZIMUTHS = ("0", "45", "90")


class ConductorLoadsDialog(FittedDialog):
    """One hypothesis of factored (1.0) wire loads from conductor data, MOP 74."""

    TITLE = "Wire Loads From Conductors (MOP 74)"

    def __init__(self, heights: Mapping[str, float], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.TITLE)
        self._heights = dict(heights)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self._name = QLineEdit("MOP 74 wind")
        self._azimuth = QComboBox()
        self._azimuth.addItems(AZIMUTHS)
        self._azimuth.setToolTip(
            tr(
                "0 blows across the line (+Y), 90 along it (+X); the wires take cos² of it "
                "and the steel the same direction."
            )
        )
        self._speed = number_field(36.0, minimum=0.0, maximum=150.0, step=1.0, suffix="m/s")
        self._speed.setToolTip(
            tr("3-second gust at 10 m, Exposure C, of the chosen return period (100 years).")
        )
        self._exposure = QComboBox()
        self._exposure.addItems(list(mop74.EXPOSURES))
        self._exposure.setCurrentText("C")
        self._kzt = number_field(1.0, minimum=0.5, maximum=5.0, step=0.05)
        self._wind_span = number_field(350.0, minimum=1.0, maximum=5000.0, step=10.0, suffix="m")
        self._weight_span = number_field(400.0, minimum=0.0, maximum=5000.0, step=10.0, suffix="m")
        self._angle = number_field(0.0, minimum=0.0, maximum=90.0, step=1.0, suffix="°")
        self._ice = number_field(0.0, minimum=0.0, maximum=100.0, step=1.0, suffix="mm")
        self._ice.setToolTip(
            tr("Radial glaze ice at 10 m (Eq. 2-17); the speed is then the concurrent one.")
        )
        form.addRow(tr("Hypothesis:"), self._name)
        form.addRow(tr("Wind azimuth [°]:"), self._azimuth)
        form.addRow(tr("Wind speed:"), self._speed)
        form.addRow(tr("Exposure:"), self._exposure)
        form.addRow(tr("Kzt:"), self._kzt)
        form.addRow(tr("Wind span:"), self._wind_span)
        form.addRow(tr("Weight span:"), self._weight_span)
        form.addRow(tr("Line angle:"), self._angle)
        form.addRow(tr("Ice thickness:"), self._ice)
        layout.addLayout(form)
        self.table = QTableWidget(len(self._heights), len(WIRE_COLUMNS))
        self.table.setHorizontalHeaderLabels([tr(c) for c in WIRE_COLUMNS])
        self.table.setToolTip(
            tr(
                "One row per attachment; a row without a diameter has no wire. Tension H: the "
                "horizontal tension of the wire in this weather, from your sag-tension run."
            )
        )
        for row, name in enumerate(self._heights):
            item = QTableWidgetItem(name)
            self.table.setItem(row, 0, item)
        layout.addWidget(self.table, 1)
        self.sag_tension = QPushButton(tr("Tension From Sag-Tension…"))
        self.sag_tension.setToolTip(
            tr(
                "The selected row's tension H in this weather, from a known state of the wire "
                "(ruling span, EA, α; MOP 74 Sec. 4.4)."
            )
        )
        self.sag_tension.clicked.connect(lambda: self.tension_from_sag_tension())
        layout.addWidget(self.sag_tension)
        self._summary = QLabel()
        self._summary.setWordWrap(True)
        layout.addWidget(self._summary)
        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        layout.addWidget(self._buttons)
        for field in (
            self._speed,
            self._kzt,
            self._wind_span,
            self._weight_span,
            self._angle,
            self._ice,
        ):
            field.valueChanged.connect(self._refresh)
        for combo in (self._exposure, self._azimuth):
            combo.currentIndexChanged.connect(self._refresh)
        self._name.textChanged.connect(self._refresh)
        self.table.itemChanged.connect(lambda *_a: self._refresh())
        self._loads: dict[str, tuple[float, float, float]] = {}
        self._refresh()
        self.resize(620, 560)

    def set_row(self, row: int, diameter: float, weight: float, tension: float, hw: float) -> None:
        for column, value in enumerate((diameter, weight, tension, hw), start=1):
            self.table.setItem(row, column, QTableWidgetItem(format_float(value)))

    def weather(self) -> mop74.LineWeather:
        return mop74.LineWeather(
            speed=self._speed.value(),
            wind_span=self._wind_span.value(),
            weight_span=self._weight_span.value(),
            line_angle=self._angle.value(),
            yaw=float(self._azimuth.currentText()),
            exposure=self._exposure.currentText(),
            kzt=self._kzt.value(),
            ice=self._ice.value() / 1000.0,
        )

    def wires(self) -> list[mop74.Wire]:
        """The rows that have a diameter.

        Raises:
            ValueError: when a cell is not a number.
        """
        out: list[mop74.Wire] = []
        for row in range(self.table.rowCount()):
            cells = []
            for column in range(len(WIRE_COLUMNS)):
                item = self.table.item(row, column)
                cells.append(item.text().strip() if item is not None else "")
            name, diameter, weight, tension, hardware = cells
            if not diameter:
                continue
            try:
                values = [float(v or "0") for v in (diameter, weight, tension, hardware)]
            except ValueError:
                raise ValueError(
                    tr("Row {row}: the wire's numbers are not numbers.").format(row=row + 1)
                ) from None
            out.append(
                mop74.Wire(
                    name,
                    values[0] / 1000.0,
                    values[1],
                    values[2] * 1000.0,
                    values[3] * 1000.0,
                )
            )
        return out

    def _refresh(self, *_args: object) -> None:
        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        try:
            if not self._name.text().strip():
                raise ValueError(tr("The hypothesis needs a name."))
            wires = self.wires()
            if not wires:
                raise ValueError(tr("Give at least one attachment a diameter."))
            weather = self.weather()
            self._loads = mop74.attachment_loads_kn(wires, weather, self._heights)
            zh = mop74.wire_height([self._heights[w.attachment] for w in wires])
            gw = mop74.gust_wire(zh, weather.wind_span, weather.exposure)
            p = mop74.pressure(weather.speed, zh, gw, weather.exposure, kzt=weather.kzt)
        except ValueError as exc:
            self._loads = {}
            self._summary.setText(check_text(str(exc)))
            ok.setEnabled(False)
            return
        ok.setEnabled(True)
        self._summary.setText(
            tr(
                "Wires at zh = {zh} m: Kz {kz}, Gw {gw}, pressure {p} Pa (Cf 1.0). "
                "Loads with factor 1.0 (MOP 74 M.6.3)."
            ).format(
                zh=format_number(zh),
                kz=format_number(mop74.kz(zh, weather.exposure)),
                gw=format_number(gw),
                p=format_number(p),
            )
        )

    def wire_weather(self) -> tuple[float, float]:
        """``(pressure on the wires with cos² of the yaw, Pa; ice at their height, m)``."""
        weather = self.weather()
        rows = [w for w in self.wires() if w.attachment in self._heights]
        heights = [self._heights[w.attachment] for w in rows] or list(self._heights.values())
        zh = mop74.wire_height(heights)
        gw = mop74.gust_wire(zh, weather.wind_span, weather.exposure)
        p = mop74.pressure(weather.speed, zh, gw, weather.exposure, kzt=weather.kzt)
        yaw = math.cos(math.radians(weather.yaw)) ** 2
        ice = mop74.ice_thickness(weather.ice, zh, kzt=weather.kzt) if weather.ice > 0 else 0.0
        return p * yaw, ice

    def tension_from_sag_tension(self, dialog: Any = None) -> bool:
        """Fill the current row's tension from :class:`SagTensionDialog` (``dialog`` for tests)."""
        from opensees_studio.views.dialogs.sag_tension import SagTensionDialog

        row = max(self.table.currentRow(), 0)
        cells = [self.table.item(row, c) for c in (1, 2)]
        try:
            diameter, weight = (float(c.text()) if c is not None else 0.0 for c in cells)
            pressure, ice = self.wire_weather()
        except ValueError:
            self._summary.setText(check_text(tr("Give the row a diameter and a weight first.")))
            return False
        if diameter <= 0.0 or weight <= 0.0:
            self._summary.setText(check_text(tr("Give the row a diameter and a weight first.")))
            return False
        if dialog is None:
            dialog = SagTensionDialog(diameter / 1000.0, weight, pressure, ice, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return False
        if dialog.tension() <= 0.0:
            return False
        self.table.setItem(row, 3, QTableWidgetItem(format_float(dialog.tension() / 1000.0)))
        return True

    def hypothesis_name(self) -> str:
        return self._name.text().strip()

    def azimuth(self) -> str:
        return self._azimuth.currentText()

    def loads(self) -> dict[str, tuple[float, float, float]]:
        """``attachment -> (vertical, transverse, longitudinal)`` kN, as last computed."""
        return dict(self._loads)


__all__ = ["ConductorLoadsDialog"]
