"""Design → Auto Select Sections: lists, deflection limits, and the sections to apply.

The member's section is chosen from an *auto select list* (as in SAP2000): the
lightest shape of the list that passes the steel check, and the deflection
limits when there are any. Members that share a section and a list change
together. The dialog proposes with the results of the cases run in this
session and runs no analysis: the window applies what is ticked as one undo
step, and can run every case again so the next proposal sees the new forces.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.aisc import FAMILY_LABELS, families, shapes_of
from opensees_studio.core.auto_select import SectionChange, aisc_name, candidates
from opensees_studio.core.design.settings import (
    DEFLECTION_PRESETS,
    AutoSelectList,
    DeflectionLimit,
    DesignLoadSet,
    DesignSettings,
    SteelMemberDesign,
)
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.units import UnitSystem, labels_for, length_scale
from opensees_studio.services.auto_select import AutoSelectProposal, propose
from opensees_studio.services.steel_design import CheckCancelledError, load_set_label
from opensees_studio.views.design_progress import DesignProgress
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea
from opensees_studio.views.table_copy import enable_full_copy, rounded, table_item

_NONE = "(none)"
_FAIL = QColor("#f8d7da")
_PASS = QColor("#d1e7dd")
_ON_TINT = QColor("#1f2937")
_RESULT_COLUMNS = [
    "Apply",
    "Section",
    "List",
    "Members",
    "Ratio",
    "Deflection",
    "Proposed",
    "New ratio",
    "New deflection",
    "Weight",
    "Notes",
]


class AutoSelectDialog(FittedDialog):
    """Auto select lists, which section takes which list, deflection limits and the proposal."""

    def __init__(
        self, project: Any, results: dict[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._results = results
        self._base = project.design or DesignSettings()
        self._lists: list[AutoSelectList] = [
            lst.model_copy() for lst in self._base.auto_select_lists
        ]
        self._proposal: AutoSelectProposal | None = None
        self.setWindowTitle("Auto Select Sections")
        self.setProperty(TOPIC_PROPERTY, "design.auto_select")
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Each member whose section is an AISC shape can take the lightest shape of an "
                "<b>auto select list</b> that passes the steel check and the deflection limits. "
                "Members that share a section and a list change together."
            )
        )
        tabs = QTabWidget()
        tabs.addTab(self._lists_tab(), "Lists")
        tabs.addTab(self._sections_tab(), "Sections")
        tabs.addTab(self._deflection_tab(), "Deflection")
        tabs.addTab(self._proposal_tab(), "Proposal")
        layout.addWidget(tabs, 1)
        self._tabs = tabs
        self._summary = MessageArea()
        layout.addWidget(self._summary)
        self._run_after = QCheckBox("Run all cases after applying")
        self._run_after.setChecked(True)
        self._run_after.setToolTip(
            "A new section changes the forces: run the cases again and propose once more "
            "until nothing changes."
        )
        layout.addWidget(self._run_after)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self._apply = buttons.addButton("Apply", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._refresh_lists()
        if self._lists:
            self._list_view.setCurrentRow(0)

    # ── lists ───────────────────────────────────────────────────────
    def _lists_tab(self) -> QWidget:
        page = QWidget()
        row = QHBoxLayout(page)
        left = QVBoxLayout()
        left.addWidget(QLabel("Auto select lists:"))
        self._list_view = QListWidget()
        self._list_view.currentRowChanged.connect(self._show_list)
        left.addWidget(self._list_view, 1)
        for text, slot in (
            ("New List…", self._new_list),
            ("Rename…", self._rename_list),
            ("Delete List", self._delete_list),
        ):
            button = QPushButton(text)
            button.clicked.connect(slot)
            left.addWidget(button)
        row.addLayout(left, 1)

        middle = QVBoxLayout()
        self._family = QComboBox()
        for family in families():
            self._family.addItem(FAMILY_LABELS.get(family, family), family)
        self._family.currentIndexChanged.connect(self._fill_available)
        form = QFormLayout()
        form.addRow("Family:", self._family)
        middle.addLayout(form)
        self._available = QListWidget()
        self._available.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        middle.addWidget(self._available, 1)
        row.addLayout(middle, 1)

        arrows = QVBoxLayout()
        arrows.addStretch(1)
        add = QPushButton("Add →")
        add.clicked.connect(self._add_shapes)
        remove = QPushButton("← Remove")
        remove.clicked.connect(self._remove_shapes)
        arrows.addWidget(add)
        arrows.addWidget(remove)
        arrows.addStretch(1)
        row.addLayout(arrows)

        right = QVBoxLayout()
        right.addWidget(QLabel("Shapes of the list, lightest first:"))
        self._chosen = QListWidget()
        self._chosen.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        right.addWidget(self._chosen, 1)
        row.addLayout(right, 1)
        self._fill_available()
        return page

    def _fill_available(self) -> None:
        self._available.clear()
        family = self._family.currentData()
        if family is None:
            return
        for shape in shapes_of(family):
            self._available.addItem(shape.name)

    def _current_list(self) -> AutoSelectList | None:
        row = self._list_view.currentRow()
        return self._lists[row] if 0 <= row < len(self._lists) else None

    def _refresh_lists(self) -> None:
        row = self._list_view.currentRow()
        self._list_view.blockSignals(True)
        self._list_view.clear()
        for lst in self._lists:
            self._list_view.addItem(f"{lst.name} ({len(lst.shapes)})")
        self._list_view.blockSignals(False)
        if self._lists:
            self._list_view.setCurrentRow(min(max(row, 0), len(self._lists) - 1))
        self._show_list()
        self._refresh_section_choices()

    def _show_list(self, *_args: Any) -> None:
        self._chosen.clear()
        lst = self._current_list()
        if lst is None:
            return
        for shape in candidates(lst.shapes):
            self._chosen.addItem(shape.name)

    def add_list(self, name: str, shapes: list[str] | None = None) -> None:
        """Add a list called ``name`` (a test or a script fills it at once)."""
        name = name.strip()
        if not name or any(lst.name.upper() == name.upper() for lst in self._lists):
            return
        self._lists.append(AutoSelectList(name=name, shapes=list(shapes or [])))
        self._refresh_lists()
        self._list_view.setCurrentRow(len(self._lists) - 1)

    def _new_list(self) -> None:
        name, ok = QInputDialog.getText(self, tr("New List"), tr("Name of the list:"))
        if ok:
            self.add_list(name)

    def _rename_list(self) -> None:
        lst = self._current_list()
        if lst is None:
            return
        name, ok = QInputDialog.getText(self, tr("Rename"), tr("Name of the list:"), text=lst.name)
        name = name.strip()
        if (
            ok
            and name
            and not any(o is not lst and o.name.upper() == name.upper() for o in self._lists)
        ):
            old = lst.name
            lst.name = name
            self._refresh_section_choices(rename=(old, name))
            self._refresh_lists()

    def _delete_list(self) -> None:
        lst = self._current_list()
        if lst is not None:
            self._lists.remove(lst)
            self._refresh_lists()

    def _add_shapes(self) -> None:
        lst = self._current_list()
        if lst is None:
            return
        names = [item.text() for item in self._available.selectedItems()]
        lst.shapes = [*lst.shapes, *(n for n in names if n not in lst.shapes)]
        self._refresh_lists()

    def _remove_shapes(self) -> None:
        lst = self._current_list()
        if lst is None:
            return
        gone = {item.text() for item in self._chosen.selectedItems()}
        lst.shapes = [n for n in lst.shapes if aisc_name(n) not in gone]
        self._refresh_lists()

    # ── sections ────────────────────────────────────────────────────
    def _sections_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(
            QLabel(
                "The list each section's members are chosen from. A section with no list "
                "keeps its shape."
            )
        )
        members: dict[int, list[int]] = {}
        for element in self._project.elements:
            section_id = getattr(element, "section_id", None)
            if isinstance(element, FRAME_ELEMENT_CLASSES) and section_id is not None:
                members.setdefault(int(section_id), []).append(element.id)
        overrides = {m.element_id: m for m in self._base.members}
        pairs = self._base.double_angles_by_name()
        rows = [
            s
            for s in self._project.sections
            if s.id in members
            and (
                aisc_name(name := getattr(s, "name", "") or "") is not None
                or name.strip().upper() in pairs
            )
        ]
        self._section_members = {s.id: members[s.id] for s in rows}
        self._section_table = QTableWidget(len(rows), 3)
        self._section_table.setHorizontalHeaderLabels(["Section", "Members", "List"])
        self._section_combos: dict[int, QComboBox] = {}
        self._section_initial: dict[int, str] = {}
        for k, section in enumerate(rows):
            self._section_table.setItem(k, 0, QTableWidgetItem(section.name))
            self._section_table.setItem(k, 1, QTableWidgetItem(str(len(members[section.id]))))
            current = {
                (overrides.get(e) or SteelMemberDesign(element_id=e)).auto_select or ""
                for e in members[section.id]
            }
            combo = QComboBox()
            self._section_combos[section.id] = combo
            self._section_initial[section.id] = current.pop() if len(current) == 1 else ""
            self._section_table.setCellWidget(k, 2, combo)
        self._section_table.resizeColumnsToContents()
        layout.addWidget(self._section_table, 1)
        if not rows:
            layout.addWidget(QLabel("No frame member has a section named after an AISC shape."))
        return page

    def _refresh_section_choices(self, rename: tuple[str, str] | None = None) -> None:
        names = [lst.name for lst in self._lists]
        for section_id, combo in self._section_combos.items():
            chosen = combo.currentData() if combo.count() else self._section_initial[section_id]
            if rename is not None and chosen == rename[0]:
                chosen = rename[1]
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(tr(_NONE), "")
            for name in names:
                combo.addItem(name, name)
            index = combo.findData(chosen or "")
            combo.setCurrentIndex(max(index, 0))
            combo.blockSignals(False)

    def set_section_list(self, section_id: int, name: str) -> None:
        """Give every member of ``section_id`` the list ``name`` ("" for none)."""
        combo = self._section_combos[section_id]
        combo.setCurrentIndex(max(combo.findData(name), 0))

    # ── deflection ──────────────────────────────────────────────────
    def _deflection_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(
            QLabel(
                "A proposed shape must also keep each member's deflection, from the chord between "
                "its ends, within span / n + extra under the load set of each row. A cantilever "
                "is measured from its support and takes twice the allowable."
            )
        )
        form = QFormLayout()
        self._preset = QComboBox()
        self._preset.addItem(tr("Custom"), "")
        for label in DEFLECTION_PRESETS:
            self._preset.addItem(label, label)
        self._preset.setCurrentIndex(max(self._preset.findData(self._base.deflection_preset), 0))
        self._preset.activated.connect(self._on_preset)
        form.addRow("Code:", self._preset)
        layout.addLayout(form)
        units = self._project.meta.units
        self._length_label = labels_for(units).length
        self._metre = length_scale(UnitSystem.SI_M_N, units)
        self._deflection_table = QTableWidget(0, 4)
        self._deflection_table.setHorizontalHeaderLabels(
            ["Condition", "Load set", "Span / n", f"Extra [{self._length_label}]"]
        )
        layout.addWidget(self._deflection_table, 1)
        buttons = QHBoxLayout()
        add = QPushButton("Add Limit")
        add.clicked.connect(lambda: self._add_limit_row("", None, 240.0, 0.0))
        remove = QPushButton("Remove Limit")
        remove.clicked.connect(self._remove_limit_row)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        for limit in self._base.deflection_limits:
            self._add_limit_row(
                limit.label,
                DesignLoadSet(source=limit.source, ref_id=limit.ref_id),
                limit.divisor,
                limit.extra,
            )
        return page

    def _load_sets(self) -> list[DesignLoadSet]:
        cases = [
            DesignLoadSet(source="case", ref_id=c.id)
            for c in self._project.analyses
            if type(c).__name__ == "StaticCase"
        ]
        combos = [
            DesignLoadSet(source="combination", ref_id=c.id) for c in self._project.combinations
        ]
        return combos + cases

    def _add_limit_row(
        self, label: str, load_set: DesignLoadSet | None, divisor: float, extra_m: float
    ) -> None:
        row = self._deflection_table.rowCount()
        self._deflection_table.insertRow(row)
        self._deflection_table.setItem(row, 0, QTableWidgetItem(label))
        combo = QComboBox()
        sets = self._load_sets()
        if load_set is not None and load_set not in sets:
            sets.append(load_set)  # its case is gone: the choice of another is the user's
        for found in sets:
            combo.addItem(load_set_label(self._project, found), found)
        if load_set is not None:
            for k in range(combo.count()):
                if combo.itemData(k) == load_set:
                    combo.setCurrentIndex(k)
        self._deflection_table.setCellWidget(row, 1, combo)
        n = FloatField()
        n.setRange(1.0, 1e6)
        n.setValue(divisor)
        self._deflection_table.setCellWidget(row, 2, n)
        extra = FloatField()
        extra.setRange(0.0, 1e6)
        extra.setValue(extra_m * self._metre)
        extra.setProperty("stored", (extra.value(), extra_m))
        self._deflection_table.setCellWidget(row, 3, extra)

    def _remove_limit_row(self) -> None:
        row = self._deflection_table.currentRow()
        if row >= 0:
            self._deflection_table.removeRow(row)

    def _on_preset(self) -> None:
        label = self._preset.currentData()
        if not label:
            return
        self._deflection_table.setRowCount(0)
        sets = self._load_sets()
        for condition, divisor, extra in DEFLECTION_PRESETS[label]:
            self._add_limit_row(tr(condition), sets[0] if sets else None, divisor, extra)

    def set_preset(self, label: str) -> None:
        """Choose the code ``label`` of ``DEFLECTION_PRESETS`` and fill its limits."""
        self._preset.setCurrentIndex(max(self._preset.findData(label), 0))
        self._on_preset()

    def _extra(self, field: QWidget | None) -> float:
        """The added length in metres; as stored when it was not edited."""
        if not isinstance(field, FloatField):
            return 0.0
        shown, stored = field.property("stored")
        return float(stored if field.value() == shown else field.value() / self._metre)

    def _limits(self) -> list[DeflectionLimit]:
        limits = []
        for row in range(self._deflection_table.rowCount()):
            combo = self._deflection_table.cellWidget(row, 1)
            load_set = combo.currentData() if isinstance(combo, QComboBox) else None
            if load_set is None:
                continue
            label_item = self._deflection_table.item(row, 0)
            n = self._deflection_table.cellWidget(row, 2)
            extra = self._deflection_table.cellWidget(row, 3)
            limits.append(
                DeflectionLimit(
                    label=label_item.text() if label_item is not None else "",
                    source=load_set.source,
                    ref_id=load_set.ref_id,
                    divisor=n.value() if isinstance(n, FloatField) else 240.0,
                    extra=self._extra(extra),
                )
            )
        return limits

    # ── proposal ────────────────────────────────────────────────────
    def _proposal_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self._target = FloatField()
        self._target.setRange(0.05, 10.0)
        self._target.setValue(self._base.ratio_limit)
        form.addRow("Ratio limit:", self._target)
        self._lighten = QCheckBox("Also offer a lighter shape to members that pass")
        form.addRow("", self._lighten)
        layout.addLayout(form)
        run = QPushButton("Propose Sections")
        run.clicked.connect(self.run_proposal)
        layout.addWidget(run)
        self._table = QTableWidget(0, len(_RESULT_COLUMNS))
        self._table.setHorizontalHeaderLabels(_RESULT_COLUMNS)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self._table, 1)
        return page

    def settings(self) -> DesignSettings:
        """The design settings with the lists, the sections' lists and the deflection limits."""
        members = {m.element_id: m for m in self._base.members}
        for section_id, combo in self._section_combos.items():
            name = combo.currentData() or None
            for element_id in self._section_members[section_id]:
                found = members.get(element_id) or SteelMemberDesign(element_id=element_id)
                members[element_id] = found.model_copy(update={"auto_select": name})
        kept = [
            m
            for m in members.values()
            if m.model_dump() != SteelMemberDesign(element_id=m.element_id).model_dump()
        ]
        return self._base.model_copy(
            update={
                "auto_select_lists": [lst.model_copy() for lst in self._lists],
                "members": sorted(kept, key=lambda m: m.element_id),
                "deflection_preset": self._preset.currentData() or "",
                "deflection_limits": self._limits(),
            }
        )

    def run_proposal(self) -> AutoSelectProposal:
        """Propose with the results of this session and show what would change."""
        settings = self.settings()
        try:
            with DesignProgress(self, tr("Auto Select Sections"), tr("Trying shapes")) as bar:
                proposal = propose(
                    self._project,
                    self._results,
                    settings,
                    target=self._target.value(),
                    optimize_all=self._lighten.isChecked(),
                    progress=bar,
                )
        except CheckCancelledError:
            self._summary.show_message(tr("Proposal cancelled."), level="warning")
            return self._proposal or AutoSelectProposal()
        self._proposal = proposal
        self._show_proposal(proposal)
        self._tabs.setCurrentIndex(3)
        return proposal

    def _show_proposal(self, proposal: AutoSelectProposal) -> None:
        self._table.setRowCount(len(proposal.changes))
        enable_full_copy(self._table)
        for k, change in enumerate(proposal.changes):
            tick = QTableWidgetItem()
            if change.changes:
                tick.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                tick.setCheckState(Qt.CheckState.Checked)
            else:
                tick.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self._table.setItem(k, 0, tick)
            weight = ""
            if change.changes and change.current_weight:
                delta = change.proposed_weight / change.current_weight - 1.0
                weight = rounded("{}{} %", "+" if delta >= 0 else "", 100.0 * delta)
            cells = [
                change.current,
                change.list_name,
                str(len(change.element_ids)),
                rounded("{}", change.current_ratio),
                rounded("{}", change.current_deflection) if self._has_limits() else "—",
                change.proposed or "—",
                rounded("{}", change.proposed_ratio) if change.proposed else "—",
                rounded("{}", change.proposed_deflection)
                if change.proposed and self._has_limits()
                else "—",
                weight,
                " ".join(tr(note) for note in change.notes),
            ]
            failing = change.current_ratio > self._target.value() or change.current_deflection > 1.0
            for column, text in enumerate(cells, start=1):
                item = table_item(text)
                if column in (4, 5) and failing:
                    item.setBackground(QBrush(_FAIL))
                    item.setForeground(QBrush(_ON_TINT))
                if column in (6, 7, 8) and change.changes:
                    item.setBackground(QBrush(_PASS))
                    item.setForeground(QBrush(_ON_TINT))
                self._table.setItem(k, column, item)
        self._table.resizeColumnsToContents()
        moving = len(proposal.moving)
        unsolved = sum(1 for c in proposal.changes if c.proposed is None and c.notes)
        text = tr("{n} section group(s) to change.").format(n=moving)
        if unsolved:
            text += " " + tr("{n} with no passing shape in its list.").format(n=unsolved)
        if not proposal.changes:
            text = tr("No member has an auto select list: choose one in Sections.")
        self._summary.show_message(text, level="warning" if unsolved or not moving else "info")

    def chosen_changes(self) -> list[SectionChange]:
        """The proposed changes still ticked in the table."""
        if self._proposal is None:
            return []
        chosen = []
        for k, change in enumerate(self._proposal.changes):
            item = self._table.item(k, 0)
            if change.changes and item is not None and item.checkState() == Qt.CheckState.Checked:
                chosen.append(change)
        return chosen

    def run_after_apply(self) -> bool:
        """Run every case once the changes are applied."""
        return self._run_after.isChecked()

    def _has_limits(self) -> bool:
        return self._deflection_table.rowCount() > 0
