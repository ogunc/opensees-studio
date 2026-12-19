"""Frame assignment dialogs: section, material, geometric transformation, integration."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import BEAM_INTEGRATION_RULES, GEOM_TRANSF_TYPES
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog


def _start_from_selection(combo: QComboBox, current: set[int], keep_text: str) -> None:
    """Show the selection's own value, so an OK without an edit changes nothing.

    One value: that item is current. Several: an item that keeps each element's
    own comes first and is current (its data is None).
    """
    if len(current) > 1:
        combo.insertItem(0, keep_text, userData=None)
        combo.setCurrentIndex(0)
    elif current:
        index = combo.findData(next(iter(current)))
        if index >= 0:
            combo.setCurrentIndex(index)


class AssignSectionDialog(FittedDialog):
    def __init__(
        self,
        sections: list,  # type: ignore[type-arg]
        n_elements: int,
        parent: QWidget | None = None,
        current: set[int] | None = None,
    ) -> None:
        """``current``: the sections the selected elements have now."""
        super().__init__(parent)
        self.setWindowTitle("Assign Section")
        self._sections = sections
        self._build_ui(n_elements)
        _start_from_selection(self._combo, current or set(), tr("(keep each member's section)"))
        self._update_taper_note()

    def _build_ui(self, n_elements: int) -> None:
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                tr("Apply section to <b>{n}</b> selected frame element(s).").format(n=n_elements)
            )
        )

        if not self._sections:
            layout.addWidget(
                QLabel("<i>No sections defined. Open Define → Section Library first.</i>")
            )

        self._combo = QComboBox()
        for s in self._sections:
            self._combo.addItem(f"#{s.id}  {s.name or '(unnamed)'}  [{s.type}]", userData=s.id)
        layout.addWidget(self._combo)
        self._taper_note = QLabel()
        self._taper_note.setWordWrap(True)
        layout.addWidget(self._taper_note)
        self._combo.currentIndexChanged.connect(self._update_taper_note)
        self._update_taper_note()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._ok_btn.setEnabled(bool(self._sections))

    def _update_taper_note(self) -> None:
        section = next((s for s in self._sections if s.id == self._combo.currentData()), None)
        if getattr(section, "type", "") == "NonprismaticSection":
            count = getattr(section, "subdivisions", 12)
            self._taper_note.setText(
                f"<i>Each selected member will be subdivided into {count} elastic elements.</i>"
            )
        else:
            self._taper_note.setText("")

    def section_id(self) -> int | None:
        """The section to assign; None keeps each element's own."""
        data = self._combo.currentData()
        return None if data is None else int(data)


class AssignMaterialDialog(FittedDialog):
    def __init__(
        self,
        materials: list,  # type: ignore[type-arg]
        n_elements: int,
        parent: QWidget | None = None,
        current: set[int] | None = None,
    ) -> None:
        """``current``: the materials the selected elements have now."""
        super().__init__(parent)
        self.setWindowTitle("Assign Material")
        self._materials = materials
        self._build_ui(n_elements)
        _start_from_selection(self._combo, current or set(), tr("(keep each element's material)"))

    def _build_ui(self, n_elements: int) -> None:
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                tr("Apply material to <b>{n}</b> selected truss/zero-length element(s).").format(
                    n=n_elements
                )
            )
        )

        if not self._materials:
            layout.addWidget(
                QLabel("<i>No materials defined. Open Define → Material Library first.</i>")
            )

        self._combo = QComboBox()
        for m in self._materials:
            self._combo.addItem(f"#{m.id}  {m.name or '(unnamed)'}  [{m.type}]", userData=m.id)
        layout.addWidget(self._combo)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(self._materials))

    def material_id(self) -> int | None:
        """The material to assign; None keeps each element's own."""
        data = self._combo.currentData()
        return None if data is None else int(data)


class AssignGeomTransfDialog(FittedDialog):
    """Pick the ``geomTransf`` (Linear, PDelta, Corotational) for the selected frames."""

    def __init__(
        self,
        n_frames: int,
        ndm: int,
        current: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Geometric Transformation")
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                tr("Apply a geometric transformation to <b>{n}</b> selected frame(s).").format(
                    n=n_frames
                )
            )
        )
        self._combo = QComboBox()
        self._combo.addItems(list(GEOM_TRANSF_TYPES))
        self._combo.setCurrentText(current or "Linear")
        layout.addWidget(self._combo)
        if ndm == 3:
            note = QLabel(
                "vecxz is chosen per element from its axis: (1, 0, 0) for an element "
                "closer to global Z, else (0, 0, 1)."
            )
            note.setWordWrap(True)
            layout.addWidget(note)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(n_frames > 0)

    def transf_type(self) -> str:
        return self._combo.currentText()


class AssignLocalAxesDialog(FittedDialog):
    """Rotate a frame member's local y/z axes about its longitudinal axis."""

    def __init__(
        self,
        n_frames: int,
        ndm: int,
        current: float | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Local Axes")
        self.setProperty(TOPIC_PROPERTY, "assign.local_axes")
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                tr(
                    "Rotate the local y/z axes of <b>{n}</b> selected frame(s) "
                    "about their longitudinal axis."
                ).format(n=n_frames)
            )
        )
        form = QFormLayout()
        self._angle = FloatField()
        self._angle.setRange(-180.0, 180.0)
        self._angle.setDecimals(3)
        self._angle.setSuffix(" °")
        self._angle.setValue(current or 0.0)
        form.addRow("Angle about local x:", self._angle)
        layout.addLayout(form)
        note = QLabel(
            "0° keeps the default orientation. A positive angle follows the right-hand "
            "rule about local x (from end i to end j). A 2D model has a single bending "
            "axis, so only 0° is available there."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        if ndm == 2:
            self._angle.setEnabled(False)
            self._angle.setValue(0.0)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(n_frames > 0)

    def angle(self) -> float:
        """The rotation in degrees; 0 for a 2D model."""
        return 0.0 if not self._angle.isEnabled() else float(self._angle.value())


class AssignBeamIntegrationDialog(FittedDialog):
    """Pick the ``beamIntegration`` rule and point count for force/displacement beam-columns."""

    def __init__(
        self,
        n_frames: int,
        rule: str | None = None,
        points: int | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Beam Integration")
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                tr("Integration of <b>{n}</b> selected force/displacement beam-column(s).").format(
                    n=n_frames
                )
            )
        )
        form = QFormLayout()
        self._rule = QComboBox()
        self._rule.addItems(list(BEAM_INTEGRATION_RULES))
        self._rule.setCurrentText(rule or "Lobatto")
        form.addRow("Rule:", self._rule)
        self._points = QSpinBox()
        self._points.setRange(2, 10)
        self._points.setValue(points or 5)
        form.addRow("Integration points:", self._points)
        layout.addLayout(form)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(n_frames > 0)

    def rule(self) -> str:
        return self._rule.currentText()

    def points(self) -> int:
        return self._points.value()
