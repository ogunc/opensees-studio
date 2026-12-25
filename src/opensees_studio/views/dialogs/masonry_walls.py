"""Define → Masonry Walls: the walls, their doors and windows, and the confinement.

The list on the left holds the project's walls (Tools → Draw Wall adds them on
the canvas, Add here). The form edits the selected one: its ends in plan, base,
height, thickness, kind, and the columns added by hand; the table its doors and
windows. Every change re-plans the confinement with the chosen masonry code, so
the elevation and the table under it show at once where the code puts the
columns (castillos) and beams (dalas), and why. The dialog edits copies and
hands back the walls (:meth:`MasonryWallsDialog.walls`); the controller pushes
them as one undo step.
"""

from __future__ import annotations

from pydantic import ValidationError
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QSplitter,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import Project
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.masonry import (
    MASONRY_CODES,
    ConfinementLayout,
    MasonryWall,
    Opening,
    masonry_code,
    plan_confinement,
)
from opensees_studio.core.masonry.geometry import default_wall_height, default_wall_thickness
from opensees_studio.core.masonry.walls import OpeningKind
from opensees_studio.core.units import labels_for, metres_per_unit
from opensees_studio.views.dialogs.masonry_elevation import WallElevation, reason_text
from opensees_studio.views.float_field import FloatField, format_float, parse_float
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea
from opensees_studio.views.table_copy import table_item

#: Columns of the openings table.
OPENING_COLUMNS = ("Kind", "Name", "Position", "Width", "Height", "Sill")


def _validation_text(exc: ValidationError) -> str:
    return "; ".join(str(e.get("msg", "")).removeprefix("Value error, ") for e in exc.errors())


class MasonryWallsDialog(FittedDialog):
    """Edit the masonry walls and see their confinement."""

    def __init__(self, project: Project, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Masonry Walls")
        self.setProperty(TOPIC_PROPERTY, "define.masonry_walls")
        self._project = project
        self._walls: list[MasonryWall] = [w.model_copy(deep=True) for w in project.masonry_walls]
        self._current = -1
        self._loading = False
        length = labels_for(project.meta.units).length

        root = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Masonry code:"))
        self.code_combo = QComboBox()
        for key, code in MASONRY_CODES.items():
            self.code_combo.addItem(code.label, key)
        self.code_combo.currentIndexChanged.connect(self._refresh)
        top.addWidget(self.code_combo)
        top.addStretch(1)
        root.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        # ── the walls ──
        left = QWidget()
        left_box = QVBoxLayout(left)
        left_box.setContentsMargins(0, 0, 0, 0)
        self.wall_list = QListWidget()
        self.wall_list.currentRowChanged.connect(self._on_wall_changed)
        left_box.addWidget(self.wall_list)
        buttons = QHBoxLayout()
        self.add_button = QPushButton("Add Wall")
        self.add_button.clicked.connect(self._on_add_wall)
        self.remove_button = QPushButton("Remove Wall")
        self.remove_button.clicked.connect(self._on_remove_wall)
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.remove_button)
        left_box.addLayout(buttons)
        splitter.addWidget(left)

        # ── the selected wall ──
        right = QWidget()
        right_box = QVBoxLayout(right)
        right_box.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        self.name_edit = QLineEdit()
        form.addRow("Name:", self.name_edit)
        ends = QGridLayout()
        self.start_x, self.start_y, self.end_x, self.end_y = (FloatField() for _ in range(4))
        for field in (self.start_x, self.start_y, self.end_x, self.end_y):
            field.setRange(-1e9, 1e9)
            field.setSuffix(f" {length}")
        ends.addWidget(QLabel("Start X, Y:"), 0, 0)
        ends.addWidget(self.start_x, 0, 1)
        ends.addWidget(self.start_y, 0, 2)
        ends.addWidget(QLabel("End X, Y:"), 1, 0)
        ends.addWidget(self.end_x, 1, 1)
        ends.addWidget(self.end_y, 1, 2)
        form.addRow(ends)
        self.base_field, self.height_field, self.thickness_field = (FloatField() for _ in range(3))
        self.base_field.setRange(-1e9, 1e9)
        for field in (self.height_field, self.thickness_field):
            field.setRange(1e-9, 1e9)
        for field in (self.base_field, self.height_field, self.thickness_field):
            field.setSuffix(f" {length}")
        form.addRow("Base elevation:", self.base_field)
        form.addRow("Height:", self.height_field)
        sloped = QHBoxLayout()
        self.sloped_check = QCheckBox("Sloped top, height at the end:")
        self.sloped_check.setToolTip(
            "A gable or a wall under a pitched roof: the top runs straight from "
            "Height at the start of the wall to this height at its end."
        )
        self.height_end_field = FloatField()
        self.height_end_field.setRange(1e-9, 1e9)
        self.height_end_field.setSuffix(f" {length}")
        sloped.addWidget(self.sloped_check)
        sloped.addWidget(self.height_end_field, 1)
        form.addRow(sloped)
        form.addRow("Thickness:", self.thickness_field)
        self.kind_combo = QComboBox()
        self.kind_combo.addItem(tr("Confined masonry"), "confined")
        self.kind_combo.addItem(tr("Reinforced masonry"), "reinforced")
        form.addRow("Kind:", self.kind_combo)
        self.load_bearing_check = QCheckBox("Load-bearing (resists the lateral load)")
        self.top_braced_check = QCheckBox("Top braced by a floor, roof or beam")
        form.addRow(self.load_bearing_check)
        form.addRow(self.top_braced_check)
        self.extra_edit = QLineEdit()
        self.extra_edit.setPlaceholderText("Positions along the wall, separated by ;")
        self.extra_edit.setToolTip(
            "Columns the code does not ask for, placed by hand: their distance from the "
            "start of the wall. The spacing rule counts them."
        )
        form.addRow("Extra columns:", self.extra_edit)
        right_box.addLayout(form)

        right_box.addWidget(QLabel("Doors and windows:"))
        self.openings = QTableWidget(0, len(OPENING_COLUMNS))
        self.openings.setHorizontalHeaderLabels(
            ["Kind", "Name", "Position", "Width", "Height", "Sill"]
        )
        self.openings.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.openings.itemChanged.connect(self._on_form_changed)
        right_box.addWidget(self.openings)
        opening_buttons = QHBoxLayout()
        self.add_door_button = QPushButton("Add Door")
        self.add_door_button.clicked.connect(lambda: self._on_add_opening("door"))
        self.add_window_button = QPushButton("Add Window")
        self.add_window_button.clicked.connect(lambda: self._on_add_opening("window"))
        self.remove_opening_button = QPushButton("Remove Opening")
        self.remove_opening_button.clicked.connect(self._on_remove_opening)
        for button in (self.add_door_button, self.add_window_button, self.remove_opening_button):
            opening_buttons.addWidget(button)
        opening_buttons.addStretch(1)
        right_box.addLayout(opening_buttons)
        splitter.addWidget(right)

        # ── the confinement ──
        self.elevation = WallElevation()
        self.confinement = QTableWidget(0, 4)
        self.confinement.setHorizontalHeaderLabels(["Element", "Position", "Why", "Clause"])
        self.confinement.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.confinement.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        bottom = QSplitter(Qt.Orientation.Horizontal)
        bottom.addWidget(self.elevation)
        bottom.addWidget(self.confinement)
        outer = QSplitter(Qt.Orientation.Vertical)
        outer.addWidget(splitter)
        outer.addWidget(bottom)
        root.addWidget(outer, 1)

        self.message = MessageArea()
        root.addWidget(self.message)
        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        box.accepted.connect(self._on_accept)
        box.rejected.connect(self.reject)
        root.addWidget(box)
        self.ok_button = box.button(QDialogButtonBox.StandardButton.Ok)

        for field in (
            self.start_x,
            self.start_y,
            self.end_x,
            self.end_y,
            self.base_field,
            self.height_field,
            self.height_end_field,
            self.thickness_field,
        ):
            field.valueChanged.connect(self._on_form_changed)
        self.sloped_check.toggled.connect(self._on_sloped_toggled)
        self.name_edit.textChanged.connect(self._on_form_changed)
        self.extra_edit.textChanged.connect(self._on_form_changed)
        self.kind_combo.currentIndexChanged.connect(self._on_form_changed)
        self.load_bearing_check.toggled.connect(self._on_form_changed)
        self.top_braced_check.toggled.connect(self._on_form_changed)

        self._fill_list()
        if self._walls:
            self.wall_list.setCurrentRow(0)
        else:
            self._show_wall(None)

    # ── result ──────────────────────────────────────────────────────
    def walls(self) -> list[MasonryWall]:
        """The walls as edited."""
        return [w.model_copy(deep=True) for w in self._walls]

    def code_key(self) -> str:
        return str(self.code_combo.currentData())

    def layout_plan(self) -> ConfinementLayout:
        """The confinement of the walls as they are now."""
        return plan_confinement(
            self._walls, masonry_code(self.code_key()), self._project.meta.units
        )

    # ── the list ────────────────────────────────────────────────────
    def _label(self, wall: MasonryWall) -> str:
        return f"{wall.id}  {wall.name or ''}".rstrip()

    def _fill_list(self) -> None:
        self.wall_list.blockSignals(True)
        self.wall_list.clear()
        for wall in self._walls:
            self.wall_list.addItem(self._label(wall))
        self.wall_list.blockSignals(False)

    def _on_wall_changed(self, row: int) -> None:
        self._current = row
        self._show_wall(self._walls[row] if 0 <= row < len(self._walls) else None)

    def _on_add_wall(self) -> None:
        wall_id = max((w.id for w in self._walls), default=0) + 1
        start = self._walls[-1].end if self._walls else (0.0, 0.0)
        thickness = self._walls[-1].thickness if self._walls else None
        project = self._project
        wall = MasonryWall(
            id=wall_id,
            name=f"Wall {wall_id}",
            start=start,
            end=(start[0] + 3.0 * self._metre(), start[1]),
            base=0.0,
            height=default_wall_height(project, 0.0),
            thickness=thickness or default_wall_thickness(project),
        )
        self._walls.append(wall)
        self._fill_list()
        self.wall_list.setCurrentRow(len(self._walls) - 1)

    def _metre(self) -> float:
        return 1.0 / metres_per_unit(self._project.meta.units)

    def _on_remove_wall(self) -> None:
        row = self.wall_list.currentRow()
        if not 0 <= row < len(self._walls):
            return
        del self._walls[row]
        self._fill_list()
        if self._walls:
            self.wall_list.setCurrentRow(min(row, len(self._walls) - 1))
        else:
            self._current = -1
            self._show_wall(None)

    # ── the form ────────────────────────────────────────────────────
    def _show_wall(self, wall: MasonryWall | None) -> None:
        self._loading = True
        try:
            editors: list[QWidget] = [
                self.name_edit,
                self.start_x,
                self.start_y,
                self.end_x,
                self.end_y,
                self.base_field,
                self.height_field,
                self.sloped_check,
                self.height_end_field,
                self.thickness_field,
                self.kind_combo,
                self.load_bearing_check,
                self.top_braced_check,
                self.extra_edit,
                self.openings,
                self.add_door_button,
                self.add_window_button,
                self.remove_opening_button,
                self.remove_button,
            ]
            for editor in editors:
                editor.setEnabled(wall is not None)
            self.openings.setRowCount(0)
            if wall is None:
                self._refresh()
                return
            self.name_edit.setText(wall.name or "")
            self.start_x.setValue(wall.start[0])
            self.start_y.setValue(wall.start[1])
            self.end_x.setValue(wall.end[0])
            self.end_y.setValue(wall.end[1])
            self.base_field.setValue(wall.base)
            self.height_field.setValue(wall.height)
            self.sloped_check.setChecked(wall.sloped)
            self.height_end_field.setValue(wall.height_end or wall.height)
            self.height_end_field.setEnabled(wall.sloped)
            self.thickness_field.setValue(wall.thickness)
            self.kind_combo.setCurrentIndex(max(self.kind_combo.findData(wall.kind), 0))
            self.load_bearing_check.setChecked(wall.load_bearing)
            self.top_braced_check.setChecked(wall.top_braced)
            self.extra_edit.setText("; ".join(format_float(s) for s in wall.extra_castillos))
            for opening in wall.sorted_openings():
                self._append_opening(opening)
        finally:
            self._loading = False
        self._refresh()

    def _append_opening(self, opening: Opening) -> None:
        self.openings.blockSignals(True)
        row = self.openings.rowCount()
        self.openings.insertRow(row)
        kind = QComboBox()
        kind.addItem(tr("Door"), "door")
        kind.addItem(tr("Window"), "window")
        kind.setCurrentIndex(0 if opening.kind == "door" else 1)
        kind.currentIndexChanged.connect(self._on_form_changed)
        self.openings.setCellWidget(row, 0, kind)
        values = [
            opening.name,
            format_float(opening.x),
            format_float(opening.width),
            format_float(opening.height),
            format_float(opening.sill),
        ]
        for column, text in enumerate(values, start=1):
            self.openings.setItem(row, column, table_item(text))
        self.openings.blockSignals(False)

    def _on_add_opening(self, kind: str) -> None:
        wall = self._wall_now()
        if wall is None:
            return
        m = self._metre()
        width, height, sill = (0.9 * m, 2.1 * m, 0.0) if kind == "door" else (1.2 * m, 1.0 * m, m)
        x = max((o.end for o in wall.openings), default=0.0) + 0.5 * m
        number = sum(1 for o in wall.openings if o.kind == kind) + 1
        name = f"{'P' if kind == 'door' else 'V'}{number}"
        opening = Opening(
            kind=kind,  # type: ignore[arg-type]
            x=x,
            width=width,
            height=min(height, wall.min_height - sill),
            sill=sill,
            name=name,
        )
        self._append_opening(opening)
        self._on_form_changed()

    def _on_remove_opening(self) -> None:
        rows = sorted({i.row() for i in self.openings.selectedIndexes()}, reverse=True)
        if not rows and self.openings.currentRow() >= 0:
            rows = [self.openings.currentRow()]
        for row in rows:
            self.openings.removeRow(row)
        self._on_form_changed()

    def _form_openings(self) -> list[Opening]:
        out: list[Opening] = []
        for row in range(self.openings.rowCount()):
            combo = self.openings.cellWidget(row, 0)
            kind: OpeningKind = (
                "door"
                if isinstance(combo, QComboBox) and combo.currentData() == "door"
                else "window"
            )

            def cell(column: int, row: int = row) -> str:
                item = self.openings.item(row, column)
                return item.text().strip() if item is not None else ""

            try:
                x, width, height, sill = (parse_float(cell(c)) for c in (2, 3, 4, 5))
            except ValueError as exc:
                raise ValueError(
                    tr("Opening {n}: position, width, height and sill must be numbers.").format(
                        n=row + 1
                    )
                ) from exc
            try:
                out.append(
                    Opening(kind=kind, x=x, width=width, height=height, sill=sill, name=cell(1))
                )
            except ValidationError as exc:
                raise ValueError(f"{row + 1}: {_validation_text(exc)}") from exc
        return out

    def _form_extra(self) -> list[float]:
        text = self.extra_edit.text().replace(",", ";")
        try:
            return [parse_float(part) for part in text.split(";") if part.strip()]
        except ValueError as exc:
            raise ValueError(tr("Extra columns: write numbers separated by ;")) from exc

    def _wall_now(self) -> MasonryWall | None:
        if not 0 <= self._current < len(self._walls):
            return None
        return self._walls[self._current]

    def _form_wall(self) -> MasonryWall:
        """The selected wall as the form says (``ValueError`` when it cannot be)."""
        wall = self._wall_now()
        assert wall is not None
        try:
            return MasonryWall(
                id=wall.id,
                name=self.name_edit.text().strip(),
                start=(self.start_x.value(), self.start_y.value()),
                end=(self.end_x.value(), self.end_y.value()),
                base=self.base_field.value(),
                height=self.height_field.value(),
                height_end=self._form_height_end(),
                thickness=self.thickness_field.value(),
                kind=self.kind_combo.currentData(),
                load_bearing=self.load_bearing_check.isChecked(),
                top_braced=self.top_braced_check.isChecked(),
                openings=self._form_openings(),
                extra_castillos=self._form_extra(),
            )
        except ValidationError as exc:
            raise ValueError(_validation_text(exc)) from exc

    def _form_height_end(self) -> float | None:
        if not self.sloped_check.isChecked():
            return None
        end = self.height_end_field.value()
        return None if end == self.height_field.value() else end

    def _on_sloped_toggled(self, on: bool) -> None:
        self.height_end_field.setEnabled(on)
        if on and not self._loading and self.height_end_field.value() == self.height_field.value():
            # Start the slope somewhere visible: a gable half as tall again.
            self.height_end_field.setValue(1.5 * self.height_field.value())
        self._on_form_changed()

    def _on_form_changed(self, *_args: object) -> None:
        if self._loading or self._wall_now() is None:
            return
        try:
            wall = self._form_wall()
        except ValueError as exc:
            self._set_error(str(exc))
            return
        self._walls[self._current] = wall
        item = self.wall_list.item(self._current)
        if item is not None:
            item.setText(self._label(wall))
        self._refresh()

    def _set_error(self, text: str) -> None:
        self.message.show_message(
            tr("Wall {id}: {problem}").format(id=self._walls[self._current].id, problem=text),
            "error",
        )
        self.ok_button.setEnabled(False)

    # ── the confinement ─────────────────────────────────────────────
    def _refresh(self, *_args: object) -> None:
        self.ok_button.setEnabled(True)
        wall = self._wall_now()
        plan = self.layout_plan()
        self.elevation.set_wall(wall, plan)
        self.confinement.setRowCount(0)
        if wall is not None:
            rows: list[tuple[str, str, str, str]] = []
            for c in plan.castillos_of(wall.id):
                rows.append(
                    (
                        tr("Confining column"),
                        format_float(round(c.s, 6)),
                        ", ".join(reason_text(r) for r in c.reasons),
                        "; ".join(c.clauses),
                    )
                )
            for d in plan.dalas_of(wall.id):
                rows.append(
                    (
                        tr("Bond beam"),
                        tr("z {z}, from {a} to {b}").format(
                            z=format_float(round(d.z, 6)),
                            a=format_float(round(d.s0, 6)),
                            b=format_float(round(d.s1, 6)),
                        ),
                        ", ".join(reason_text(r) for r in d.reasons),
                        "; ".join(d.clauses),
                    )
                )
            for row, values in enumerate(rows):
                self.confinement.insertRow(row)
                for column, text in enumerate(values):
                    self.confinement.setItem(row, column, table_item(text))
        warnings = [w for w in plan.warnings if wall is None or w.wall_id in (None, wall.id)]
        if warnings:
            self.message.show_message(
                "\n".join(f"[{w.clause}] {w.message}" if w.clause else w.message for w in warnings),
                "warning",
            )
        else:
            self.message.clear_message()

    def _on_accept(self) -> None:
        if self._wall_now() is not None:
            try:
                self._walls[self._current] = self._form_wall()
            except ValueError as exc:
                self._set_error(str(exc))
                return
        self.accept()


__all__ = ["OPENING_COLUMNS", "MasonryWallsDialog"]
