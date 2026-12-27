"""Design → Damped Structure (ASCE 7-16 Section 18.7.2, structures with damping systems).

The System tab holds the levels (weight, height, optional fundamental mode
shape), the spectral parameters, R, Cd, Ω0, the fundamental period and the
damping of the fundamental and residual modes; the Results tab runs
:func:`opensees_studio.core.design.asce7_dampers.damped_elf`. Forces and lengths
are in the project's units.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.design.asce7_dampers import DampedReport, damped_elf
from opensees_studio.core.design.damper_model import DampedLevel, DampedStructure
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import gravity, labels_for, metres_per_unit
from opensees_studio.views.dialogs.parametric_wizard import number_field
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

_LEVEL_HEADERS = (
    "Level",
    "Weight",
    "Height",
    "φ1 (blank: h/hn)",
    "Dampers",
    "C",
    "α",
    "Angle [°]",
)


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


class DampedStructureDialog(FittedDialog):
    """Edits the damped structure of the design settings and runs Section 18.7.2."""

    def __init__(self, project: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Damped Structure (ASCE 7-16 Chapter 18)"))
        self.resize(1000, 680)
        self._project = project
        self._design: DesignSettings = project.design or DesignSettings()
        units = project.meta.units
        self._g = gravity(units)
        self._metre = 1.0 / metres_per_unit(units)
        labels = labels_for(units)
        self._force, self._length = labels.force, labels.length
        self._report: DampedReport | None = None

        root = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Equivalent lateral force procedure of Section 18.7.2 for one direction of a "
                "structure with a damping system: the fundamental and the residual mode, their "
                "effective damping, the base shear with its minimum, and the deflections, "
                "drifts and velocities at the design earthquake and the MCER."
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
        self._load(self._design.damped)
        self.check()

    # ── system ──────────────────────────────────────────────────────
    def _build_system(self) -> None:
        page = QWidget()
        layout = QHBoxLayout(page)
        big = 1e12
        force = self._force

        def field(suffix: str = "") -> FloatField:
            return number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=suffix)

        form = QFormLayout()
        self.sds = field("g")
        self.sd1 = field("g")
        self.sms = field("g")
        self.sm1 = field("g")
        self.s1 = field("g")
        self.tl = field("s")
        self.r = field()
        self.cd = field()
        self.omega0 = field()
        self.importance = field()
        self.period = field("s")
        self.beta_i = field()
        self.beta_v1 = field()
        self.beta_vr = field()
        self.mu_d = field()
        self.mu_m = field()
        self.elf_period = field("s")
        self.base_shear = field(force)
        self.drift_limit = field()
        form.addRow("SDS", self.sds)
        form.addRow("SD1", self.sd1)
        form.addRow("SMS", self.sms)
        form.addRow("SM1", self.sm1)
        form.addRow("S1", self.s1)
        form.addRow("TL", self.tl)
        form.addRow(tr("R of the seismic force-resisting system"), self.r)
        form.addRow("Cd", self.cd)
        form.addRow("Ω0", self.omega0)
        form.addRow("Ie", self.importance)
        form.addRow(tr("T1, fundamental period"), self.period)
        form.addRow(tr("βI, inherent damping"), self.beta_i)
        form.addRow(tr("βV1 of the fundamental mode (0: from the dampers)"), self.beta_v1)
        form.addRow(tr("βVR of the residual mode (0: from the dampers, else βV1)"), self.beta_vr)
        form.addRow(tr("μD, effective ductility demand"), self.mu_d)
        form.addRow(tr("μM at the MCER (0: Eq. 18.7-53)"), self.mu_m)
        form.addRow(tr("Period for V of 12.8, at most Cu Ta (0: T1)"), self.elf_period)
        form.addRow(tr("V of Section 12.8 (0: Cs W)"), self.base_shear)
        form.addRow(tr("Allowable storey drift ratio"), self.drift_limit)
        left = QWidget()
        left.setLayout(form)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(left)
        layout.addWidget(scroll)

        right = QVBoxLayout()
        right.addWidget(QLabel(tr("Levels above the base")))
        self.level_table = QTableWidget(0, len(_LEVEL_HEADERS))
        self.level_table.setHorizontalHeaderLabels([tr(h) for h in _LEVEL_HEADERS])
        right.addWidget(self.level_table, 1)
        row = QHBoxLayout()
        self.add_level = QPushButton(tr("Add Level"))
        self.add_level.clicked.connect(
            lambda: self._add_row(
                (f"L{self.level_table.rowCount() + 2}", "", "", "", "0", "0", "1.0", "0")
            )
        )
        self.remove_level = QPushButton(tr("Remove Level"))
        self.remove_level.clicked.connect(self._remove_row)
        row.addWidget(self.add_level)
        row.addWidget(self.remove_level)
        row.addStretch(1)
        right.addLayout(row)
        self.error = QLabel()
        self.error.setStyleSheet("color: #b00020")
        self.error.setWordWrap(True)
        right.addWidget(self.error)
        layout.addLayout(right, 1)
        self.tabs.addTab(page, tr("System"))

    def _add_row(self, values: tuple[str, ...]) -> None:
        t = self.level_table
        r = t.rowCount()
        t.insertRow(r)
        for c, text in enumerate(values):
            t.setItem(r, c, table_item(text))
        t.setCurrentCell(r, 0)

    def _remove_row(self) -> None:
        t = self.level_table
        r = t.currentRow()
        if 0 <= r < t.rowCount():
            t.removeRow(r)

    def _load(self, design: DampedStructure | None) -> None:
        if design is None:
            design = DampedStructure(
                sds=1.0, sd1=0.6, sms=1.5, sm1=0.9, r=8.0, cd=5.5, omega0=3.0,
                period=1.0, beta_v1=0.20,
            )  # fmt: skip
        self.sds.setValue(design.sds)
        self.sd1.setValue(design.sd1)
        self.sms.setValue(design.sms)
        self.sm1.setValue(design.sm1)
        self.s1.setValue(design.s1)
        self.tl.setValue(design.tl)
        self.r.setValue(design.r)
        self.cd.setValue(design.cd)
        self.omega0.setValue(design.omega0)
        self.importance.setValue(design.importance)
        self.period.setValue(design.period)
        self.beta_i.setValue(design.beta_i)
        self.beta_v1.setValue(design.beta_v1 or 0.0)
        self.beta_vr.setValue(design.beta_vr or 0.0)
        self.mu_d.setValue(design.mu_d)
        self.mu_m.setValue(design.mu_m or 0.0)
        self.elf_period.setValue(design.elf_period or 0.0)
        self.base_shear.setValue(design.base_shear)
        self.drift_limit.setValue(design.drift_limit)
        self.level_table.setRowCount(0)
        for lv in design.levels:
            shape = "" if lv.shape is None else repr(lv.shape)
            self._add_row(
                (
                    lv.name,
                    repr(lv.weight),
                    repr(lv.height),
                    shape,
                    str(lv.damper_count),
                    repr(lv.damper_c),
                    repr(lv.damper_alpha),
                    repr(lv.damper_angle),
                )
            )

    def levels(self) -> list[DampedLevel]:
        t = self.level_table
        out = []
        for r in range(t.rowCount()):
            shape = _cell(t, r, 3)

            def number(col: int, default: float, row: int = r) -> float:
                text = _cell(t, row, col)
                return _number(text) if text else default

            out.append(
                DampedLevel(
                    name=_cell(t, r, 0) or f"L{r + 2}",
                    weight=_number(_cell(t, r, 1)),
                    height=_number(_cell(t, r, 2)),
                    shape=_number(shape) if shape else None,
                    damper_count=int(number(4, 0.0)),
                    damper_c=number(5, 0.0),
                    damper_alpha=number(6, 1.0),
                    damper_angle=number(7, 0.0),
                )
            )
        return out

    def design(self) -> DampedStructure:
        """The structure the dialog shows; raises ValueError when it is invalid."""
        return DampedStructure(
            levels=self.levels(),
            sds=self.sds.value(),
            sd1=self.sd1.value(),
            sms=self.sms.value(),
            sm1=self.sm1.value(),
            s1=self.s1.value(),
            tl=self.tl.value(),
            r=self.r.value(),
            cd=self.cd.value(),
            omega0=self.omega0.value(),
            importance=self.importance.value(),
            period=self.period.value(),
            beta_i=self.beta_i.value(),
            beta_v1=_optional(self.beta_v1),
            beta_vr=_optional(self.beta_vr),
            mu_d=max(self.mu_d.value(), 1.0),
            mu_m=_optional(self.mu_m),
            elf_period=_optional(self.elf_period),
            base_shear=self.base_shear.value(),
            drift_limit=self.drift_limit.value(),
        )

    def settings(self) -> DesignSettings:
        """The project's design settings with the dialog's structure (unchanged when the
        dialog holds an invalid one; none when it has no level)."""
        try:
            design = self.design()
        except ValueError:
            return self._design
        if not design.levels:
            return self._design.model_copy(update={"damped": None})
        return self._design.model_copy(update={"damped": design})

    def report(self) -> DampedReport | None:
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
        """Run Section 18.7.2 on the structure the dialog holds now."""
        self._report = None
        self.detail.clear()
        try:
            design = self.design()
            if not design.levels:
                self.error.setText("")
                self.summary.setText(tr("No level defined: add one on the System tab."))
                return
            self._report = damped_elf(design, self._g)
        except ValueError as exc:
            message = str(exc).splitlines()[-1]
            self.error.setText(tr("Not kept: {error}").format(error=message))
            self.summary.setText(message)
            return
        self.error.setText("")
        r = self._report
        self.summary.setText(
            tr("V {v} {force} (minimum {vmin}), D1D {d1d} {length}, drift {drift} %.").format(
                v=format_number(r.v_design),
                vmin=format_number(r.v_min),
                d1d=format_number(r.d1d),
                drift=format_number(100.0 * r.max_drift_ratio),
                force=self._force,
                length=self._length,
            )
        )
        self.detail.setHtml(self._html(r))

    def _html(self, r: DampedReport) -> str:
        f, length = self._force, self._length
        m = r.modes
        rows = [
            (f"W1 [{f}]", m.w1, "18.7-2b"),
            ("Γ1", m.gamma1, "18.7-3"),
            (f"WR [{f}]", m.wr, "18.7-29"),
            ("ΓR", m.gammar, "18.7-30"),
            ("TR [s]", m.tr, "18.7-31"),
            ("TS [s]", r.ts, ""),
            ("βV1", r.beta_v1, "18.7-50"),
            ("βVR", r.beta_vr, "18.7-50"),
            ("qH", r.qh, "18.7-49"),
            ("μD", r.mu_d, "18.7.3.3"),
            ("μmax", r.mu_max, "18.7.3.4"),
            ("T1D [s]", r.t1d, "18.7-25"),
            ("βHD", r.beta_hd, "18.7-48"),
            ("β1D", r.beta_1d, "18.7-45"),
            ("B1D", r.b1d, tr("Table 18.7-1")),
            ("βR", r.beta_r, "18.7-47"),
            ("BR", r.br, tr("Table 18.7-1")),
            ("B1E", r.b1e, tr("Table 18.7-1")),
            ("Cs1", r.cs1, "18.7-23, 18.7-24"),
            ("CSR", r.csr, "18.7-32"),
            (f"V1 [{f}]", r.v1, "18.7-19"),
            (f"VR [{f}]", r.vr, "18.7-27"),
            (f"V [{f}]", r.v, "18.7-18"),
            (f"V {tr('of 12.8')} [{f}]", r.v_elf, "12.8-1"),
            (f"Vmin [{f}]", r.v_min, "18.2-1, 18.2-2"),
            (f"{tr('Design base shear')} [{f}]", r.v_design, "18.7-18"),
            (f"D1D [{length}]", r.d1d, "18.7-37"),
            (f"DRD [{length}]", r.drd, "18.7-38"),
            (f"DY [{length}]", r.dy, "18.7-54"),
            ("μM", r.mu_m, "18.7-53"),
            ("T1M [s]", r.t1m, "18.7-26"),
            ("β1M", r.beta_1m, "18.7-46"),
            ("B1M", r.b1m, tr("Table 18.7-1")),
            (f"D1M [{length}]", r.d1m, "18.7-43"),
            (f"DRM [{length}]", r.drm, "18.7-44"),
        ]
        out = ["<table border='1' cellspacing='0' cellpadding='3'>"]
        for name, value, eq in rows:
            out.append(f"<tr><td>{name}</td><td>{format_number(value)}</td><td>{eq}</td></tr>")
        out.append("</table>")
        heads = (
            tr("Level"),
            f"F1 [{f}]",
            f"FR [{f}]",
            f"{tr('Shear')} [{f}]",
            f"δD [{length}]",
            f"ΔD [{length}]",
            "ΔD / h [%]",
            f"∇D [{length}/s]",
            f"δM [{length}]",
            f"ΔM [{length}]",
            f"∇M [{length}/s]",
        )
        out.append(
            f"<p><b>{tr('Levels, bottom up')}</b></p>"
            "<table border='1' cellspacing='0' cellpadding='3'><tr>"
            + "".join(f"<th>{h}</th>" for h in heads)
            + "</tr>"
        )
        for lv in r.levels:
            values = (
                lv.f1,
                lv.fr,
                lv.shear,
                lv.deflection,
                lv.drift,
                100.0 * lv.drift_ratio,
                lv.velocity,
                lv.deflection_m,
                lv.drift_m,
                lv.velocity_m,
            )
            out.append(
                f"<tr><td>{lv.name}</td>"
                + "".join(f"<td>{format_number(v)}</td>" for v in values)
                + "</tr>"
            )
        out.append("</table>")
        out.append(self._devices_html(r))
        out.extend(f"<p>{tr(n)}</p>" for n in r.notes)
        return "".join(out)

    def _devices_html(self, r: DampedReport) -> str:
        f, length = self._force, self._length
        out = [
            f"<p><b>{tr('Force coefficients (Tables 18.7-2 and 18.7-3)')}</b></p>"
            "<table border='1' cellspacing='0' cellpadding='3'>"
            "<tr><th></th><th>CmFD</th><th>CmFV</th></tr>"
        ]
        for key, (cfd, cfv) in r.coefficients.items():
            label = {"1D": "1, D", "RD": "R, D", "1M": "1, MCER", "RM": "R, MCER"}[key]
            out.append(
                f"<tr><td>m = {label}</td><td>{format_number(cfd)}</td>"
                f"<td>{format_number(cfv)}</td></tr>"
            )
        out.append("</table>")
        if not r.devices:
            return "".join(out)
        heads = (
            tr("Storey below"),
            tr("Dampers"),
            f"{tr('Axial drift')} D [{length}]",
            f"{tr('Axial velocity')} D [{length}/s]",
            f"{tr('Force')} D [{f}]",
            f"{tr('Axial drift')} MCER [{length}]",
            f"{tr('Axial velocity')} MCER [{length}/s]",
            f"{tr('Force')} MCER [{f}]",
        )
        out.append(
            f"<p><b>{tr('One damper of each storey')}</b></p>"
            "<table border='1' cellspacing='0' cellpadding='3'><tr>"
            + "".join(f"<th>{h}</th>" for h in heads)
            + "</tr>"
        )
        for d in r.devices:
            values = (d.drift_d, d.velocity_d, d.force_d, d.drift_m, d.velocity_m, d.force_m)
            out.append(
                f"<tr><td>{d.name}</td><td>{d.count}</td>"
                + "".join(f"<td>{format_number(v)}</td>" for v in values)
                + "</tr>"
            )
        out.append("</table>")
        return "".join(out)
