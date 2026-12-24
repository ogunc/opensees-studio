"""The Coupling Beams tab of Design → Concrete Walls (ACI 318-19 18.10.7 and 9.9).

A list of the coupling beams on the left, the one selected on the right: its
frame members (the selection when it was added) or its spandrel label, its section, its diagonal bars
and how they are confined. Lengths and stresses are in the project's units.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.design.wall_model import CouplingBeam
from opensees_studio.core.labels import label_of
from opensees_studio.core.wall_segments import WallSegment
from opensees_studio.views.dialogs.parametric_wizard import number_field
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr


def _optional(field: FloatField) -> float | None:
    value = field.value()
    return value if value > 0.0 else None


class CouplingBeamsTab(QWidget):
    """Edits the coupling beams of the design settings."""

    def __init__(
        self,
        project: Any,
        beams: Sequence[CouplingBeam],
        selected: Sequence[int],
        defaults: dict[str, float],
        length: str,
        stress: str,
        spandrels: Sequence[WallSegment] = (),
    ) -> None:
        super().__init__()
        self._project = project
        self._beams = list(beams)
        self._selected = list(selected)
        self._defaults = defaults
        self._spandrels = list(spandrels)
        self._current = -1
        self._loading = False
        layout = QHBoxLayout(self)
        left = QVBoxLayout()
        self.beam_list = QListWidget()
        self.beam_list.currentRowChanged.connect(self._on_current)
        left.addWidget(self.beam_list, 1)
        self.add_button = QPushButton(tr("Add Coupling Beam From Selection"))
        self.add_button.setEnabled(bool(self._selected))
        self.add_button.setToolTip(
            tr("Select the frame members of one coupling beam before opening this dialog.")
        )
        self.add_button.clicked.connect(self._on_add)
        self.add_labels_button = QPushButton(tr("Add Beams From Spandrel Labels"))
        self.add_labels_button.setToolTip(
            tr("One coupling beam for each spandrel label of the shells that has none yet.")
        )
        self.add_labels_button.clicked.connect(self._on_add_labels)
        self.remove_button = QPushButton(tr("Remove Coupling Beam"))
        self.remove_button.clicked.connect(self._on_remove)
        left.addWidget(self.add_button)
        left.addWidget(self.add_labels_button)
        left.addWidget(self.remove_button)
        layout.addLayout(left, 1)

        self.editor = QWidget()
        form = QFormLayout(self.editor)
        big = 1e9

        def length_field() -> FloatField:
            return number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=length)

        self.name = QLineEdit()
        self.members = QLabel()
        self.members.setWordWrap(True)
        self.category = QComboBox()
        self.category.addItem(tr("Special (18.10.7)"), "special")
        self.category.addItem(tr("Ordinary (22.5 and 9.9)"), "ordinary")
        self.in_plane = QComboBox()
        self.in_plane.addItem(tr("M3 (shear V2)"), "M3")
        self.in_plane.addItem(tr("M2 (shear V3)"), "M2")
        self.h = length_field()
        self.bw = length_field()
        self.ln = length_field()
        self.ln.setToolTip(tr("0: the length of the members."))
        self.fc = number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=stress)
        self.fy = number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=stress)
        self.fyt = number_field(0.0, minimum=0.0, maximum=big, step=1.0, suffix=stress)
        self.fyt.setToolTip(tr("0: the fy of the diagonal bars."))
        self.cover = length_field()
        self.cover.setToolTip(tr("Clear cover to the outside of the ties."))
        self.diagonal_bar = QLineEdit()
        self.diagonal_bar.setToolTip(tr("Empty: no diagonal bars, the beam is checked as a beam."))
        self.diagonal_bars = QSpinBox()
        self.diagonal_bars.setRange(1, 40)
        self.alpha = number_field(0.0, minimum=0.0, maximum=89.0, step=1.0, suffix="°")
        self.alpha.setToolTip(tr("0: from the offset of the diagonal groups."))
        self.offset = length_field()
        self.offset.setToolTip(
            tr("From the top and bottom faces to the centroid of a diagonal group at the pier.")
        )
        self.confinement = QComboBox()
        self.confinement.addItem(tr("Whole section (18.10.7.4(d))"), "section")
        self.confinement.addItem(tr("Each diagonal group (18.10.7.4(c))"), "diagonals")
        self.group_width = length_field()
        self.group_depth = length_field()
        self.tie = QLineEdit()
        self.tie_spacing = length_field()
        self.legs_vertical = QSpinBox()
        self.legs_vertical.setRange(1, 50)
        self.legs_horizontal = QSpinBox()
        self.legs_horizontal.setRange(1, 50)
        self.stirrup = QLineEdit()
        self.stirrup_spacing = length_field()
        self.stirrup_legs = QSpinBox()
        self.stirrup_legs.setRange(1, 20)
        self.longitudinal_bar = QLineEdit()
        self.longitudinal_bar.setToolTip(
            tr("Bars of the top and of the bottom face of a beam without diagonals.")
        )
        self.longitudinal_bars = QSpinBox()
        self.longitudinal_bars.setRange(1, 40)
        rows: list[tuple[str, QWidget]] = [
            ("Name", self.name),
            ("Members", self.members),
            ("Beam type", self.category),
            ("Moment in the wall's plane", self.in_plane),
            ("Depth h", self.h),
            ("Width bw", self.bw),
            ("Clear length ln", self.ln),
            ("f'c", self.fc),
            ("fy", self.fy),
            ("fyt", self.fyt),
            ("Clear cover", self.cover),
            ("Diagonal bar", self.diagonal_bar),
            ("Bars per diagonal group", self.diagonal_bars),
            ("Angle α", self.alpha),
            ("Diagonal group offset", self.offset),
            ("Confinement", self.confinement),
            ("Group outside width", self.group_width),
            ("Group outside depth", self.group_depth),
            ("Tie", self.tie),
            ("Tie spacing", self.tie_spacing),
            ("Vertical tie legs", self.legs_vertical),
            ("Horizontal tie legs", self.legs_horizontal),
            ("Stirrup (no diagonals)", self.stirrup),
            ("Stirrup spacing", self.stirrup_spacing),
            ("Stirrup legs", self.stirrup_legs),
            ("Longitudinal bar (no diagonals)", self.longitudinal_bar),
            ("Longitudinal bars per face", self.longitudinal_bars),
        ]
        for text, widget in rows:
            form.addRow(tr(text), widget)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #a00;")
        form.addRow(self.error)
        layout.addWidget(self.editor, 2)
        for beam in self._beams:
            self.beam_list.addItem(beam.name)
        if self._beams:
            self.beam_list.setCurrentRow(0)
        self._enable()

    def _enable(self) -> None:
        has = bool(self._beams)
        self.editor.setEnabled(has)
        self.remove_button.setEnabled(has)
        self.add_labels_button.setEnabled(bool(self._free_labels()))

    def _free_labels(self) -> dict[str, WallSegment]:
        """The spandrel labels no beam has yet, each with its lowest beam."""
        used = {b.spandrel_label for b in self._beams}
        out: dict[str, WallSegment] = {}
        for segment in self._spandrels:
            if segment.label not in used:
                out.setdefault(segment.label, segment)
        return out

    def _on_add_labels(self) -> None:
        self.store()
        names = {b.name for b in self._beams}
        d = self._defaults
        for label, segment in self._free_labels().items():
            beam = CouplingBeam(
                name=label if label not in names else f"{label} (shells)",
                spandrel_label=label,
                height=segment.start.length,
                width=segment.start.thickness or d["width"],
                clear_length=segment.span,
                fc=d["fc"],
                fy=d["fy"],
                cover=d["cover"],
            )
            self._beams.append(beam)
            self.beam_list.addItem(beam.name)
        self.beam_list.setCurrentRow(len(self._beams) - 1)
        self._enable()

    def _on_add(self) -> None:
        self.store()
        names = {b.name for b in self._beams}
        n = len(self._beams) + 1
        while f"CB{n}" in names:
            n += 1
        d = self._defaults
        beam = CouplingBeam(
            name=f"CB{n}",
            element_ids=list(self._selected),
            height=d["height"],
            width=d["width"],
            fc=d["fc"],
            fy=d["fy"],
            cover=d["cover"],
        )
        self._beams.append(beam)
        self.beam_list.addItem(beam.name)
        self.beam_list.setCurrentRow(len(self._beams) - 1)
        self._enable()

    def _on_remove(self) -> None:
        row = self.beam_list.currentRow()
        if not 0 <= row < len(self._beams):
            return
        self._current = -1
        del self._beams[row]
        self.beam_list.takeItem(row)
        self._enable()

    def _on_current(self, row: int) -> None:
        self.store()
        self._current = row
        if 0 <= row < len(self._beams):
            self._load(self._beams[row])

    def _load(self, beam: CouplingBeam) -> None:
        self._loading = True
        self.name.setText(beam.name)
        self.members.setText(
            tr("Shells of the spandrel {label}").format(label=beam.spandrel_label)
            if beam.spandrel_label
            else ", ".join(label_of(self._project, "element", e) for e in beam.element_ids)
        )
        for widget in (self.in_plane, self.h, self.bw, self.ln):
            # A beam of shells takes these from its shells, storey by storey.
            widget.setEnabled(not beam.spandrel_label)
        self.category.setCurrentIndex(self.category.findData(beam.category))
        self.in_plane.setCurrentIndex(self.in_plane.findData(beam.in_plane))
        self.h.setValue(beam.height)
        self.bw.setValue(beam.width)
        self.ln.setValue(beam.clear_length or 0.0)
        self.fc.setValue(beam.fc)
        self.fy.setValue(beam.fy)
        self.fyt.setValue(beam.fyt or 0.0)
        self.cover.setValue(beam.cover)
        self.diagonal_bar.setText(beam.diagonal_bar or "")
        self.diagonal_bars.setValue(beam.diagonal_bars)
        self.alpha.setValue(beam.alpha or 0.0)
        self.offset.setValue(beam.diagonal_offset or 0.0)
        self.confinement.setCurrentIndex(self.confinement.findData(beam.confinement))
        self.group_width.setValue(beam.group_width or 0.0)
        self.group_depth.setValue(beam.group_depth or 0.0)
        self.tie.setText(beam.tie or "")
        self.tie_spacing.setValue(beam.tie_spacing or 0.0)
        self.legs_vertical.setValue(beam.tie_legs_vertical)
        self.legs_horizontal.setValue(beam.tie_legs_horizontal)
        self.stirrup.setText(beam.stirrup or "")
        self.stirrup_spacing.setValue(beam.stirrup_spacing or 0.0)
        self.stirrup_legs.setValue(beam.stirrup_legs)
        self.longitudinal_bar.setText(beam.longitudinal_bar or "")
        self.longitudinal_bars.setValue(beam.longitudinal_bars)
        self.error.setText("")
        self._loading = False

    def _edited(self, beam: CouplingBeam) -> CouplingBeam:
        data = beam.model_dump()
        data.update(
            name=self.name.text().strip() or beam.name,
            category=self.category.currentData(),
            in_plane=self.in_plane.currentData(),
            height=self.h.value(),
            width=self.bw.value(),
            clear_length=_optional(self.ln),
            fc=self.fc.value(),
            fy=self.fy.value(),
            fyt=_optional(self.fyt),
            cover=self.cover.value(),
            diagonal_bar=self.diagonal_bar.text().strip() or None,
            diagonal_bars=self.diagonal_bars.value(),
            alpha=_optional(self.alpha),
            diagonal_offset=_optional(self.offset),
            confinement=self.confinement.currentData(),
            group_width=_optional(self.group_width),
            group_depth=_optional(self.group_depth),
            tie=self.tie.text().strip() or None,
            tie_spacing=_optional(self.tie_spacing),
            tie_legs_vertical=self.legs_vertical.value(),
            tie_legs_horizontal=self.legs_horizontal.value(),
            stirrup=self.stirrup.text().strip() or None,
            stirrup_spacing=_optional(self.stirrup_spacing),
            stirrup_legs=self.stirrup_legs.value(),
            longitudinal_bar=self.longitudinal_bar.text().strip() or None,
            longitudinal_bars=self.longitudinal_bars.value(),
        )
        return CouplingBeam.model_validate(data)

    def store(self) -> bool:
        """Keep the editor's values in the current beam; False (and a message) when invalid."""
        row = self._current
        if self._loading or not 0 <= row < len(self._beams):
            return True
        try:
            beam = self._edited(self._beams[row])
        except ValueError as exc:
            self.error.setText(tr("Not kept: {error}").format(error=str(exc).splitlines()[-1]))
            return False
        self.error.setText("")
        self._beams[row] = beam
        item = self.beam_list.item(row)
        if item is not None:
            item.setText(beam.name)
        return True

    def beams(self) -> list[CouplingBeam]:
        self.store()
        return list(self._beams)


__all__ = ["CouplingBeamsTab"]
