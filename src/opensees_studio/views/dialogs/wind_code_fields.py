"""The inputs of a wind code (RNC-07, ASCE 7-16), shared by the wind dialogs."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QComboBox, QFormLayout, QLabel, QWidget

from opensees_studio.core.storey_wind import WIND_LOAD_CODES, WindLoadParameters
from opensees_studio.views.dialogs.warehouse_wizard import WIND_EXPOSURES, WIND_TOPOGRAPHIES
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr


def wind_field(value: float, lo: float = 0.0, hi: float = 1e6) -> FloatField:
    field = FloatField()
    field.setRange(lo, hi)
    field.setValue(value)
    return field


class WindCodeFields:
    """Adds the rows of the code and of its site to ``form``; only the chosen code's are enabled."""

    def __init__(self, form: QFormLayout) -> None:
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
        self.speed = wind_field(50.0, 0.0, 200.0)
        self.exposure = QComboBox()
        for key, label in WIND_EXPOSURES["asce7"]:
            self.exposure.addItem(tr(label), key)
        self.exposure.setCurrentIndex(1)
        self.kzt = wind_field(1.0, 0.01, 10.0)
        self.kd = wind_field(0.85, 0.01, 10.0)
        self.ke = wind_field(1.0, 0.01, 10.0)
        self.gust = wind_field(0.85, 0.01, 10.0)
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
        self.code.currentIndexChanged.connect(self._on_code_changed)
        self._on_code_changed()

    def code_key(self) -> str:
        return str(self.code.currentData())

    def _on_code_changed(self) -> None:
        asce = self.code_key() == "asce7_16"
        for widget in self._rnc_rows:
            widget.setEnabled(not asce)
        for widget in self._asce_rows:
            widget.setEnabled(asce)

    def connect_changes(self, slot: Callable[[], None]) -> None:
        """Call ``slot`` when any input but the code changes."""
        for combo in (self.zone, self.group, self.roughness, self.topography, self.exposure):
            combo.currentIndexChanged.connect(lambda _index: slot())
        for number in (self.speed, self.kzt, self.kd, self.ke, self.gust):
            number.valueChanged.connect(lambda _value: slot())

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
        )
