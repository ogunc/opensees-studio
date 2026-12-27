"""The horizontal tension of one wire in a weather, from a known state (ASCE MOP 74 Sec. 4.4).

Opened from Wire Loads From Conductors with that dialog's weather: the wind
pressure on the wire and the ice at the wires' height. The known state is the
wire bare and in still air at a temperature (the stringing or everyday
tension); the change of state of :mod:`opensees_studio.core.towers.sag_tension`
gives the tension in the hypothesis's weather and temperature. SI.
"""

from __future__ import annotations

from PySide6.QtWidgets import QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget

from opensees_studio.core.number_format import format_number
from opensees_studio.core.towers import sag_tension as st
from opensees_studio.core.towers.mop74 import Mop74Error
from opensees_studio.views.dialogs.parametric_wizard import check_text, number_field
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog


class SagTensionDialog(FittedDialog):
    """Ruling span, EA, α and a known state in; the tension H in this weather out."""

    TITLE = "Sag and Tension (Ruling Span)"

    def __init__(
        self,
        diameter: float,
        weight: float,
        pressure: float,
        ice: float,
        parent: QWidget | None = None,
    ) -> None:
        """``diameter`` m, ``weight`` N/m, ``pressure`` Pa on the wire, ``ice`` m radial."""
        super().__init__(parent)
        self.setWindowTitle(tr(self.TITLE))
        self._diameter, self._weight = diameter, weight
        self._pressure, self._ice = pressure, ice
        self._tension = 0.0
        layout = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Level ruling span (Eq. 4-1), catenary (Eqs. 4-4 to 4-8) and a linear elastic "
                "change of state: the wire keeps its unstressed length, stretched by EA and "
                "by α. One state of the wire (initial, or final with the final modulus): no "
                "creep or permanent stretch."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        self.span = number_field(350.0, minimum=1.0, maximum=5000.0, step=10.0, suffix="m")
        self.axial = number_field(50_000.0, minimum=1.0, maximum=1e7, step=1000.0, suffix="kN")
        self.axial.setToolTip(tr("Modulus times area of the wire, from its manufacturer."))
        self.expansion = number_field(19.0, minimum=0.0, maximum=100.0, step=0.5, suffix="e-6/°C")
        self.known_tension = number_field(20.0, minimum=0.001, maximum=1e5, step=1.0, suffix="kN")
        self.known_tension.setToolTip(
            tr("Horizontal tension of the bare wire in still air at the known temperature.")
        )
        self.known_temperature = number_field(
            25.0, minimum=-60.0, maximum=120.0, step=1.0, suffix="°C"
        )
        self.temperature = number_field(15.0, minimum=-60.0, maximum=120.0, step=1.0, suffix="°C")
        self.temperature.setToolTip(tr("Temperature of the wire in this hypothesis."))
        form.addRow(tr("Ruling span:"), self.span)
        form.addRow(tr("EA:"), self.axial)
        form.addRow(tr("Expansion α:"), self.expansion)
        form.addRow(tr("Known tension H (bare, no wind):"), self.known_tension)
        form.addRow(tr("At temperature:"), self.known_temperature)
        form.addRow(tr("Hypothesis temperature:"), self.temperature)
        layout.addLayout(form)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        layout.addWidget(self._buttons)
        for field in (
            self.span,
            self.axial,
            self.expansion,
            self.known_tension,
            self.known_temperature,
            self.temperature,
        ):
            field.valueChanged.connect(self._refresh)
        self._refresh()

    def tension(self) -> float:
        """The horizontal tension in this weather, N (0 when it cannot be found)."""
        return self._tension

    def _refresh(self, *_args: object) -> None:
        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        try:
            bare = st.unit_load(self._weight, self._diameter)
            load = st.unit_load(self._weight, self._diameter, self._pressure, self._ice)
            known = st.WireState(
                self.known_tension.value() * 1000.0, bare, self.known_temperature.value()
            )
            span = self.span.value()
            self._tension = st.change_of_state(
                span,
                self.axial.value() * 1000.0,
                self.expansion.value() * 1e-6,
                known,
                load,
                self.temperature.value(),
            )
        except Mop74Error as exc:
            self._tension = 0.0
            self.summary.setText(check_text(tr(str(exc))))
            ok.setEnabled(False)
            return
        ok.setEnabled(True)
        known_sag = st.sag(span, known.tension / bare)
        self.summary.setText(
            tr(
                "Load {w} N/m (wind {p} Pa, ice {ice} mm): H = {h} kN, sag {sag} m "
                "(known state: sag {known_sag} m)."
            ).format(
                w=format_number(load),
                p=format_number(self._pressure),
                ice=format_number(self._ice * 1000.0),
                h=format_number(self._tension / 1000.0),
                sag=format_number(st.sag(span, self._tension / load)),
                known_sag=format_number(known_sag),
            )
        )


__all__ = ["SagTensionDialog"]
