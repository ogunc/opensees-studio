"""What the telecom tower and monopole wizards share: appurtenances and the TIA-222-H wind.

:class:`AppurtenanceEditor` is the table of appurtenances (antennas, dishes,
mounts) with the feed lines below it; :class:`WindForm` the wind of the site.
Both emit ``changed`` whenever a value changes and answer with core objects
(:class:`~opensees_studio.core.towers.Appurtenance`,
:class:`~opensees_studio.core.towers.FeedLine`,
:class:`~opensees_studio.core.towers.TowerWind`).
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.towers import (
    DEFAULT_SERVICE_SPEED,
    Appurtenance,
    Exposure,
    FeedLine,
    TowerIce,
    TowerWind,
)
from opensees_studio.core.towers.tia_seismic import SITE_CLASSES, TowerSeismic
from opensees_studio.views.dialogs.parametric_wizard import check_text, number_field
from opensees_studio.views.float_field import format_float
from opensees_studio.views.i18n import tr
from opensees_studio.views.table_copy import table_item

#: Columns of the appurtenance table.
APPURTENANCE_COLUMNS = (
    "Name",
    "Elevation",
    "Count",
    "EPA front [m²]",
    "EPA side [m²]",
    "Weight each [kN]",
    "Azimuth [°]",
    "Ka",
    "EPA front with ice [m²]",
    "EPA side with ice [m²]",
    "Ice weight each [kN]",
)

#: The first column that may stay empty (the ice columns).
_OPTIONAL_COLUMN = 8

#: The appurtenance a new structure starts with: six panel antennas on three sectors.
DEFAULT_APPURTENANCE = ("Panel antennas", 6, 0.85, 0.35, 0.25, 0.0, 0.8)


class AppurtenanceEditor(QWidget):
    """The appurtenance table, its buttons and the feed lines."""

    changed = Signal()

    def __init__(self, elevation: float, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.error = ""
        self._elevation = elevation
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, len(APPURTENANCE_COLUMNS))
        self.table.setHorizontalHeaderLabels([tr(c) for c in APPURTENANCE_COLUMNS])
        self.table.setToolTip(
            "Elevation above the base in the project's length. EPA is the effective "
            "projected area (CA·AA) of one, facing the wind (front) and edgewise (side). "
            "Azimuth: where it faces, in degrees from the normal to face 1 (the face on the "
            "-Y side) towards +X. Ka: 1.0 exposed, 0.8 for three or more mounts at one level. "
            "The ice columns are used only with ice: empty EPA with ice is the EPA without it, "
            "empty ice weight is none."
        )
        self.table.itemChanged.connect(self._on_changed)
        buttons = QHBoxLayout()
        add = QPushButton("Add appurtenance")
        remove = QPushButton("Remove selected")
        add.clicked.connect(lambda: self.add(Appurtenance("", self._elevation, 1.0, 0.5, 0.2)))
        remove.clicked.connect(self._remove_selected)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        layout.addWidget(self.table)
        layout.addLayout(buttons)
        form = QFormLayout()
        self.line_epa = number_field(0.15, minimum=0.0, maximum=10.0, step=0.01, suffix="m²/m")
        self.line_epa.setToolTip(
            "Feed lines and the ladder from the base to the top appurtenance: their EPA per "
            "metre of tower (zero: none)."
        )
        self.line_weight = number_field(0.05, minimum=0.0, maximum=10.0, step=0.01, suffix="kN/m")
        self.line_epa_ice = number_field(0.15, minimum=0.0, maximum=10.0, step=0.01, suffix="m²/m")
        self.line_epa_ice.setToolTip("The EPA of the feed lines per metre with ice on them.")
        self.line_ice_weight = number_field(
            0.0, minimum=0.0, maximum=10.0, step=0.01, suffix="kN/m"
        )
        self.line_ice_weight.setToolTip("The weight of the ice on the feed lines per metre.")
        form.addRow("Feed lines, EPA:", self.line_epa)
        form.addRow("Feed lines, weight:", self.line_weight)
        form.addRow("Feed lines, EPA with ice:", self.line_epa_ice)
        form.addRow("Feed lines, ice weight:", self.line_ice_weight)
        layout.addLayout(form)
        self.note = QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        for field in (self.line_epa, self.line_weight, self.line_epa_ice, self.line_ice_weight):
            field.valueChanged.connect(self.changed)

    def set_default_elevation(self, elevation: float) -> None:
        """Where a new row starts."""
        self._elevation = elevation

    def add(self, item: Appurtenance) -> None:
        """A row for ``item`` at the end of the table."""
        row = self.table.rowCount()
        self.table.blockSignals(True)
        self.table.insertRow(row)
        values = (
            item.name,
            format_float(item.elevation),
            str(item.count),
            format_float(item.epa_front),
            format_float(item.epa_side),
            format_float(item.weight),
            format_float(item.azimuth),
            format_float(item.ka),
            "" if item.epa_front_ice is None else format_float(item.epa_front_ice),
            "" if item.epa_side_ice is None else format_float(item.epa_side_ice),
            format_float(item.ice_weight) if item.ice_weight else "",
        )
        for column, text in enumerate(values):
            self.table.setItem(row, column, table_item(text))
        self.table.blockSignals(False)
        self._on_changed()

    def add_default(self, elevation: float) -> None:
        name, count, front, side, weight, azimuth, ka = DEFAULT_APPURTENANCE
        self.add(Appurtenance(tr(name), elevation, front, side, weight, count, azimuth, ka))

    def _remove_selected(self) -> None:
        for row in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(row)
        self._on_changed()

    def _on_changed(self, *_args: object) -> None:
        try:
            items = self.appurtenances()
        except ValueError as exc:
            self.error = str(exc)
            self.note.setText(check_text(self.error))
        else:
            self.error = ""
            self.note.setText(tr("{n} appurtenance row(s).").format(n=len(items)) if items else "")
        self.changed.emit()

    def appurtenances(self) -> tuple[Appurtenance, ...]:
        """The rows of the table.

        Raises:
            ValueError: when a cell is not a number.
        """
        out: list[Appurtenance] = []
        for row in range(self.table.rowCount()):

            def cell(column: int, row: int = row) -> str:
                item = self.table.item(row, column)
                return item.text().strip() if item is not None else ""

            try:
                numbers = [float(cell(c).replace(",", ".")) for c in range(1, 8)]
            except ValueError:
                raise ValueError(
                    tr("Row {row}: every column but the name is a number.").format(row=row + 1)
                ) from None
            elevation, count, front, side, weight, azimuth, ka = numbers
            if count < 1 or count != int(count):
                raise ValueError(tr("Row {row}: the count is a whole number.").format(row=row + 1))
            optional: list[float | None] = []
            for column in range(_OPTIONAL_COLUMN, len(APPURTENANCE_COLUMNS)):
                text = cell(column).replace(",", ".")
                try:
                    optional.append(float(text) if text else None)
                except ValueError:
                    raise ValueError(
                        tr("Row {row}: every column but the name is a number.").format(row=row + 1)
                    ) from None
            front_ice, side_ice, ice_weight = optional
            out.append(
                Appurtenance(
                    cell(0),
                    elevation,
                    front,
                    side,
                    weight,
                    int(count),
                    azimuth,
                    ka,
                    front_ice,
                    side_ice,
                    ice_weight or 0.0,
                )
            )
        return tuple(out)

    def feed_lines(self, height: float) -> tuple[FeedLine, ...]:
        """The feed lines from the base to the highest appurtenance (or the top)."""
        if self.line_epa.value() <= 0.0 and self.line_weight.value() <= 0.0:
            return ()
        items = self.appurtenances()
        top = min(max((i.elevation for i in items), default=height), height)
        if top <= 0.0:
            return ()
        return (
            FeedLine(
                0.0,
                top,
                self.line_epa.value(),
                self.line_weight.value(),
                epa_ice=self.line_epa_ice.value(),
                ice_weight=self.line_ice_weight.value(),
            ),
        )


class WindForm(QWidget):
    """The TIA-222-H wind of the site."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None, *, patterns: bool = True) -> None:
        super().__init__(parent)
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        self.form = form
        self.speed = number_field(45.0, minimum=1.0, maximum=150.0, step=1.0, suffix="m/s")
        self.speed.setToolTip(
            "Basic wind speed V of TIA-222-H: the 3-second gust at 10 m of the risk "
            "category of the structure (ASCE 7 maps or the local code converted to a 3-s gust)."
        )
        self.exposure = QComboBox()
        for exposure in Exposure:
            self.exposure.addItem(exposure.value, userData=exposure)
        self.exposure.setCurrentIndex(1)
        self.topo = QSpinBox()
        self.topo.setRange(1, 4)
        self.topo.setToolTip(
            "Topographic category 1 (flat) to 4 of TIA-222-H 2.6.6; 2 to 4 need the crest height."
        )
        self.crest = number_field(0.0, minimum=0.0, maximum=2000.0, step=5.0, suffix="m")
        self.site = number_field(0.0, minimum=0.0, maximum=6000.0, step=50.0, suffix="m")
        self.site.setToolTip("Ground elevation above sea level, for the factor Ke.")
        self.service = QCheckBox("Service wind cases")
        self.service.setChecked(True)
        self.service_speed = number_field(
            DEFAULT_SERVICE_SPEED, minimum=1.0, maximum=150.0, step=1.0, suffix="m/s"
        )
        self.service_speed.setToolTip("TIA-222-H 2.8.3: 60 mph (26.8 m/s) unless specified.")
        form.addRow("Basic wind speed:", self.speed)
        form.addRow("Exposure:", self.exposure)
        form.addRow("Topographic category:", self.topo)
        form.addRow("Crest height:", self.crest)
        form.addRow("Site elevation:", self.site)
        form.addRow(self.service)
        form.addRow("Service wind speed:", self.service_speed)
        self.patterns = QCheckBox("Pattern loads (TIA-222-H 3.7)")
        self.patterns.setToolTip(
            "Extra wind cases with the mean pressure (0.55, 0.60 or 0.65 of the wind by "
            "exposure) above and below the change of slope of a lattice tower, or in each of "
            "the top three spans of a guyed mast when one is longer than 80 ft; each with 1.2D."
        )
        self.patterns.toggled.connect(self.changed)
        if patterns:
            form.addRow(self.patterns)
        else:
            self.patterns.hide()
        self.ice = QCheckBox("Ice cases")
        self.ice.setToolTip(
            "TIA-222-H ice: a case ICE with the weight of the ice on the members, appurtenances "
            "and feed lines, a wind on the iced structure per direction, and 1.2D + 1.0Di + 1.0Wi."
        )
        self.ice_thickness = number_field(25.0, minimum=0.0, maximum=200.0, step=5.0, suffix="mm")
        self.ice_thickness.setToolTip(
            "Design ice thickness ti of the map; it grows with height (Kiz) and topography."
        )
        self.ice_speed = number_field(13.4, minimum=1.0, maximum=80.0, step=1.0, suffix="m/s")
        self.ice_speed.setToolTip("Wind speed concurrent with the ice, Vi (3-s gust at 10 m).")
        self.risk = QComboBox()
        for numeral, value in (("I", 1), ("II", 2), ("III", 3), ("IV", 4)):
            self.risk.addItem(numeral, userData=value)
        self.risk.setCurrentIndex(1)
        self.risk.setToolTip(
            "Risk category of the structure: the importance factors of ice (Ii) and "
            "earthquake (Ie)."
        )
        form.addRow(self.ice)
        form.addRow("Ice thickness:", self.ice_thickness)
        form.addRow("Wind speed with ice:", self.ice_speed)
        form.addRow("Risk category:", self.risk)
        for field in (self.ice_thickness, self.ice_speed):
            field.valueChanged.connect(self.changed)
            field.setEnabled(False)
            self.ice.toggled.connect(field.setEnabled)
        self.risk.currentIndexChanged.connect(self.changed)
        self.ice.toggled.connect(self.changed)

        self.seismic = QCheckBox("Earthquake cases")
        self.seismic.setToolTip(
            "TIA-222-H 2.7, equivalent lateral force: one case EQ per wind direction from the "
            "weight of the structure, and (1.2 + 0.2 SDS) D + 1.0 E, (0.9 - 0.2 SDS) D + 1.0 E."
        )
        self.ss = number_field(1.0, minimum=0.0, maximum=4.0, step=0.05, suffix="g")
        self.ss.setToolTip("Ss: mapped spectral acceleration at short periods.")
        self.s1 = number_field(0.4, minimum=0.0, maximum=2.0, step=0.05, suffix="g")
        self.s1.setToolTip("S1: mapped spectral acceleration at 1 s.")
        self.site_class = QComboBox()
        for name in SITE_CLASSES:
            self.site_class.addItem(name, userData=name)
        self.site_class.setCurrentIndex(SITE_CLASSES.index("D"))
        self.default_site = QCheckBox("Site class D by default (no soil data)")
        self.default_site.setChecked(True)
        self.default_site.setToolTip("Fa is then at least 1.2 (TIA-222-H 2.7.4).")
        self.tl = number_field(8.0, minimum=0.5, maximum=20.0, step=1.0, suffix="s")
        self.tl.setToolTip("TL: long-period transition period of the site.")
        self.period = number_field(0.0, minimum=0.0, maximum=20.0, step=0.1, suffix="s")
        self.period.setToolTip(
            "Fundamental period; zero lets the plan compute it (TIA-222-H 2.7.7.1.3: the "
            "lattice formula, the guyed mast formula, or Rayleigh on a pole)."
        )
        form.addRow(self.seismic)
        form.addRow("Ss:", self.ss)
        form.addRow("S1:", self.s1)
        form.addRow("Site class:", self.site_class)
        form.addRow(self.default_site)
        form.addRow("TL:", self.tl)
        form.addRow("Period:", self.period)
        seismic_widgets = (
            self.ss,
            self.s1,
            self.site_class,
            self.default_site,
            self.tl,
            self.period,
        )
        for widget in seismic_widgets:
            widget.setEnabled(False)
            self.seismic.toggled.connect(widget.setEnabled)
        for field in (self.ss, self.s1, self.tl, self.period):
            field.valueChanged.connect(self.changed)
        self.site_class.currentIndexChanged.connect(self._on_site_class)
        self.default_site.toggled.connect(self.changed)
        self.seismic.toggled.connect(self._on_site_class)
        for field in (self.speed, self.crest, self.site, self.service_speed):
            field.valueChanged.connect(self.changed)
        self.exposure.currentIndexChanged.connect(self.changed)
        self.topo.valueChanged.connect(self.changed)
        self.service.toggled.connect(self.service_speed.setEnabled)
        self.service.toggled.connect(self.changed)

    def wind(self) -> TowerWind:
        return TowerWind(
            speed=self.speed.value(),
            exposure=self.exposure.currentData(),
            topographic_category=self.topo.value(),
            crest_height=self.crest.value(),
            site_elevation=self.site.value(),
            service_speed=self.service_speed.value() if self.service.isChecked() else None,
            patterns=self.patterns.isChecked(),
        )

    def _on_site_class(self, *_args: object) -> None:
        self.default_site.setEnabled(
            self.seismic.isChecked() and self.site_class.currentData() == "D"
        )
        self.changed.emit()

    def tower_seismic(self) -> TowerSeismic | None:
        """The earthquake of the site, or None when the earthquake cases are off."""
        if not self.seismic.isChecked():
            return None
        site = self.site_class.currentData()
        return TowerSeismic(
            ss=self.ss.value(),
            s1=self.s1.value(),
            site_class=site,
            default_site=site == "D" and self.default_site.isChecked(),
            risk_category=self.risk.currentData(),
            tl=self.tl.value(),
            period=self.period.value() or None,
        )

    def tower_ice(self) -> TowerIce | None:
        """The ice of the site, or None when the ice cases are off."""
        if not self.ice.isChecked():
            return None
        return TowerIce(
            thickness=self.ice_thickness.value() / 1000.0,
            speed=self.ice_speed.value(),
            risk_category=self.risk.currentData(),
        )


__all__ = ["APPURTENANCE_COLUMNS", "AppurtenanceEditor", "WindForm"]
