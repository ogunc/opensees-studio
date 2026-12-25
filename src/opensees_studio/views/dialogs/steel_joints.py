"""Design → Flange Plates, Gussets and HSS Joints (AISC 360-22 Chapters J and K).

The table is the project's ``DesignSettings.steel_joints``; the form below holds one joint of
the chosen kind. Its fields are declared in :data:`FORMS`, one line per field of the model of
:mod:`core.design.steel_joint_model`, so a new field is a line there. **Suggest sizes** fills
the form from the members (:mod:`services.steel_joints_defaults`) and **Check** runs
:func:`services.steel_joints_check.steel_joints_check` over the table as it stands.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableView,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.shear_tab_model import BOLT_GRADES
from opensees_studio.core.design.steel_grades import STEEL_GRADES
from opensees_studio.core.design.steel_joint_model import (
    FlangePlateJoint,
    GussetJoint,
    HssJoint,
    SteelJoint,
    joint_label,
)
from opensees_studio.core.geometry.elements import FRAME_ELEMENT_CLASSES
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.labels import element_label, node_label
from opensees_studio.core.number_format import with_copy_text
from opensees_studio.core.units import labels_for
from opensees_studio.services.result_tables import ResultTable
from opensees_studio.services.steel_joints_check import (
    KINDS,
    JointError,
    SteelJointsReport,
    steel_joints_check,
)
from opensees_studio.services.steel_joints_defaults import (
    propose_flange_plates,
    propose_gusset,
    propose_hss,
)
from opensees_studio.services.steel_joints_i18n import joint_phrase
from opensees_studio.services.steel_joints_text import (
    DETAIL_HEADERS,
    SUMMARY_HEADERS,
    detail_rows,
    summary_rows,
)
from opensees_studio.views.docks.results_panel import ResultTableModel
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import current_language, tr
from opensees_studio.views.screen_fit import FittedDialog
from opensees_studio.views.table_copy import table_item

MODELS: dict[str, type[FlangePlateJoint] | type[GussetJoint] | type[HssJoint]] = {
    "flange_plate": FlangePlateJoint,
    "gusset": GussetJoint,
    "hss": HssJoint,
}


@dataclass(frozen=True)
class FieldSpec:
    """One field of the form: the model's attribute, its label and its widget."""

    name: str
    label: str
    kind: str = "length"
    """length, signed, stress, count, element, optional_element, node, grade, bolt, flag or
    choice."""
    choices: tuple[tuple[str, str], ...] = ()
    only: tuple[str, str] | None = None
    """``(field, value)``: enabled only while that choice has that value."""


_BOLTED = ("attachment", "bolted")
_WELDED = ("attachment", "welded")
_CORNER = ("support", "corner")
_SINGLE = ("support", "single")
_ATTACHMENT = (("Bolted", "bolted"), ("Welded", "welded"))

FORMS: dict[str, tuple[tuple[str, tuple[FieldSpec, ...]], ...]] = {
    "flange_plate": (
        (
            "Members",
            (
                FieldSpec("beam_element_id", "Beam:", "element"),
                FieldSpec("column_element_id", "Column:", "element"),
                FieldSpec("attachment", "Plates to the beam:", "choice", _ATTACHMENT),
                FieldSpec("plate_grade", "Plate steel:", "grade"),
                FieldSpec("fexx", "Electrode Fexx:", "stress"),
                FieldSpec("setback", "Gap between beam and column:"),
            ),
        ),
        (
            "Flange plates",
            (
                FieldSpec("top_width", "Top plate width:"),
                FieldSpec("top_thickness", "Top plate thickness:"),
                FieldSpec("bottom_width", "Bottom plate width:"),
                FieldSpec("bottom_thickness", "Bottom plate thickness:"),
                FieldSpec("column_weld_leg", "Fillet to the column (0 = full penetration):"),
                FieldSpec("continuity_thickness", "Continuity plate thickness (0 = none):"),
            ),
        ),
        (
            "Bolts",
            (
                FieldSpec("bolt_diameter", "Bolt diameter:"),
                FieldSpec("bolt_grade", "Bolt grade:", "bolt"),
                FieldSpec("bolt_rows", "Bolts per line (two lines):", "count", only=_BOLTED),
                FieldSpec("bolt_spacing", "Bolt spacing s:", only=_BOLTED),
                FieldSpec("gage", "Gage g:", only=_BOLTED),
                FieldSpec("edge", "End distance of the plate:", only=_BOLTED),
                FieldSpec("first_bolt", "Column face to first bolt:", only=_BOLTED),
            ),
        ),
        (
            "Welds to the beam",
            (
                FieldSpec("beam_weld_leg", "Fillet leg:", only=_WELDED),
                FieldSpec("top_weld_length", "Top longitudinal weld length:", only=_WELDED),
                FieldSpec("bottom_weld_length", "Bottom longitudinal weld length:", only=_WELDED),
            ),
        ),
        (
            "Web plate",
            (
                FieldSpec("web_thickness", "Web plate thickness:"),
                FieldSpec("web_bolts", "Web bolts:", "count"),
                FieldSpec("web_spacing", "Bolt spacing s:"),
                FieldSpec("web_edge_vertical", "Vertical edge distance:"),
                FieldSpec("web_edge_horizontal", "Horizontal edge distance:"),
                FieldSpec("web_weld_leg", "Fillet to the column (both sides):"),
            ),
        ),
    ),
    "gusset": (
        (
            "Members",
            (
                FieldSpec("brace_element_id", "Brace or diagonal:", "element"),
                FieldSpec(
                    "end", "End of the brace:", "choice", (("Start (i)", "i"), ("End (j)", "j"))
                ),
                FieldSpec(
                    "support",
                    "Gusset welded to:",
                    "choice",
                    (("Beam and column", "corner"), ("One member", "single")),
                ),
                FieldSpec("beam_element_id", "Beam (or the one member):", "element"),
                FieldSpec("column_element_id", "Column:", "optional_element", only=_CORNER),
                FieldSpec(
                    "second_brace_element_id", "Second brace:", "optional_element", only=_SINGLE
                ),
            ),
        ),
        (
            "Gusset plate",
            (
                FieldSpec("thickness", "Gusset thickness:"),
                FieldSpec("plate_grade", "Plate steel:", "grade"),
                FieldSpec("buckling_length", "Free length for buckling:"),
                FieldSpec("whitmore_limit", "Width at the Whitmore section (0 = it fits):"),
                FieldSpec("fexx", "Electrode Fexx:", "stress"),
            ),
        ),
        (
            "Brace to gusset",
            (
                FieldSpec("attachment", "Brace to the gusset:", "choice", _ATTACHMENT),
                FieldSpec("bolt_diameter", "Bolt diameter:", only=_BOLTED),
                FieldSpec("bolt_grade", "Bolt grade:", "bolt", only=_BOLTED),
                FieldSpec("bolt_lines", "Bolt lines:", "count", only=_BOLTED),
                FieldSpec("bolt_rows", "Bolts per line:", "count", only=_BOLTED),
                FieldSpec("bolt_spacing", "Bolt spacing s:", only=_BOLTED),
                FieldSpec("gage", "Gage g:", only=_BOLTED),
                FieldSpec("edge", "End distance:", only=_BOLTED),
                FieldSpec("side_edge", "Bolt line to the edge of the brace:", only=_BOLTED),
                FieldSpec("brace_weld_leg", "Fillet leg:", only=_WELDED),
                FieldSpec("brace_weld_length", "Length of each weld:", only=_WELDED),
            ),
        ),
        (
            "Gusset to the supports",
            (
                FieldSpec("beam_length", "Length along the beam:"),
                FieldSpec("beam_weld_leg", "Fillet to the beam (both sides):"),
                FieldSpec("column_length", "Length along the column:", only=_CORNER),
                FieldSpec("column_weld_leg", "Fillet to the column (both sides):", only=_CORNER),
                FieldSpec("clip", "Cut corner of the gusset:", only=_CORNER),
            ),
        ),
    ),
    "hss": (
        (
            "Members",
            (
                FieldSpec("node_id", "Joint:", "node"),
                FieldSpec("chord_element_id", "Chord (goes through):", "element"),
                FieldSpec("eccentricity", "Eccentricity e:", "signed"),
                FieldSpec("capped", "The chord's end has a cap plate", "flag"),
            ),
        ),
        (
            "Welds",
            (
                FieldSpec("weld_leg", "Fillet leg (0 = develops the branch walls):"),
                FieldSpec("fexx", "Electrode Fexx:", "stress"),
            ),
        ),
    ),
}

_INTRO = (
    "Moment connections with plates on the beam flanges, gusset plates of braces and truss "
    "diagonals without seismic requirements, and welded joints of HSS trusses. Pick the "
    "members, press Suggest sizes for a first detail, adjust it and add it to the table."
)


def _phrase(text: str) -> str:
    """A string of the checks in the interface's language."""
    if current_language() != "es":
        return text
    return joint_phrase(text) or tr(text)


class _Form(QWidget):
    """The fields of one kind of joint."""

    def __init__(self, kind: str, project: Any) -> None:
        super().__init__()
        self.kind = kind
        self._specs: dict[str, FieldSpec] = {}
        self._widgets: dict[str, QWidget] = {}
        units = labels_for(project.meta.units)
        layout = QVBoxLayout(self)
        for title, specs in FORMS[kind]:
            box = QGroupBox(tr(title))
            form = QFormLayout(box)
            for spec in specs:
                widget = self._widget(spec, project, units)
                self._specs[spec.name], self._widgets[spec.name] = spec, widget
                if spec.kind == "flag":
                    form.addRow(widget)
                else:
                    form.addRow(tr(spec.label), widget)
            layout.addWidget(box)
        layout.addStretch(1)
        for widget in self._widgets.values():
            if isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(self._sync)
        self._sync()

    @staticmethod
    def _widget(spec: FieldSpec, project: Any, units: Any) -> QWidget:
        if spec.kind in ("length", "signed", "stress"):
            field = FloatField()
            field.setRange(-1e12 if spec.kind == "signed" else 0.0, 1e12)
            field.setSuffix(f" {units.stress if spec.kind == 'stress' else units.length}")
            return field
        if spec.kind == "count":
            count = QSpinBox()
            count.setRange(1, 20)
            return count
        if spec.kind == "flag":
            return QCheckBox(tr(spec.label))
        combo = QComboBox()
        # A long grade name must not make the form wider than its scroll area.
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(12)
        if spec.kind == "choice":
            for text, value in spec.choices:
                combo.addItem(tr(text), value)
        elif spec.kind == "grade":
            for key, grade in STEEL_GRADES.items():
                combo.addItem(grade.label, key)
        elif spec.kind == "bolt":
            for key, (label, _fnv) in BOLT_GRADES.items():
                combo.addItem(label, key)
        elif spec.kind == "node":
            for node in project.nodes:
                combo.addItem(node_label(node), node.id)
        else:
            if spec.kind == "optional_element":
                combo.addItem(tr("None"), None)
            for element in project.elements:
                if isinstance(element, FRAME_ELEMENT_CLASSES) and len(element.nodes) == 2:
                    combo.addItem(element_label(element), element.id)
        return combo

    def _sync(self) -> None:
        for name, spec in self._specs.items():
            if spec.only is not None:
                field, value = spec.only
                self._widgets[name].setEnabled(self.value(field) == value)

    def value(self, name: str) -> Any:
        widget = self._widgets[name]
        if isinstance(widget, QComboBox):
            return widget.currentData()
        if isinstance(widget, QCheckBox):
            return widget.isChecked()
        assert isinstance(widget, (FloatField, QSpinBox))
        return widget.value()

    def set_value(self, name: str, value: Any) -> None:
        widget = self._widgets[name]
        if isinstance(widget, QComboBox):
            index = widget.findData(value)
            if index >= 0:
                widget.setCurrentIndex(index)
        elif isinstance(widget, QCheckBox):
            widget.setChecked(bool(value))
        elif isinstance(widget, (FloatField, QSpinBox)):
            widget.setValue(value)

    def load(self, joint: SteelJoint) -> None:
        for name in self._specs:
            self.set_value(name, getattr(joint, name))

    def values(self) -> dict[str, Any]:
        """What the model takes; a member that the chosen support does not use is left out."""
        out = {name: self.value(name) for name in self._specs}
        for name, spec in self._specs.items():
            if spec.kind == "optional_element" and not self._widgets[name].isEnabled():
                out[name] = None
        return out


class SteelJointsDialog(FittedDialog):
    """Lists, adds, edits, removes and checks flange plates, gussets and HSS joints."""

    def __init__(
        self,
        project: Any,
        results: Mapping[int, Any],
        *,
        elements: frozenset[int] = frozenset(),
        nodes: frozenset[int] = frozenset(),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._results = results
        self._base: DesignSettings = project.design or DesignSettings()
        self._items: list[SteelJoint] = [j.model_copy() for j in self._base.steel_joints]
        self._report: SteelJointsReport | None = None
        self.setWindowTitle("Flange Plates, Gussets and HSS Joints (AISC 360-22)")
        self.setProperty(TOPIC_PROPERTY, "design.steel_joints")
        layout = QVBoxLayout(self)
        intro = QLabel(_INTRO)
        intro.setWordWrap(True)
        layout.addWidget(intro)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._form_side())
        splitter.addWidget(self._result_side())
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter, 1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._pick(elements, nodes)
        self._refresh()
        self.resize(1200, 720)

    # ── layout ───────────────────────────────────────────────────────
    def _form_side(self) -> QWidget:
        side = QWidget()
        layout = QVBoxLayout(side)
        layout.setContentsMargins(0, 0, 0, 0)
        top = QFormLayout()
        self._kind = QComboBox()
        for kind, title in KINDS.items():
            self._kind.addItem(_phrase(title), kind)
        top.addRow("Type:", self._kind)
        layout.addLayout(top)
        self._pages = QStackedWidget()
        self._forms: dict[str, _Form] = {}
        for kind in KINDS:
            form = _Form(kind, self._project)
            self._forms[kind] = form
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(form)
            self._pages.addWidget(scroll)
        self._kind.currentIndexChanged.connect(self._pages.setCurrentIndex)
        layout.addWidget(self._pages, 1)
        row = QHBoxLayout()
        for text, slot in (
            ("Suggest sizes", self._suggest),
            ("Add", self._add),
            ("Update selected", self._update),
        ):
            button = QPushButton(text)
            button.clicked.connect(slot)
            row.addWidget(button)
        layout.addLayout(row)
        side.setMinimumWidth(520)
        return side

    def _result_side(self) -> QWidget:
        side = QWidget()
        layout = QVBoxLayout(side)
        layout.setContentsMargins(0, 0, 0, 0)
        self._table = QTableWidget(0, len(SUMMARY_HEADERS))
        self._table.setHorizontalHeaderLabels([_phrase(h) for h in SUMMARY_HEADERS])
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.itemSelectionChanged.connect(self._load_selected)
        layout.addWidget(self._table, 1)
        row = QHBoxLayout()
        for text, slot in (("Remove selected", self._remove), ("&Check", self.check)):
            button = QPushButton(text)
            button.clicked.connect(slot)
            row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        self._detail = QTableView()
        layout.addWidget(self._detail, 2)
        self._notes = QLabel()
        self._notes.setWordWrap(True)
        layout.addWidget(self._notes)
        return side

    def _pick(self, elements: frozenset[int], nodes: frozenset[int]) -> None:
        """Start the forms with the members and the joint selected in the model."""
        frames = {e.id: e for e in self._project.elements if e.id in elements and len(e.nodes) == 2}
        coords = {n.id: n.coords for n in self._project.nodes}
        for element_id, element in frames.items():
            i, j = (coords.get(n, (0.0, 0.0, 0.0)) for n in element.nodes)
            rise = abs(j[2] - i[2])
            run = abs(j[0] - i[0]) + abs(j[1] - i[1])
            if rise > 5.0 * run:
                names = {"flange_plate": "column_element_id", "gusset": "column_element_id"}
            elif run > 5.0 * rise:
                names = {"flange_plate": "beam_element_id", "gusset": "beam_element_id"}
            else:
                names = {"gusset": "brace_element_id"}
            for kind, name in names.items():
                self._forms[kind].set_value(name, element_id)
        for node in nodes:
            self._forms["hss"].set_value("node_id", node)

    # ── the form and the table ───────────────────────────────────────
    def _form(self) -> _Form:
        return self._forms[self._kind.currentData()]

    def _next_id(self) -> int:
        return max((j.id for j in self._items), default=0) + 1

    def _warn(self, text: str) -> None:
        QMessageBox.warning(self, tr("Flange Plates, Gussets and HSS Joints"), text)

    def _suggest(self) -> None:
        """First sizes for the members of the form (the joint of a HSS truss also finds the
        chord, and a gusset its beam and its column)."""
        form = self._form()
        try:
            if form.kind == "flange_plate":
                joint: SteelJoint = propose_flange_plates(
                    self._project, form.value("beam_element_id"), form.value("column_element_id")
                )
            elif form.kind == "gusset":
                joint = propose_gusset(
                    self._project, form.value("brace_element_id"), form.value("end")
                )
            else:
                joint = propose_hss(self._project, form.value("node_id"))
        except JointError as exc:
            self._warn(_phrase(str(exc)))
            return
        except ValueError as exc:
            self._warn(_first_message(exc))
            return
        form.load(joint)

    def _candidate(self, joint_id: int, name: str = "") -> SteelJoint | None:
        form = self._form()
        try:
            return MODELS[form.kind](id=joint_id, name=name, **form.values())
        except ValueError as exc:
            self._warn(_first_message(exc))
            return None

    def _add(self) -> None:
        joint = self._candidate(self._next_id())
        if joint is not None:
            self._items.append(joint)
            self._refresh(len(self._items) - 1)

    def _update(self) -> None:
        row = self._table.currentRow()
        if row < 0:
            return
        joint = self._candidate(self._items[row].id, self._items[row].name)
        if joint is not None:
            self._items[row] = joint
            self._refresh(row)

    def _remove(self) -> None:
        row = self._table.currentRow()
        if row >= 0:
            del self._items[row]
            self._refresh()

    def _refresh(self, select: int = -1) -> None:
        """The table as the list stands; the ratios of the last check no longer apply."""
        self._report = None
        self._detail.setModel(None)
        self._notes.clear()
        rows = [[joint_label(j), KINDS[j.type], "", "", "", "", ""] for j in self._items]
        self._fill(rows)
        if select >= 0:
            self._table.selectRow(select)

    def _fill(self, rows: Sequence[Sequence[Any]]) -> None:
        current = self._table.currentRow()
        self._table.blockSignals(True)
        self._table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                self._table.setItem(r, c, table_item(_phrase(value)))
        if 0 <= current < len(rows):
            self._table.selectRow(current)
        self._table.blockSignals(False)
        self._table.resizeColumnsToContents()

    def _load_selected(self) -> None:
        row = self._table.currentRow()
        if not 0 <= row < len(self._items):
            return
        joint = self._items[row]
        self._kind.setCurrentIndex(self._kind.findData(joint.type))
        self._forms[joint.type].load(joint)
        self._show_detail(row)

    # ── check ────────────────────────────────────────────────────────
    def check(self) -> SteelJointsReport:
        """Run the checks over the table as it stands."""
        self._report = steel_joints_check(self._project, self._results, self.settings())
        self._fill(with_copy_text(partial(summary_rows, self._report)))
        self._show_detail(max(self._table.currentRow(), 0))
        return self._report

    def _show_detail(self, row: int) -> None:
        if self._report is None or not 0 <= row < len(self._report.rows):
            return
        result = self._report.rows[row]
        rows = [
            [_phrase(cell) if isinstance(cell, str) else cell for cell in line]
            for line in with_copy_text(partial(detail_rows, result))
        ]
        table = ResultTable(result.label, [_phrase(h) for h in DETAIL_HEADERS], rows)
        self._detail.setModel(ResultTableModel(table))
        self._detail.resizeColumnsToContents()
        self._notes.setText(" ".join(_phrase(n) for n in [*self._report.notes, *result.notes]))

    def settings(self) -> DesignSettings:
        """The design settings with the joints as the dialog shows them."""
        return self._base.model_copy(update={"steel_joints": [j.model_copy() for j in self._items]})


def _first_message(exc: ValueError) -> str:
    """The reason of a refused value, in the interface's language, without pydantic's frame."""
    errors = getattr(exc, "errors", None)
    if errors is None:
        return tr(str(exc))
    first = errors()[0]
    where = str(first["loc"][-1]) if first["loc"] else ""
    text = tr(str(first["msg"]).removeprefix("Value error, "))
    label = next(
        (
            s.label
            for groups in FORMS.values()
            for _t, specs in groups
            for s in specs
            if s.name == where
        ),
        "",
    )
    return f"{tr(label)} {text}" if label else text


__all__ = ["FORMS", "SteelJointsDialog"]
