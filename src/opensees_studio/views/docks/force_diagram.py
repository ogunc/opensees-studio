"""Force diagram dock — pick a component (N/V2/V3/M2/M3/T) + scale slider.

Exposes two signals:
- ``componentChanged(component)`` — user picked a different component.
  The host should compute a fresh suggested scale for the new component
  and call :meth:`set_scale_base` so the slider re-centres around it.
- ``changed(component, scale)`` — final per-frame value the renderer
  should use. Fires whenever component, scale spin, or slider changes.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import UnitConverter
from opensees_studio.services.element_forces import ForceComponent
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.theme import set_text_tone


class ForceDiagramView(QWidget):
    """Compact controls for live-updating an element-force diagram."""

    componentChanged = Signal(object)  # ForceComponent
    changed = Signal(object, float)  # (ForceComponent, scale)
    closed = Signal()

    def __init__(self, suggested_scale: float = 1.0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scale_base = max(suggested_scale, 1e-12)
        self._pending_component_change = False
        self._converter = UnitConverter()
        self._build_ui(suggested_scale)
        self._refresh_units_label()

    # ── public API ──────────────────────────────────────────────────
    def set_units(self, converter: UnitConverter) -> None:
        """Show the diagram's numbers in ``converter``'s display units.

        The drawn ribbon keeps its size — the scale is a geometric multiplier
        on the model values — but the colour bar and the point labels are
        converted by the renderer, so the panel says which units it reads.
        """
        self._converter = converter
        self._refresh_units_label()

    def _refresh_units_label(self) -> None:
        component = self.current_component()
        labels = self._converter.labels
        unit = labels.moment if component.is_moment else labels.force
        self._units_label.setText(f"Values in <b>{unit}</b>.")

    def set_scale_base(self, suggested: float) -> None:
        """Replace the slider's reference scale (called when the host
        recomputes auto-scale after a component change). The slider is
        re-centred at midpoint and a fresh ``changed`` signal fires.
        """
        self._scale_base = max(suggested, 1e-12)
        # Update both controls without re-firing each other.
        self._scale_spin.blockSignals(True)
        self._scale_spin.setValue(self._scale_base)
        self._scale_spin.blockSignals(False)
        self._slider.blockSignals(True)
        self._slider.setValue(500)
        self._slider.blockSignals(False)
        # Acknowledge the host's response so the defensive fallback in
        # _on_component_changed doesn't double-fire.
        self._pending_component_change = False
        self._emit_changed()

    def set_note(self, text: str) -> None:
        """Show ``text`` as a warning under the settings, or hide it when empty."""
        self._note.setText(tr("Warning: {text}").format(text=tr(text)) if text else "")
        self._note.setVisible(bool(text))

    def note(self) -> str:
        """The warning on show, "" when none."""
        return "" if self._note.isHidden() else self._note.text()

    def current_component(self) -> ForceComponent:
        return self._component.currentData()

    @property
    def current_scale(self) -> float:
        """The geometric multiplier the renderer is currently using."""
        return self._scale_spin.value()

    # ── UI build ────────────────────────────────────────────────────
    def _build_ui(self, suggested_scale: float) -> None:
        # Under the Project panel the dock is short: its settings scroll instead of
        # raising the window's minimum height past the screen (817 px against 793 at
        # 125 % on a 1536 x 864 screen), which squeezed the Scale field's text.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget(scroll)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        root = QVBoxLayout(body)

        group = QGroupBox("Diagram Settings", self)
        form = QFormLayout(group)

        self._component = QComboBox()
        for comp in ForceComponent:
            self._component.addItem(comp.value, comp)
        form.addRow("Component:", self._component)

        self._scale_spin = FloatField()
        self._scale_spin.setRange(1e-9, 1e9)
        self._scale_spin.setValue(suggested_scale)
        self._scale_spin.setSingleStep(
            suggested_scale * 0.1 if suggested_scale > 0 else 0.01,
        )
        form.addRow("Scale:", self._scale_spin)

        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(1, 1000)
        self._slider.setValue(500)  # midpoint = suggested scale
        form.addRow("", self._slider)

        root.addWidget(group)

        # Which units the numbers on the diagram (colour bar, end labels) read in.
        self._units_label = QLabel("")
        root.addWidget(self._units_label)

        # What the diagram cannot show of the results on screen (an old pushover file).
        self._note = QLabel("")
        self._note.setObjectName("staleResultsNote")
        set_text_tone(self._note, "error")
        self._note.setWordWrap(True)
        self._note.setVisible(False)
        root.addWidget(self._note)

        info = QLabel(
            "Scale auto-adjusts when you switch components. The slider "
            "sweeps 0.01× to 100× of that suggested scale.",
        )
        info.setWordWrap(True)
        root.addWidget(info)

        self._hide_btn = QPushButton("Hide diagram")
        self._hide_btn.clicked.connect(self.closed.emit)
        root.addWidget(self._hide_btn)
        root.addStretch(1)

        # Wiring.
        # Component change is special: we emit `componentChanged` first so
        # the host can recompute the scale base, THEN the host call to
        # set_scale_base() emits the final `changed` signal with the right
        # values. We deliberately don't emit `changed` here on component
        # change to avoid one render with the stale scale.
        self._component.currentIndexChanged.connect(self._on_component_changed)
        self._scale_spin.valueChanged.connect(self._on_spin)
        self._slider.valueChanged.connect(self._on_slider)

        # Push initial render with the suggested scale.
        self._emit_changed()

    # ── slots ───────────────────────────────────────────────────────
    def _on_component_changed(self, _idx: int) -> None:
        comp = self._component.currentData()
        self._refresh_units_label()
        # Mark "we just changed component" so set_scale_base() (called by
        # the host in response) knows it is the authoritative emitter and
        # we don't need the defensive fallback below to also fire.
        self._pending_component_change = True
        self.componentChanged.emit(comp)
        # Defensive: if no host responded by re-emitting via set_scale_base,
        # render with the current scale so the UI isn't dead.
        if self._pending_component_change:
            self._pending_component_change = False
            self._emit_changed()

    def _on_spin(self, value: float) -> None:
        # User typed a value: treat it as the new scale base.
        self._scale_base = max(value, 1e-12)
        self._slider.blockSignals(True)
        self._slider.setValue(500)
        self._slider.blockSignals(False)
        self._emit_changed()

    def _on_slider(self, value: int) -> None:
        # value=500 → factor=1.0; value=1 → 0.01×; value=1000 → 100×.
        factor = 10.0 ** (((value - 500) / 500.0) * 2.0)
        new_scale = self._scale_base * factor
        self._scale_spin.blockSignals(True)
        self._scale_spin.setValue(new_scale)
        self._scale_spin.blockSignals(False)
        self.changed.emit(self._component.currentData(), new_scale)

    def _emit_changed(self) -> None:
        self.changed.emit(self._component.currentData(), self._scale_spin.value())
