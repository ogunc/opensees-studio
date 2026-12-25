"""Design → Storey Seismic Checks: the settings of the per-storey checks, and the checks.

The settings (code, Cd or Q, category, β, the eccentricity of the ±e cases,
which cases are the ELF, spectral and gravity ones, ρ) are stored in
``DesignSettings.storey_checks`` on OK. Check runs :mod:`services.storey_checks`
on the session's results with the settings as typed, and shows the same tables
as the Results panel's Seismic checks tab.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import Project
from opensees_studio.core.analysis import ResponseSpectrumCase, ScaleKey, StaticCase
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.storey_checks_model import (
    STOREY_CHECK_CODES,
    GravityTerm,
    StoreyCheckSettings,
)
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.services.result_tables import ResultTable
from opensees_studio.services.storey_checks import (
    check_settings,
    check_tables,
    gravity_terms,
    scale_factor_updates,
    storey_checks,
)
from opensees_studio.views.docks.results_panel import ResultTableModel
from opensees_studio.views.docks.storey_checks_view import StoreyChecksView
from opensees_studio.views.float_field import FloatField, format_float
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea

_FIND = "(find by name)"


def _field(value: float, lo: float, hi: float) -> FloatField:
    field = FloatField()
    field.setRange(lo, hi)
    field.setValue(value)
    return field


class StoreyChecksDialog(FittedDialog):
    """Settings of the storey seismic checks, with a preview of the checks."""

    def __init__(
        self,
        project: Project,
        results: Mapping[int, Any],
        apply_scales: Callable[[dict[ScaleKey, float]], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._results = results
        self._apply_scales = apply_scales
        self.setWindowTitle("Storey Seismic Checks")
        self.setProperty(TOPIC_PROPERTY, "design.storey_checks")
        settings = check_settings(project)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Spectrum scaling, irregularities, stability θ, torsional amplification Ax "
                "and redundancy ρ of every storey, from the results of the ELF and "
                "response spectrum cases."
            )
        )
        form = QFormLayout()
        self.code = QComboBox()
        for key, label in STOREY_CHECK_CODES.items():
            self.code.addItem(label, key)
        self.code.setCurrentIndex(max(0, self.code.findData(settings.code)))
        self.code.currentIndexChanged.connect(self._on_code)
        form.addRow("Code:", self.code)
        self.cd = _field(settings.cd, 0.5, 20.0)
        form.addRow("Cd:", self.cd)
        self.q = _field(settings.q, 1.0, 6.0)
        form.addRow("Q (RNC-07):", self.q)
        self.category = QComboBox()
        for letter in ("A", "B", "C", "D", "E", "F"):
            self.category.addItem(letter, letter)
        self.category.setCurrentIndex(max(0, self.category.findData(settings.category)))
        form.addRow("Seismic design category:", self.category)
        self.beta = _field(settings.beta, 0.01, 1.0)
        self.beta.setToolTip("Storey shear demand over capacity in θmax = 0.5 / (β Cd).")
        form.addRow("β:", self.beta)
        self.eccentricity = _field(settings.ratio, 0.0, 0.5)
        self.eccentricity.setToolTip(
            "Accidental eccentricity of the ±e cases, fraction of the floor."
        )
        form.addRow("Accidental eccentricity:", self.eccentricity)
        static = [c.name for c in project.analyses if isinstance(c, StaticCase) and c.name]
        spectral = [
            c.name for c in project.analyses if isinstance(c, ResponseSpectrumCase) and c.name
        ]
        self.elf_x = self._choice(static, settings.elf_x)
        form.addRow("ELF case X:", self.elf_x)
        self.elf_y = self._choice(static, settings.elf_y)
        form.addRow("ELF case Y:", self.elf_y)
        self.spectrum_x = self._choice(spectral, settings.spectrum_x)
        form.addRow("Spectrum case X:", self.spectrum_x)
        self.spectrum_y = self._choice(spectral, settings.spectrum_y)
        form.addRow("Spectrum case Y:", self.spectrum_y)
        self.redundancy = QComboBox()
        for key, label in (
            ("auto", "From the model (12.3.4)"),
            ("1.0", "1.0 (Table 12.3-3 shown to hold)"),
            ("1.3", "1.3"),
        ):
            self.redundancy.addItem(tr(label), key)
        self.redundancy.setCurrentIndex(max(0, self.redundancy.findData(settings.redundancy)))
        form.addRow("Redundancy ρ (ASCE 7):", self.redundancy)
        layout.addLayout(form)
        layout.addWidget(QLabel("Gravity load above each storey (P of θ):"))
        self.gravity = QTableWidget(len(static), 2)
        self.gravity.setHorizontalHeaderLabels(["Case", "Factor"])
        self.gravity.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        chosen = dict(gravity_terms(project, settings))
        for row, name in enumerate(static):
            item = QTableWidgetItem(name)
            item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            item.setCheckState(Qt.CheckState.Checked if name in chosen else Qt.CheckState.Unchecked)
            self.gravity.setItem(row, 0, item)
            self.gravity.setItem(row, 1, QTableWidgetItem(format_float(chosen.get(name, 1.0))))
        self.gravity.setMaximumHeight(140)
        layout.addWidget(self.gravity)
        check = QPushButton("Check")
        check.clicked.connect(self.run_check)
        layout.addWidget(check)
        self._holder = QVBoxLayout()
        layout.addLayout(self._holder, 1)
        self.view: StoreyChecksView | None = None
        self.message = MessageArea()
        layout.addWidget(self.message)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._on_code()

    def _choice(self, names: list[str], current: str) -> QComboBox:
        box = QComboBox()
        box.addItem(tr(_FIND), "")
        for name in names:
            box.addItem(name, name)
        if current and box.findData(current) < 0:
            box.addItem(current, current)
        box.setCurrentIndex(max(0, box.findData(current)))
        return box

    def _on_code(self) -> None:
        code = str(self.code.currentData())
        self.q.setEnabled(code == "rnc07")
        self.cd.setEnabled(code != "rnc07")
        self.beta.setEnabled(code != "rnc07")
        self.redundancy.setEnabled(code == "asce7_16")

    def _gravity_terms(self) -> list[GravityTerm]:
        terms = []
        for row in range(self.gravity.rowCount()):
            item = self.gravity.item(row, 0)
            if item is None or item.checkState() != Qt.CheckState.Checked:
                continue
            factor_item = self.gravity.item(row, 1)
            try:
                factor = float(factor_item.text()) if factor_item is not None else 1.0
            except ValueError:
                factor = 1.0
            terms.append(GravityTerm(case=item.text(), factor=max(factor, 0.0)))
        return terms

    def check_settings(self) -> StoreyCheckSettings:
        """The settings as the dialog shows them."""
        code = str(self.code.currentData())
        default = StoreyCheckSettings(code=code)  # type: ignore[arg-type]
        ratio = self.eccentricity.value()
        terms = self._gravity_terms()
        auto = [
            GravityTerm(case=name, factor=factor)
            for name, factor in gravity_terms(self._project, default)
        ]
        return StoreyCheckSettings(
            code=code,  # type: ignore[arg-type]
            cd=self.cd.value(),
            q=self.q.value(),
            category=str(self.category.currentData()),  # type: ignore[arg-type]
            beta=self.beta.value(),
            eccentricity_ratio=None if abs(ratio - default.ratio) < 1e-12 or ratio <= 0 else ratio,
            elf_x=str(self.elf_x.currentData() or ""),
            elf_y=str(self.elf_y.currentData() or ""),
            spectrum_x=str(self.spectrum_x.currentData() or ""),
            spectrum_y=str(self.spectrum_y.currentData() or ""),
            gravity=[] if terms == auto else terms,
            redundancy=str(self.redundancy.currentData()),  # type: ignore[arg-type]
        )

    def settings(self) -> DesignSettings:
        """The project's design settings with these storey check settings."""
        base = self._project.design or DesignSettings()
        return base.model_copy(update={"storey_checks": self.check_settings()})

    def run_check(self) -> list[ResultTable]:
        """Run the checks with the settings as typed and show them."""
        project = self._project.model_copy(update={"design": self.settings()})
        checks = storey_checks(project, self._results)
        if self.view is not None:
            self._holder.removeWidget(self.view)
            self.view.deleteLater()
            self.view = None
        if checks is None:
            self.message.show_message(
                "No results to check: define storeys and run the ELF cases (EQ X, EQ Y) first.",
                "error",
            )
            return []
        self.message.show_message("")
        tables = check_tables(project, checks)
        self.view = StoreyChecksView(
            tables, self._table_view, scale_factor_updates(project, checks), self._apply_scales
        )
        self._holder.addWidget(self.view, 1)
        return tables

    def _table_view(self, table: ResultTable) -> QTableView:
        view = QTableView()
        view.setModel(ResultTableModel(table))
        view.verticalHeader().setVisible(False)
        view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        return view


__all__ = ["StoreyChecksDialog"]
