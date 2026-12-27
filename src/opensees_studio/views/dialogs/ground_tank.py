"""Design → Ground Tank (AWWA D100-21): a calculator for a flat-bottom steel tank.

Fields on the left (the tank, its courses, the anchors, the wind and the
earthquake of the site), the report on the right; the report follows every
field. Everything it computes is :func:`opensees_studio.core.tanks.ground.ground_tank_report`:
this dialog only turns the fields into its inputs and its result into a page.
Units are SI whatever the project's: m, mm, MPa, kN, m/s.
"""

from __future__ import annotations

import html
import math

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.number_format import format_number
from opensees_studio.core.tanks import awwa_d100 as d100
from opensees_studio.core.tanks.awwa_d100 import AwwaError
from opensees_studio.core.tanks.ground import (
    GroundSeismic,
    GroundTankReport,
    GroundTankSpec,
    GroundWind,
    Message,
    ground_tank_report,
)
from opensees_studio.views.dialogs.parametric_wizard import number_field
from opensees_studio.views.float_field import format_float
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog, scroll_area

_COURSE_HEADERS = ("Height [m]", "Thickness [mm]")


def _n(value: float) -> str:
    return format_number(value) if math.isfinite(value) else "—"


def message_text(message: Message) -> str:
    """``message`` in the interface language, its numbers through ``format_number``."""
    return tr(message.template).format(**{k: format_number(v) for k, v in message.values.items()})


def _rows(title: str, rows: list[tuple[str, str, str]]) -> str:
    body = "".join(
        f"<tr><td>{html.escape(tr(label))}</td><td align='right'>{value}</td><td>{unit}</td></tr>"
        for label, value, unit in rows
    )
    return f"<h3>{html.escape(tr(title))}</h3><table cellspacing='4'>{body}</table>"


def report_html(report: GroundTankReport) -> str:
    """The report as a page: courses, wind, earthquake, findings and notes."""
    spec = report.spec
    parts = [
        _rows(
            "Tank",
            [
                ("Capacity", _n(report.capacity), "m³"),
                ("Shell height", _n(spec.shell_height), "m"),
                ("Anchored", tr("Yes") if spec.anchored else tr("No"), ""),
            ],
        )
    ]
    head = "".join(
        f"<th>{html.escape(tr(h))}</th>"
        for h in (
            "Course",
            "t [mm]",
            "Required [mm]",
            "Hydrostatic [MPa]",
            "Hydrodynamic [MPa]",
            "s E [MPa]",
            "Earthquake ratio",
        )
    )
    body = ""
    for c in report.courses:
        ratio = _n(c.seismic_ratio) if report.seismic is not None else "—"
        body += (
            f"<tr><td>{c.index}</td><td>{_n(c.thickness * 1000)}</td><td>{_n(c.required * 1000)}</td>"
            f"<td>{_n(c.hydrostatic / 1e6)}</td><td>{_n(c.hydrodynamic / 1e6)}</td>"
            f"<td>{_n(c.allowable / 1e6)}</td><td>{ratio}</td></tr>"
        )
    parts.append(
        f"<h3>{html.escape(tr('Shell courses (Eq 3-37, Sec. 13.5.4.2.3)'))}</h3>"
        f"<table border='1' cellspacing='0' cellpadding='3'><tr>{head}</tr>{body}</table>"
    )
    wind = report.wind
    if wind is not None:
        rows = [
            ("Cf (Table 3)", _n(wind.cf), ""),
            ("pw at the top", _n(wind.pressure_top / 1000), "kPa"),
            ("Base shear", _n(wind.shear / 1000), "kN"),
            ("Overturning moment", _n(wind.moment / 1000), "kN·m"),
            ("Dead weight resisting", _n(wind.resisting / 1000), "kN"),
        ]
        if wind.uplift_per_anchor is not None:
            rows.append(("PW per anchor (Eq 3-39)", _n(wind.uplift_per_anchor / 1000), "kN"))
        parts.append(_rows("Wind (Sec. 3.1.6)", rows))
    quake = report.seismic
    if quake is not None:
        rows = [
            ("SDS", _n(quake.sds), "g"),
            ("SD1", _n(quake.sd1), "g"),
            ("Ai (Eq 13-13)", _n(quake.ai), "g"),
            ("Tc (Eq 13-18)", _n(quake.tc), "s"),
            ("Ac (Eq 13-14)", _n(quake.ac), "g"),
            ("Wi / Wc", f"{_n(quake.wi / 1000)} / {_n(quake.wc / 1000)}", "kN"),
            ("Xi / Xc", f"{_n(quake.xi)} / {_n(quake.xc)}", "m"),
            ("Ms (Eq 13-19)", _n(quake.moment / 1000), "kN·m"),
            ("Vf (Eq 13-27)", _n(quake.shear / 1000), "kN"),
            ("Sliding resistance (Eq 13-48)", _n(quake.sliding_allow / 1000), "kN"),
        ]
        if not spec.anchored:
            rows += [
                ("wL (Eq 13-33)", _n(quake.wl / 1000), "kN/m"),
                ("J (Eq 13-32)", _n(quake.j), ""),
                ("Annulus width L (Eq 13-34)", _n(quake.annulus_width), "m"),
            ]
        rows += [
            ("Shell compression (Eq 13-35/36)", _n(quake.sigma_c / 1e6), "MPa"),
            ("Allowable compression (Eq 13-43/44)", _n(quake.sigma_e / 1e6), "MPa"),
            ("Sloshing wave d (Eq 13-49)", _n(quake.wave), "m"),
            ("Design freeboard (Table 25)", _n(quake.freeboard), "m"),
            ("Freeboard provided", _n(quake.freeboard_provided), "m"),
        ]
        if quake.uplift_per_anchor is not None and quake.ductility_per_anchor is not None:
            rows += [
                ("PS per anchor (Eq 3-40)", _n(quake.uplift_per_anchor / 1000), "kN"),
                ("Pab per anchor (Eq 3-38)", _n(quake.ductility_per_anchor / 1000), "kN"),
            ]
        parts.append(_rows("Earthquake (Sec. 13.5)", rows))
    if spec.anchored:
        parts.append(
            _rows(
                "Anchors",
                [
                    ("Root area per anchor", _n(report.anchor_area * 1e6), "mm²"),
                    ("Allowable, wind", _n(report.anchor_allowable_wind / 1e6), "MPa"),
                    ("Allowable, earthquake", _n(report.anchor_allowable_seismic / 1e6), "MPa"),
                ],
            )
        )
    if report.problems:
        items = "".join(f"<li>{html.escape(message_text(m))}</li>" for m in report.problems)
        parts.append(
            f"<h3 style='color:#a00'>{html.escape(tr('Does not pass'))}</h3><ul>{items}</ul>"
        )
    else:
        parts.append(f"<h3 style='color:#070'>{html.escape(tr('Every check passes'))}</h3>")
    notes = "".join(f"<li>{html.escape(message_text(m))}</li>" for m in report.notes)
    parts.append(f"<h3>{html.escape(tr('Notes'))}</h3><ul>{notes}</ul>")
    return "".join(parts)


class GroundTankDialog(FittedDialog):
    """A flat-bottom tank and its site; the AWWA D100-21 checks update as you type."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Ground Tank (AWWA D100-21)")
        self.setProperty(TOPIC_PROPERTY, "design.ground_tank")
        self._report: GroundTankReport | None = None
        self._error = ""
        inputs = QWidget()
        form = QFormLayout(inputs)
        self._diameter = number_field(12.0, minimum=0.5, maximum=200.0, step=0.5, suffix="m")
        self._depth = number_field(8.0, minimum=0.1, maximum=100.0, step=0.5, suffix="m")
        self._depth.setToolTip("Maximum water level above the bottom (also the operating level).")
        self._course_count = QSpinBox()
        self._course_count.setRange(1, 30)
        self._course_count.setValue(4)
        self._courses = QTableWidget(0, 2)
        self._courses.setHorizontalHeaderLabels(list(_COURSE_HEADERS))
        self._courses.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._courses.setToolTip("Shell courses from the bottom up.")
        self._courses.setMinimumHeight(140)
        self._bottom = number_field(6.35, minimum=1.0, maximum=100.0, step=0.5, suffix="mm")
        self._annulus = number_field(0.0, minimum=0.0, maximum=100.0, step=0.5, suffix="mm")
        self._annulus.setToolTip(
            "Thickness of a butt-welded bottom annulus; 0 takes the bottom plate."
        )
        self._shell_fy = number_field(250.0, minimum=200.0, maximum=700.0, step=5.0, suffix="MPa")
        self._annulus_fy = number_field(250.0, minimum=200.0, maximum=700.0, step=5.0, suffix="MPa")
        self._corrosion = number_field(0.0, minimum=0.0, maximum=10.0, step=0.5, suffix="mm")
        self._efficiency = number_field(0.85, minimum=0.1, maximum=1.0, step=0.05)
        self._efficiency.setToolTip(
            "Joint efficiency E of Table 11 (0.85 for complete-penetration butt joints)."
        )
        self._roof = number_field(60.0, minimum=0.0, maximum=1e6, step=5.0, suffix="kN")
        self._roof.setToolTip("Roof with its framing and permanent loads (no live load).")
        self._roof_share = number_field(1.0, minimum=0.0, maximum=1.0, step=0.1)
        self._roof_share.setToolTip(
            "Share of the roof that the shell carries: 1 without interior columns."
        )
        self._extra = number_field(0.0, minimum=0.0, maximum=1e6, step=5.0, suffix="kN")
        self._anchored = QCheckBox("Mechanically anchored")
        self._anchors = QSpinBox()
        self._anchors.setRange(1, 500)
        self._anchors.setValue(16)
        self._anchor_d = number_field(31.75, minimum=10.0, maximum=150.0, step=1.0, suffix="mm")
        self._anchor_fy = number_field(250.0, minimum=200.0, maximum=1000.0, step=5.0, suffix="MPa")
        self._anchor_fu = number_field(400.0, minimum=300.0, maximum=1200.0, step=5.0, suffix="MPa")
        self._wind_on = QCheckBox("Wind")
        self._wind_on.setChecked(True)
        self._speed = number_field(45.0, minimum=10.0, maximum=120.0, step=1.0, suffix="m/s")
        self._exposure = QComboBox()
        for key in d100.EXPOSURES:
            self._exposure.addItem(key, userData=key)
        self._surface = QComboBox()
        for key, text in (("smooth", "Smooth"), ("rough", "Rough"), ("very rough", "Very rough")):
            self._surface.addItem(tr(text), userData=key)
        self._kzt = number_field(1.0, minimum=1.0, maximum=3.0, step=0.05)
        self._seismic_on = QCheckBox("Earthquake")
        self._seismic_on.setChecked(True)
        self._ss = number_field(1.0, minimum=0.0, maximum=5.0, step=0.05, suffix="g")
        self._s1 = number_field(0.4, minimum=0.0, maximum=5.0, step=0.05, suffix="g")
        self._site = QComboBox()
        for key in ("A", "B", "C", "D", "E"):
            self._site.addItem(key, userData=key)
        self._site.setCurrentIndex(3)
        self._risk = QComboBox()
        for category, roman in ((2, "II"), (3, "III"), (4, "IV")):
            self._risk.addItem(roman, userData=category)
        self._risk.setCurrentIndex(2)
        self._tl = number_field(8.0, minimum=0.5, maximum=20.0, step=1.0, suffix="s")
        form.addRow("Diameter:", self._diameter)
        form.addRow("Water depth:", self._depth)
        form.addRow("Shell courses:", self._course_count)
        form.addRow(self._courses)
        form.addRow("Bottom plate:", self._bottom)
        form.addRow("Bottom annulus:", self._annulus)
        form.addRow("Shell Fy:", self._shell_fy)
        form.addRow("Annulus Fy:", self._annulus_fy)
        form.addRow("Corrosion allowance:", self._corrosion)
        form.addRow("Joint efficiency:", self._efficiency)
        form.addRow("Roof weight:", self._roof)
        form.addRow("Roof share on the shell:", self._roof_share)
        form.addRow("Appurtenances on the shell:", self._extra)
        form.addRow(self._anchored)
        form.addRow("Anchors:", self._anchors)
        form.addRow("Anchor diameter:", self._anchor_d)
        form.addRow("Anchor Fy:", self._anchor_fy)
        form.addRow("Anchor Fu:", self._anchor_fu)
        form.addRow(self._wind_on)
        form.addRow("Wind speed:", self._speed)
        form.addRow("Exposure:", self._exposure)
        form.addRow("Topographic factor Kzt:", self._kzt)
        form.addRow("Tank surface:", self._surface)
        form.addRow(self._seismic_on)
        form.addRow("Ss:", self._ss)
        form.addRow("S1:", self._s1)
        form.addRow("Site class:", self._site)
        form.addRow("Risk category:", self._risk)
        form.addRow("TL:", self._tl)
        self._page = QTextBrowser()
        self._page.setMinimumWidth(460)
        row = QHBoxLayout()
        row.addWidget(scroll_area(inputs, vertical_only=True))
        row.addWidget(self._page, 1)
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._set_courses(4, ((2.4, 8.0), (2.4, 6.35), (2.4, 6.35), (2.4, 6.35)))
        for field in (
            self._diameter,
            self._depth,
            self._bottom,
            self._annulus,
            self._shell_fy,
            self._annulus_fy,
            self._corrosion,
            self._efficiency,
            self._roof,
            self._roof_share,
            self._extra,
            self._anchor_d,
            self._anchor_fy,
            self._anchor_fu,
            self._speed,
            self._kzt,
            self._ss,
            self._s1,
            self._tl,
        ):
            field.valueChanged.connect(self._refresh)
        for combo in (self._exposure, self._surface, self._site, self._risk):
            combo.currentIndexChanged.connect(self._refresh)
        for box in (self._anchored, self._wind_on, self._seismic_on):
            box.toggled.connect(self._refresh)
        self._anchors.valueChanged.connect(self._refresh)
        self._course_count.valueChanged.connect(self._on_course_count)
        self._courses.itemChanged.connect(self._refresh)
        self.resize(1100, 720)
        self._refresh()

    # ── courses ─────────────────────────────────────────────────────
    def _set_courses(self, count: int, values: tuple[tuple[float, float], ...]) -> None:
        self._courses.blockSignals(True)
        self._courses.setRowCount(count)
        for row in range(count):
            height, thickness = values[min(row, len(values) - 1)]
            for col, value in enumerate((height, thickness)):
                if self._courses.item(row, col) is None:
                    self._courses.setItem(row, col, QTableWidgetItem(format_float(value)))
        self._courses.blockSignals(False)

    def _on_course_count(self, count: int) -> None:
        rows = []
        for row in range(self._courses.rowCount()):
            rows.append(self._course_row(row) or (2.4, 6.35))
        self._set_courses(count, tuple(rows) or ((2.4, 6.35),))
        self._refresh()

    def _course_row(self, row: int) -> tuple[float, float] | None:
        try:
            cells = [self._courses.item(row, col) for col in (0, 1)]
            return float(cells[0].text()), float(cells[1].text())  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            return None

    # ── inputs ──────────────────────────────────────────────────────
    def spec(self) -> GroundTankSpec:
        courses = []
        for row in range(self._courses.rowCount()):
            values = self._course_row(row)
            if values is None:
                raise AwwaError(tr("Course {n}: enter a height and a thickness.").format(n=row + 1))
            courses.append((values[0], values[1] / 1000.0))
        annulus = self._annulus.value()
        return GroundTankSpec(
            diameter=self._diameter.value(),
            water_depth=self._depth.value(),
            courses=tuple(courses),
            bottom_thickness=self._bottom.value() / 1000.0,
            annulus_thickness=annulus / 1000.0 if annulus > 0.0 else None,
            shell_fy=self._shell_fy.value() * 1e6,
            annulus_fy=self._annulus_fy.value() * 1e6,
            corrosion=self._corrosion.value() / 1000.0,
            joint_efficiency=self._efficiency.value(),
            roof_weight=self._roof.value(),
            roof_on_shell=self._roof_share.value(),
            appurtenances=self._extra.value(),
            anchored=self._anchored.isChecked(),
            anchors=self._anchors.value() if self._anchored.isChecked() else 0,
            anchor_diameter=self._anchor_d.value() / 1000.0,
            anchor_fy=self._anchor_fy.value() * 1e6,
            anchor_fu=self._anchor_fu.value() * 1e6,
        )

    def wind(self) -> GroundWind | None:
        if not self._wind_on.isChecked():
            return None
        return GroundWind(
            speed=self._speed.value(),
            exposure=self._exposure.currentData(),
            kzt=self._kzt.value(),
            surface=self._surface.currentData(),
        )

    def seismic(self) -> GroundSeismic | None:
        if not self._seismic_on.isChecked():
            return None
        return GroundSeismic(
            ss=self._ss.value(),
            s1=self._s1.value(),
            site_class=self._site.currentData(),
            risk_category=self._risk.currentData(),
            tl=self._tl.value(),
        )

    def report(self) -> GroundTankReport | None:
        """The report of the fields as they stand (``None`` when they describe no tank)."""
        return self._report

    def error(self) -> str:
        return self._error

    def _refresh(self, *_args: object) -> None:
        groups: tuple[tuple[QCheckBox, tuple[QWidget, ...]], ...] = (
            (self._anchored, (self._anchors, self._anchor_d, self._anchor_fy, self._anchor_fu)),
            (self._wind_on, (self._speed, self._exposure, self._kzt, self._surface)),
            (self._seismic_on, (self._ss, self._s1, self._site, self._risk, self._tl)),
        )
        for box, widgets in groups:
            for widget in widgets:
                widget.setEnabled(box.isChecked())
        try:
            self._report = ground_tank_report(self.spec(), self.wind(), self.seismic())
            self._error = ""
        except AwwaError as exc:
            self._report = None
            self._error = tr(str(exc))
        if self._report is None:
            self._page.setHtml(f"<p style='color:#a00'>{html.escape(self._error)}</p>")
        else:
            self._page.setHtml(report_html(self._report))
