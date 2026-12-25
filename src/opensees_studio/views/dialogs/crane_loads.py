"""Define → Crane Loads: a bridge crane or a monorail on the runway beams of any model.

The dialog reads the runway from the selection (or a group), takes the crane's
data, and previews the cases of :mod:`opensees_studio.core.crane_loads`. OK
writes one Plain pattern with a linear static case per place, trolley side and
sense, and the ``CRANE`` envelope over them, as one undo step. Running it again
under the same name refills them; a case the crane no longer needs is left
empty, which a run and a design skip.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from functools import partial

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QSpinBox,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.commands import AddCombinationsCommand, UpdateCombinationCommand
from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.core.crane_loads import (
    CRANE_CODES,
    DEFAULT_NAME,
    OPERATIONS,
    CraneError,
    CraneParameters,
    CraneResult,
    crane_envelopes,
    crane_loads,
)
from opensees_studio.core.number_format import format_number, shown_number, with_copy_text
from opensees_studio.core.units import labels_for
from opensees_studio.viewmodels import ProjectViewModel
from opensees_studio.views.dialogs.lateral_patterns import write_patterns
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea
from opensees_studio.views.table_copy import table_item

_NO_LOADS: dict[str, list[object]] = {"nodal_loads": [], "point_loads": []}


def _offsets(wheels: Sequence[float], start: float) -> str:
    """Where the wheels stand along the runway."""
    return ", ".join(format_number(s - start) for s in wheels)


class CraneLoadsDialog(FittedDialog):
    """Wheel loads, impact, transverse and longitudinal forces, RNC-07 or ASCE 7-16."""

    def __init__(
        self,
        vm: ProjectViewModel,
        selected: Iterable[int] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Crane Loads")
        self._vm = vm
        self.written: list[str] = []
        project = vm.project
        assert project is not None
        labels = labels_for(project.meta.units)
        layout = QVBoxLayout(self)
        intro = QLabel(
            "A bridge crane on two parallel lines of runway beams, or a monorail on one. Each line "
            "of the table is a static case; the CRANE envelope over them is what the code "
            "combinations take as a live load."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        self.elements = QComboBox()
        ids = sorted(selected)
        if ids:
            self.elements.addItem(tr("Selected elements ({n})").format(n=len(ids)), ids)
        for group in project.groups:
            if group.element_ids:
                self.elements.addItem(
                    tr("Group {name}").format(name=group.name or group.id), list(group.element_ids)
                )
        form.addRow("Runway beams:", self.elements)
        self.name = QLineEdit(DEFAULT_NAME)
        self.name.setToolTip(
            "Name of the envelope and first word of its cases. Another crane takes another name, "
            "CRANE 2."
        )
        form.addRow("Name:", self.name)

        def field(label: str, unit: str, tip: str = "") -> FloatField:
            box = FloatField()
            box.setRange(0.0, 1e12)
            box.setToolTip(tip)
            box.valueChanged.connect(self.refresh)
            form.addRow(f"{tr(label)} [{unit}]:", box)
            return box

        self.capacity = field("Capacity (lifted load)", labels.force)
        self.trolley = field("Trolley and hoist weight", labels.force)
        self.bridge = field("Bridge weight, without the trolley", labels.force)
        self.approach = field(
            "Least distance from the hook to the rail",
            labels.length,
            "The trolley at its closest to a rail gives that rail the greatest wheel loads.",
        )
        self.wheels = QSpinBox()
        self.wheels.setRange(1, 8)
        self.wheels.setValue(2)
        form.addRow("Wheels per rail:", self.wheels)
        self.wheel_base = field("Distance between wheels", labels.length)
        self.max_wheel = field(
            "Greatest wheel load",
            labels.force,
            "From the maker's data sheet, without impact. 0 computes it from the weights.",
        )
        self.min_wheel = field(
            "Wheel load on the other rail",
            labels.force,
            "At the same time as the greatest one, without impact. 0 computes it.",
        )

        self.code = QComboBox()
        for key, label in CRANE_CODES.items():
            self.code.addItem(tr(label), key)
        form.addRow("Code:", self.code)
        self.operation = QComboBox()
        for key, label in OPERATIONS.items():
            self.operation.addItem(tr(label), key)
        form.addRow("Control:", self.operation)
        self.supports = QCheckBox("Over each support")
        self.spans = QCheckBox("In each span")
        row = QHBoxLayout()
        for check in (self.supports, self.spans):
            check.setChecked(True)
            row.addWidget(check)
        form.addRow("Places of the crane:", row)
        self.longitudinal = QCheckBox("Longitudinal force of the crane's travel")
        self.longitudinal.setChecked(True)
        self.longitudinal.setToolTip("Doubles the number of cases: it acts in both senses.")
        form.addRow(self.longitudinal)
        layout.addLayout(form)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Case", "Wheels at", "Fx", "Fy", "Fz"])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self.table.setMinimumSize(560, 160)
        layout.addWidget(self.table)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.message = MessageArea(self)
        layout.addWidget(self.message)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self._on_ok)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)

        for combo in (self.elements, self.code, self.operation):
            combo.currentIndexChanged.connect(self.refresh)
        for check in (self.supports, self.spans, self.longitudinal):
            check.toggled.connect(self.refresh)
        self.wheels.valueChanged.connect(self.refresh)
        self.name.textChanged.connect(self.refresh)
        self._ready = True
        self.refresh()

    # ── inputs ───────────────────────────────────────────────────────
    def parameters(self) -> CraneParameters:
        return CraneParameters(
            capacity=self.capacity.value(),
            trolley=self.trolley.value(),
            bridge=self.bridge.value(),
            approach=self.approach.value(),
            wheels=self.wheels.value(),
            wheel_base=self.wheel_base.value(),
            max_wheel=self.max_wheel.value(),
            min_wheel=self.min_wheel.value(),
            code=str(self.code.currentData()),
            operation=str(self.operation.currentData()),
            longitudinal=self.longitudinal.isChecked(),
            supports=self.supports.isChecked(),
            spans=self.spans.isChecked(),
            name=self.name.text(),
        )

    def results(self) -> CraneResult:
        """The cases of the inputs; raises :class:`CraneError` on bad input."""
        project = self._vm.project
        assert project is not None
        return crane_loads(project, self.elements.currentData() or [], self.parameters())

    # ── preview ──────────────────────────────────────────────────────
    def refresh(self) -> None:
        if not hasattr(self, "_ready"):
            return  # still building the dialog
        self.table.setRowCount(0)
        try:
            found = self.results()
        except CraneError as exc:
            self.summary.setText("")
            self.message.show_message(str(exc), "error")
            self._ok.setEnabled(False)
            return
        self.message.show_message("")
        self._ok.setEnabled(True)
        per_place = len(found.cases) // len(found.places)
        self.table.setRowCount(len(found.cases))
        for row, case in enumerate(found.cases):
            wheels = found.places[row // per_place].wheels
            at = with_copy_text(partial(_offsets, wheels, found.runway.start))
            for col, text in enumerate([case.name, at, *map(shown_number, case.resultant)]):
                self.table.setItem(row, col, table_item(text))
        lines = [tr(text).format(**values) for text, values in found.notes]
        lines.append(tr("{n} load cases and one envelope.").format(n=len(found.cases)))
        self.summary.setText("\n".join(lines))

    # ── write ────────────────────────────────────────────────────────
    def _on_ok(self) -> None:
        try:
            self.written = self.apply()
        except CraneError as exc:
            self.message.show_message(str(exc), "error")
            return
        self.accept()

    def apply(self) -> list[str]:
        """Write the cases and their envelope (one undo step); returns the cases' names."""
        project = self._vm.project
        assert project is not None
        cases = self.results().cases
        prefix = " ".join(self.name.text().split())
        old = next((c for c in crane_envelopes(project) if c.name == prefix), None)
        names = {c.name for c in cases}
        planned = [(c.name, c.lists()) for c in cases]
        if old is not None:
            before = {t.ref_id for t in old.terms if t.source == "case"}
            planned += [
                (c.name, {key: list(value) for key, value in _NO_LOADS.items()})
                for c in project.analyses
                if c.id in before and c.name not in names
            ]
        stack = self._vm.undo_stack
        stack.beginMacro(f"Crane loads: {prefix}")
        try:
            write_patterns(self._vm, planned, "Crane loads")
            by_name = {c.name: c.id for c in project.analyses}
            envelope = LoadCombination(
                id=old.id if old is not None else project.next_combination_id(),
                name=prefix,
                combination_type="Envelope",
                terms=[CombinationTerm(ref_id=by_name[c.name]) for c in cases],
            )
            if old is None:
                self._vm.apply_command(AddCombinationsCommand(self._vm, [envelope]))
            else:
                self._vm.apply_command(UpdateCombinationCommand(self._vm, envelope))
        finally:
            stack.endMacro()
        return [c.name for c in cases]
