"""Design → Live Load Reduction: code, live cases and the factor of every beam and column.

The areas and factors come from :mod:`services.live_load_reduction` and need no
results. The tributary area, ``KLL`` and the factor of a row can be typed (they are
kept per element, ``LiveLoadReduction.overrides``); an emptied cell goes back to what
the model gives. OK hands the settings back; the controller stores them in one undo step.
"""

from __future__ import annotations

from functools import partial
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.analysis import StaticCase
from opensees_studio.core.design.live_load_model import (
    LIVE_LOAD_CODES,
    OCCUPANCIES,
    LiveLoadReduction,
    LiveReductionOverride,
    ReducibleLiveCase,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.labels import label_maps
from opensees_studio.core.number_format import with_copy_text
from opensees_studio.core.units import labels_for
from opensees_studio.services.design_i18n import translate_design
from opensees_studio.services.live_load_reduction import (
    ReductionReport,
    guessed_live_cases,
    live_load_reductions,
)
from opensees_studio.services.report_live_load import reduction_row
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea
from opensees_studio.views.table_copy import table_item

#: Column of the members table → the override it types.
_TYPED = {3: "area", 4: "k", 7: "factor"}


class LiveLoadReductionDialog(FittedDialog):
    """Which live cases are reduced, by which code, and by how much in each member."""

    def __init__(self, project: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Live Load Reduction"))
        self.setProperty(TOPIC_PROPERTY, "design.live_load_reduction")
        self._project = project
        self._design = project.design or DesignSettings()
        saved = self._design.live_load_reduction
        chosen = saved or LiveLoadReduction(cases=guessed_live_cases(project))
        self._overrides = {o.element_id: o for o in chosen.overrides}
        self._names = label_maps(project)[1]
        self._report = ReductionReport()
        self._filling = False
        units = labels_for(project.meta.units)

        root = QVBoxLayout(self)
        intro = QLabel(
            tr(
                "Each beam and column is designed with the live load times its own factor, from "
                "the floor area it supports. The analysis, slabs, deflections, reactions and "
                "foundations keep the full live load."
            )
        )
        intro.setWordWrap(True)
        root.addWidget(intro)
        self.enabled_box = QCheckBox(tr("Reduce the live load in the design of members"))
        self.enabled_box.setChecked(True)
        self.enabled_box.toggled.connect(self.update_table)
        root.addWidget(self.enabled_box)
        form = QFormLayout()
        self.code = QComboBox()
        for key, label in LIVE_LOAD_CODES.items():
            self.code.addItem(label, key)
        self.code.setCurrentIndex(max(0, self.code.findData(chosen.code)))
        self.code.currentIndexChanged.connect(self.update_table)
        form.addRow(tr("Code:"), self.code)
        self.dead = FloatField()
        self.dead.setRange(0.0, 1e15)
        self.dead.setValue(chosen.dead_load)
        self.dead.setToolTip(
            tr("Dead load per floor area, for the limit R = 23.1 (1 + CM/CV) of RNC-07 Art. 12.")
        )
        self.dead.valueChanged.connect(self.update_table)
        form.addRow(f"{tr('Dead load per area')} [{units.stress}]", self.dead)
        root.addLayout(form)

        self.cases = QTableWidget(0, 2)
        self.cases.setHorizontalHeaderLabels([tr("Live case"), tr("Occupancy")])
        self.cases.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.cases.verticalHeader().setVisible(False)
        self.cases.setMaximumHeight(150)
        used = {c.case_id: c.occupancy for c in chosen.cases}
        self._case_ids: list[int] = []
        for case in project.analyses:
            if not isinstance(case, StaticCase):
                continue
            row = self.cases.rowCount()
            self.cases.insertRow(row)
            self._case_ids.append(case.id)
            item = QTableWidgetItem(case.name or f"#{case.id}")
            item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            item.setCheckState(
                Qt.CheckState.Checked if case.id in used else Qt.CheckState.Unchecked
            )
            self.cases.setItem(row, 0, item)
            box = QComboBox()
            for key, label in OCCUPANCIES.items():
                box.addItem(tr(label), key)
            box.setCurrentIndex(box.findData(used.get(case.id, "general")))
            box.currentIndexChanged.connect(self.update_table)
            self.cases.setCellWidget(row, 1, box)
        self.cases.itemChanged.connect(self.update_table)
        root.addWidget(self.cases)

        hint = QLabel(
            tr("AT, KLL and the factor can be typed; empty a cell to go back to the model's value.")
        )
        hint.setWordWrap(True)
        root.addWidget(hint)
        headers = [
            tr("Members"),
            tr("Live case"),
            tr("Type"),
            f"AT [{units.length}²]",
            "KLL",
            tr("Supported floors"),
            f"{tr('Live load')} [{units.stress}]",
            tr("Factor"),
            tr("Clause"),
        ]
        self.table = QTableWidget(0, len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.itemChanged.connect(self._on_typed)
        root.addWidget(self.table, 1)
        self.message = MessageArea()
        root.addWidget(self.message)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.resize(860, 680)
        self.update_table()

    # ── settings ──
    def reduction_settings(self) -> LiveLoadReduction | None:
        """What the dialog holds; None when nothing is reduced."""
        cases = []
        for row, case_id in enumerate(self._case_ids):
            item, box = self.cases.item(row, 0), self.cases.cellWidget(row, 1)
            if item is None or item.checkState() != Qt.CheckState.Checked:
                continue
            assert isinstance(box, QComboBox)
            cases.append(ReducibleLiveCase(case_id=case_id, occupancy=box.currentData()))
        if not cases or not self.enabled_box.isChecked():
            return None
        return LiveLoadReduction(
            code=self.code.currentData(),
            cases=cases,
            dead_load=self.dead.value(),
            overrides=[self._overrides[k] for k in sorted(self._overrides)],
        )

    def settings(self) -> DesignSettings:
        """The project's design settings with what the dialog holds."""
        return self._design.model_copy(update={"live_load_reduction": self.reduction_settings()})

    def report(self) -> ReductionReport:
        return self._report

    # ── the table ──
    def update_table(self, *_args: object) -> None:
        """Work the factors out again for what the dialog holds now."""
        if self._filling or not hasattr(self, "message"):
            return
        self.dead.setEnabled(self.code.currentData() == "RNC-07")
        chosen = self.reduction_settings()
        self._report = live_load_reductions(self._project, chosen) if chosen else ReductionReport()
        self._filling = True
        try:
            self.table.setRowCount(len(self._report.members))
            for r, member in enumerate(self._report.members):
                override = self._overrides.get(member.element_ids[0])
                cells = with_copy_text(partial(reduction_row, member, self._names))
                for c, text in enumerate(cells):
                    item = table_item(tr(text) if c in (2, 8) else text)
                    if c not in _TYPED:
                        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    elif override is not None and getattr(override, _TYPED[c]) is not None:
                        font = QFont()
                        font.setBold(True)
                        item.setFont(font)
                    self.table.setItem(r, c, item)
            self.table.resizeColumnsToContents()
        finally:
            self._filling = False
        notes = [translate_design(n, current_language()) for n in self._report.notes]
        if chosen is not None and not self._report.members:
            notes.insert(0, tr("No beam or column supports a floor load of these cases."))
        self.message.show_message("\n".join(notes), "warning" if notes else "info")

    def _on_typed(self, item: QTableWidgetItem) -> None:
        """A cell was typed: keep it for every element of its row."""
        name = _TYPED.get(item.column())
        if self._filling or name is None:
            return
        text = item.text().strip().replace(",", ".")
        try:
            value = float(text) if text else None
            for eid in self._report.members[item.row()].element_ids:
                old = self._overrides.get(eid) or LiveReductionOverride(element_id=eid)
                new = LiveReductionOverride.model_validate({**old.model_dump(), name: value})
                if new == LiveReductionOverride(element_id=eid):
                    self._overrides.pop(eid, None)
                else:
                    self._overrides[eid] = new
        except ValueError:
            self.update_table()
            self.message.show_message(
                tr("Type a positive number; the factor is at most 1."), "error"
            )
            return
        self.update_table()


__all__ = ["LiveLoadReductionDialog"]
