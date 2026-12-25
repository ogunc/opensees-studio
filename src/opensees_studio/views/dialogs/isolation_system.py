"""Design → Isolation System (ASCE 7-16 Chapter 17, equivalent lateral force procedure).

The System tab holds the isolator types (count, Qd, K2, Dy and the λ factors of
17.2.8.4), the structure above (W, Ws, R, Tfb, plan, levels) and the MCER
parameters; the Results tab runs
:func:`opensees_studio.core.design.asce7_isolation.isolation_elf` for the upper
and the lower bound. Forces and lengths are in the project's units.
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
    QTableWidget,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.design.asce7_isolation import IsolationReport, isolation_elf
from opensees_studio.core.design.isolation_from_model import isolators_from_model
from opensees_studio.core.design.isolation_model import (
    IsolationDesign,
    IsolationStorey,
    IsolatorType,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import gravity, labels_for, metres_per_unit
from opensees_studio.views.dialogs.parametric_wizard import number_field
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

_ISOLATOR_HEADERS = ("Name", "Count", "Qd", "K2", "Dy", "λQd max", "λQd min", "λK2 max", "λK2 min")
_STOREY_HEADERS = ("Level", "Weight", "Height")
_SITE_CLASSES = ("A", "B", "C", "D", "E", "F")


def _optional(field: FloatField) -> float | None:
    value = field.value()
    return value if value > 0.0 else None


def _cell(table: QTableWidget, row: int, col: int) -> str:
    item = table.item(row, col)
    return item.text().strip() if item is not None else ""


def _number(text: str) -> float:
    try:
        return float(text.replace(",", "."))
    except ValueError as exc:
        raise ValueError(tr("Not a number: {text}").format(text=text)) from exc


class IsolationSystemDialog(FittedDialog):
    """Edits the isolation system of the design settings and runs Section 17.5."""

    def __init__(self, project: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Isolation System (ASCE 7-16 Chapter 17)"))
        self.resize(1000, 680)
        self._project = project
        self._design: DesignSettings = project.design or DesignSettings()
        units = project.meta.units
        self._g = gravity(units)
        self._metre = 1.0 / metres_per_unit(units)
        labels = labels_for(units)
        self._force, self._length = labels.force, labels.length
        self._report: IsolationReport | None = None

        root = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Equivalent lateral force procedure of Section 17.5 with the upper and the "
                "lower bound properties of the isolators: DM, DTM, Vb, Vs with its limits and "
                "the forces over the height, and the conditions of 17.4.1."
            )
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self._build_system()
        self._build_results()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self._load(self._design.isolation)
        self.check()

    # ── system ──────────────────────────────────────────────────────
    def _build_system(self) -> None:
        page = QWidget()
        layout = QHBoxLayout(page)
        big = 1e12
        force, length = self._force, self._length

        def field(suffix: str = "") -> FloatField:
            return number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=suffix)

        form = QFormLayout()
        self.weight = field(force)
        self.weight_above = field(force)
        self.sms = field("g")
        self.sm1 = field("g")
        self.s1 = field("g")
        self.tl = field("s")
        self.site_class = QComboBox()
        for c in _SITE_CLASSES:
            self.site_class.addItem(c, c)
        self.r = field()
        self.importance = field()
        self.period_fixed = field("s")
        self.plan_short = field(length)
        self.plan_long = field(length)
        self.eccentricity = field(length)
        self.distance = field(length)
        self.pt = field()
        self.wind_shear = field(force)
        self.abrupt = QCheckBox(tr("Abrupt yield or slip (exponent 1 - 3.5 βM)"))
        form.addRow(tr("W, weight above the isolators"), self.weight)
        form.addRow(tr("Ws, without the base level (0: W)"), self.weight_above)
        form.addRow("SMS", self.sms)
        form.addRow("SM1", self.sm1)
        form.addRow("S1", self.s1)
        form.addRow("TL", self.tl)
        form.addRow(tr("Site class"), self.site_class)
        form.addRow(tr("R of the structure above"), self.r)
        form.addRow("Ie", self.importance)
        form.addRow(tr("Tfb, fixed-base period"), self.period_fixed)
        form.addRow(tr("b, shortest plan dimension"), self.plan_short)
        form.addRow(tr("d, longest plan dimension"), self.plan_long)
        form.addRow(tr("e, eccentricity (0: 5 % of d)"), self.eccentricity)
        form.addRow(tr("y, to the isolator of interest (0: d/2)"), self.distance)
        form.addRow("PT", self.pt)
        form.addRow(tr("Factored wind base shear"), self.wind_shear)
        form.addRow(self.abrupt)
        self.procedure = QComboBox()
        for key, text in (
            ("ELF", "Equivalent lateral force (17.5)"),
            ("RS", "Response spectrum (17.6)"),
            ("RHA", "Response history (17.6)"),
        ):
            self.procedure.addItem(tr(text), key)
        self.irregular = QCheckBox(tr("Structure above irregular"))
        self.dynamic_vb = field(force)
        self.dynamic_vs = field(force)
        self.dynamic_dtm = field(length)
        form.addRow(tr("Procedure"), self.procedure)
        form.addRow(self.irregular)
        form.addRow(tr("Vb of the dynamic analysis (0: none)"), self.dynamic_vb)
        form.addRow(tr("Vs of the dynamic analysis, before RI (0: none)"), self.dynamic_vs)
        form.addRow(tr("DTM of the dynamic analysis (0: none)"), self.dynamic_dtm)
        left = QWidget()
        left.setLayout(form)
        layout.addWidget(left)

        right = QVBoxLayout()
        right.addWidget(QLabel(tr("Isolator types")))
        self.isolator_table = QTableWidget(0, len(_ISOLATOR_HEADERS))
        self.isolator_table.setHorizontalHeaderLabels([tr(h) for h in _ISOLATOR_HEADERS])
        right.addWidget(self.isolator_table, 1)
        row = QHBoxLayout()
        self.add_isolator = QPushButton(tr("Add Isolator Type"))
        self.add_isolator.clicked.connect(
            lambda: self._add_row(self.isolator_table, _new_isolator())
        )
        self.remove_isolator = QPushButton(tr("Remove Isolator Type"))
        self.remove_isolator.clicked.connect(lambda: self._remove_row(self.isolator_table))
        self.from_model = QPushButton(tr("Isolators From Model"))
        self.from_model.clicked.connect(self._on_from_model)
        row.addWidget(self.add_isolator)
        row.addWidget(self.remove_isolator)
        row.addWidget(self.from_model)
        row.addStretch(1)
        right.addLayout(row)
        right.addWidget(QLabel(tr("Levels above the base level")))
        self.storey_table = QTableWidget(0, len(_STOREY_HEADERS))
        self.storey_table.setHorizontalHeaderLabels([tr(h) for h in _STOREY_HEADERS])
        right.addWidget(self.storey_table, 1)
        row = QHBoxLayout()
        self.add_storey = QPushButton(tr("Add Level"))
        self.add_storey.clicked.connect(
            lambda: self._add_row(
                self.storey_table, (f"L{self.storey_table.rowCount() + 2}", "", "")
            )
        )
        self.remove_storey = QPushButton(tr("Remove Level"))
        self.remove_storey.clicked.connect(lambda: self._remove_row(self.storey_table))
        row.addWidget(self.add_storey)
        row.addWidget(self.remove_storey)
        row.addStretch(1)
        right.addLayout(row)
        self.error = QLabel()
        self.error.setStyleSheet("color: #b00020")
        self.error.setWordWrap(True)
        right.addWidget(self.error)
        layout.addLayout(right, 1)
        self.tabs.addTab(page, tr("System"))

    def _on_from_model(self) -> None:
        """Replace the isolator types with the model's bearings (λ = 1.0)."""
        isolators, notes = isolators_from_model(self._project, self.weight.value())
        if not isolators:
            self.error.setText(" ".join(tr(n) for n in notes))
            return
        self.isolator_table.setRowCount(0)
        for iso in isolators:
            self._add_row(self.isolator_table, _isolator_row(iso))
        self.error.setText(" ".join(tr(n) for n in notes))

    def _add_row(self, table: QTableWidget, values: tuple[str, ...]) -> None:
        r = table.rowCount()
        table.insertRow(r)
        for c, text in enumerate(values):
            table.setItem(r, c, table_item(text))
        table.setCurrentCell(r, 0)

    def _remove_row(self, table: QTableWidget) -> None:
        r = table.currentRow()
        if 0 <= r < table.rowCount():
            table.removeRow(r)

    def _load(self, design: IsolationDesign | None) -> None:
        m = self._metre
        if design is None:
            design = IsolationDesign(
                weight=1000.0,
                sms=1.5,
                sm1=0.9,
                r=3.0,
                period_fixed=0.5,
                plan_short=30.0 * m,
                plan_long=30.0 * m,
            )
            self._empty = True
        else:
            self._empty = False
        self.weight.setValue(design.weight)
        self.weight_above.setValue(design.weight_above or 0.0)
        self.sms.setValue(design.sms)
        self.sm1.setValue(design.sm1)
        self.s1.setValue(design.s1)
        self.tl.setValue(design.tl)
        self.site_class.setCurrentIndex(self.site_class.findData(design.site_class))
        self.r.setValue(design.r)
        self.importance.setValue(design.importance)
        self.period_fixed.setValue(design.period_fixed)
        self.plan_short.setValue(design.plan_short)
        self.plan_long.setValue(design.plan_long)
        self.eccentricity.setValue(design.eccentricity or 0.0)
        self.distance.setValue(design.distance or 0.0)
        self.pt.setValue(design.pt)
        self.wind_shear.setValue(design.wind_shear)
        self.abrupt.setChecked(design.abrupt)
        self.procedure.setCurrentIndex(self.procedure.findData(design.procedure))
        self.irregular.setChecked(design.irregular)
        self.dynamic_vb.setValue(design.dynamic_vb)
        self.dynamic_vs.setValue(design.dynamic_vs)
        self.dynamic_dtm.setValue(design.dynamic_dtm)
        self.isolator_table.setRowCount(0)
        for iso in design.isolators:
            self._add_row(self.isolator_table, _isolator_row(iso))
        self.storey_table.setRowCount(0)
        for s in design.storeys:
            self._add_row(self.storey_table, (s.name, repr(s.weight), repr(s.height)))

    def isolators(self) -> list[IsolatorType]:
        t = self.isolator_table
        out = []
        for r in range(t.rowCount()):
            values = [_number(_cell(t, r, c)) for c in range(2, 9)]
            out.append(
                IsolatorType(
                    name=_cell(t, r, 0) or f"I{r + 1}",
                    count=int(_number(_cell(t, r, 1))),
                    qd=values[0],
                    k2=values[1],
                    dy=values[2],
                    lambda_qd_max=values[3],
                    lambda_qd_min=values[4],
                    lambda_k2_max=values[5],
                    lambda_k2_min=values[6],
                )
            )
        return out

    def storeys(self) -> list[IsolationStorey]:
        t = self.storey_table
        return [
            IsolationStorey(
                name=_cell(t, r, 0) or f"L{r + 2}",
                weight=_number(_cell(t, r, 1)),
                height=_number(_cell(t, r, 2)),
            )
            for r in range(t.rowCount())
        ]

    def design(self) -> IsolationDesign:
        """The isolation system the dialog shows; raises ValueError when it is invalid."""
        return IsolationDesign(
            isolators=self.isolators(),
            weight=self.weight.value(),
            weight_above=_optional(self.weight_above),
            storeys=self.storeys(),
            sms=self.sms.value(),
            sm1=self.sm1.value(),
            s1=self.s1.value(),
            tl=self.tl.value(),
            site_class=self.site_class.currentData(),
            r=self.r.value(),
            importance=self.importance.value(),
            period_fixed=self.period_fixed.value(),
            plan_short=self.plan_short.value(),
            plan_long=self.plan_long.value(),
            eccentricity=_optional(self.eccentricity),
            distance=_optional(self.distance),
            pt=self.pt.value(),
            wind_shear=self.wind_shear.value(),
            abrupt=self.abrupt.isChecked(),
            procedure=self.procedure.currentData(),
            irregular=self.irregular.isChecked(),
            dynamic_vb=self.dynamic_vb.value(),
            dynamic_vs=self.dynamic_vs.value(),
            dynamic_dtm=self.dynamic_dtm.value(),
        )

    def settings(self) -> DesignSettings:
        """The project's design settings with the dialog's isolation system (unchanged
        when the dialog holds an invalid one, or none and the project had none)."""
        try:
            design = self.design()
        except ValueError:
            return self._design
        if not design.isolators:
            return self._design.model_copy(update={"isolation": None})
        return self._design.model_copy(update={"isolation": design})

    def report(self) -> IsolationReport | None:
        return self._report

    # ── results ─────────────────────────────────────────────────────
    def _build_results(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        top = QHBoxLayout()
        run = QPushButton(tr("Check"))
        run.clicked.connect(self.check)
        top.addWidget(run)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        top.addWidget(self.summary, 1)
        layout.addLayout(top)
        self.detail = QTextBrowser()
        layout.addWidget(self.detail, 1)
        self.tabs.addTab(page, tr("Results"))

    def check(self) -> None:
        """Run Section 17.5 on the system the dialog holds now."""
        self._report = None
        self.detail.clear()
        try:
            design = self.design()
            if not design.isolators:
                self.error.setText("")
                self.summary.setText(tr("No isolator type defined: add one on the System tab."))
                return
            self._report = isolation_elf(design, self._g, self._metre)
        except ValueError as exc:
            message = str(exc).splitlines()[-1]
            self.error.setText(tr("Not kept: {error}").format(error=message))
            self.summary.setText(message)
            return
        self.error.setText("")
        report = self._report
        f, length = self._force, self._length
        self.summary.setText(
            tr("DM {dm} {length}, DTM {dtm} {length}, Vb {vb} {force}, Vs {vs} {force}.").format(
                dm=format_number(report.governing("dm")),
                dtm=format_number(report.governing("dtm")),
                vb=format_number(report.governing("vb")),
                vs=format_number(report.governing("vs")),
                length=length,
                force=f,
            )
        )
        self.detail.setHtml(self._html(report))

    def _dynamic_html(self, report: IsolationReport) -> str:
        f, length = self._force, self._length
        u, lo = report.dynamic
        rows = [
            (f"DM0 [{length}]", u.dm0, lo.dm0, "17.6-1"),
            (f"{tr('Minimum DTM')} [{length}]", u.dtm_min, lo.dtm_min, "17.6.4.1"),
            (f"{tr('Minimum Vb below the isolators')} [{f}]", u.vb_min, lo.vb_min, "17.6.4.1"),
            (f"{tr('Minimum Vs above')} [{f}]", u.vs_min, lo.vs_min, "17.6.4.2"),
            (tr("Scale factor on Vb"), u.vb_scale, lo.vb_scale, "17.6.4.3"),
            (tr("Scale factor on Vs"), u.vs_scale, lo.vs_scale, "17.6.4.3"),
            (tr("Drift limit / hsx"), u.drift_limit, lo.drift_limit, "17.6.4.4"),
            (tr("P-delta past drift ratio"), u.pdelta_drift, lo.pdelta_drift, "17.6.4.4"),
        ]
        out = [
            f"<p><b>{tr('Minimums of a dynamic analysis (17.6.4)')}</b></p>",
            "<table border='1' cellspacing='0' cellpadding='3'>",
        ]
        for name, a, b, eq in rows:
            out.append(
                f"<tr><td>{name}</td><td>{_optional_number(a)}</td>"
                f"<td>{_optional_number(b)}</td><td>{eq}</td></tr>"
            )
        out.append("</table>")
        if u.dtm_ok is not None:
            ok = bool(u.dtm_ok and lo.dtm_ok)
            out.append(f"<p>DTM: {'✓' if ok else '✗'}</p>")
        return "".join(out)

    def _html(self, report: IsolationReport) -> str:
        f, length = self._force, self._length
        u, lo = report.upper, report.lower
        rows = [
            (f"kM [{f}/{length}]", u.km, lo.km, "17.2-3"),
            ("βM", u.beta, lo.beta, "17.2-4"),
            ("BM", u.bm, lo.bm, tr("Table 17.5-1")),
            ("TM [s]", u.tm, lo.tm, "17.5-2"),
            (f"DM [{length}]", u.dm, lo.dm, "17.5-1"),
            (f"DTM [{length}]", u.dtm, lo.dtm, "17.5-3"),
            (f"Vb [{f}]", u.vb, lo.vb, "17.5-5"),
            (f"Vst [{f}]", u.vst, lo.vst, "17.5-7"),
            (f"Vs = Vst / RI [{f}]", u.vs_eq, lo.vs_eq, "17.5-6"),
            (f"Vs [{f}]", u.vs, lo.vs, "17.5.4.3"),
            (f"F1 [{f}]", u.f1, lo.f1, "17.5-8"),
            ("k", u.k_exponent, lo.k_exponent, "17.5-11"),
        ]
        out = [
            f"<p>RI = {format_number(report.ri)}</p>",
            "<table border='1' cellspacing='0' cellpadding='3'>",
            f"<tr><th></th><th>{tr('Upper bound')}</th><th>{tr('Lower bound')}</th>"
            f"<th>{tr('Equation')}</th></tr>",
        ]
        for name, a, b, eq in rows:
            out.append(
                f"<tr><td>{name}</td><td>{format_number(a)}</td><td>{format_number(b)}</td>"
                f"<td>{eq}</td></tr>"
            )
        out.append("</table>")
        out.append(
            f"<p><b>{tr('Limits on Vs')}</b></p><table border='1' cellspacing='0' cellpadding='3'>"
        )
        for key in u.limits:
            out.append(
                f"<tr><td>{tr(key)}</td><td>{format_number(u.limits[key])}</td>"
                f"<td>{format_number(lo.limits[key])}</td></tr>"
            )
        out.append("</table>")
        if u.forces:
            out.append(
                f"<p><b>{tr('Forces over the height')} [{f}]</b></p>"
                "<table border='1' cellspacing='0' cellpadding='3'>"
                f"<tr><th>{tr('Level')}</th><th>{tr('Upper bound')}</th>"
                f"<th>{tr('Lower bound')}</th></tr>"
            )
            for fu, fl in zip(u.forces, lo.forces, strict=True):
                out.append(
                    f"<tr><td>{fu.name}</td><td>{format_number(fu.force)}</td>"
                    f"<td>{format_number(fl.force)}</td></tr>"
                )
            out.append("</table>")
        if report.dynamic:
            out.append(self._dynamic_html(report))
        out.append(
            f"<p><b>{tr('Equivalent lateral force procedure permitted (17.4.1)')}</b></p><ul>"
        )
        for c in report.elf:
            mark = "✓" if c.ok else "✗"
            out.append(f"<li>{tr(c.item)}: {c.value} — {mark}</li>")
        out.append("</ul>")
        out.extend(f"<p>{tr(n)}</p>" for n in report.notes)
        return "".join(out)


def _optional_number(value: float | None) -> str:
    return "—" if value is None else format_number(value)


def _isolator_row(iso: IsolatorType) -> tuple[str, ...]:
    values = (
        iso.qd,
        iso.k2,
        iso.dy,
        iso.lambda_qd_max,
        iso.lambda_qd_min,
        iso.lambda_k2_max,
        iso.lambda_k2_min,
    )
    return (iso.name, str(iso.count), *(repr(v) for v in values))


def _new_isolator() -> tuple[str, ...]:
    return ("LRB", "1", "", "", "0", "1.0", "1.0", "1.0", "1.0")
