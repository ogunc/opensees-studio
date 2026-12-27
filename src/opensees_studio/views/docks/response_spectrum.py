"""Response-spectrum results dock.

Two panels:
- Mass-participation table (per mode: T, f, Γ, M_eff, ratio, Sa(T))
- Spectrum curve (period vs Sa) with markers at each modal period
"""

from __future__ import annotations

from collections.abc import Sequence

import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import ResponseSpectrum, UnitConverter
from opensees_studio.core.number_format import format_number
from opensees_studio.services.result_tables import direction_name
from opensees_studio.services.results import ResponseSpectrumResults
from opensees_studio.views.plot_style import add_legend, axis_label, readable_plot
from opensees_studio.views.table_copy import enable_full_copy, rounded, table_item
from opensees_studio.views.theme import set_text_tone, tone_span


class ResponseSpectrumView(QWidget):
    """Dock: spectrum curve + per-mode contribution table."""

    closed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._results: ResponseSpectrumResults | None = None
        self._spectra: list[ResponseSpectrum | None] = []
        self._converter = UnitConverter()
        self._build_ui()

    # ── public API ──────────────────────────────────────────────────
    def set_units(self, converter: UnitConverter) -> None:
        """Re-plot and re-fill the table in ``converter``'s display units."""
        self._converter = converter
        if self._results is not None:
            self._show_direction()

    def set_results(
        self,
        results: ResponseSpectrumResults | None,
        spectrum: ResponseSpectrum | None,
        others: Sequence[ResponseSpectrum | None] = (),
    ) -> None:
        """Show ``results``; ``spectrum`` is its first direction's, ``others`` the rest's."""
        self._spectra = [spectrum, *others]
        self._results = results
        parts = results.parts() if results is not None else []
        self._direction.blockSignals(True)
        self._direction.clear()
        for part in parts:
            self._direction.addItem(direction_name(part.direction))
        self._direction.blockSignals(False)
        self._direction_row.setVisible(len(parts) > 1)
        self._show_direction()

    def _show_direction(self, *_args: object) -> None:
        results = self._results
        index = max(self._direction.currentIndex(), 0)
        spectrum = self._spectra[index] if index < len(self._spectra) else None
        self._plot.clear()
        self._table.setRowCount(0)
        if results is None:
            self._info.setText("No response-spectrum results loaded.")
            return
        part = results.parts()[index]

        # Spectral accelerations are accelerations: only the length unit differs,
        # so Sa converts with the length factor (and the axis says so).
        accel_unit = f"{self._converter.labels.length}/s²"
        self._plot.setLabel("left", axis_label("Sa", accel_unit))
        self._table.setHorizontalHeaderItem(6, QTableWidgetItem(f"Sa(T) [{accel_unit}]"))

        # ── Spectrum curve ──
        if spectrum is not None:
            import numpy as np

            # Dense interpolation so the spectrum shape reads clearly
            # even with few control points.
            p_arr = np.asarray(spectrum.periods)
            a_arr = np.asarray(spectrum.accelerations) * self._converter.length
            p_dense = np.linspace(p_arr[0], p_arr[-1], 300)
            a_dense = np.interp(p_dense, p_arr, a_arr)
            pen = pg.mkPen("#1f77b4", width=2)
            self._plot.plot(p_dense, a_dense, pen=pen, name="Sa(T)")
            # Original control points.
            self._plot.plot(
                list(spectrum.periods),
                list(a_arr),
                pen=None,
                symbol="s",
                symbolSize=7,
                symbolBrush="#1f77b4",
                symbolPen=None,
                name="Control pts",
            )

            # Modal-period markers — one red dot per mode, offset
            # vertically for duplicate T values so they don't overlap.
            seen_t: dict[float, int] = {}
            for m in part.modes:
                if m.angular_frequency <= 0.0:
                    continue
                sa = m.sa_at_period * self._converter.length
                t_key = round(m.period, 6)
                count = seen_t.get(t_key, 0)
                seen_t[t_key] = count + 1
                # Slight vertical jitter for duplicate periods
                y_offset = count * sa * 0.04
                self._plot.plot(
                    [m.period],
                    [sa + y_offset],
                    pen=None,
                    symbol="o",
                    symbolSize=12,
                    symbolBrush="#d62728",
                    symbolPen=pg.mkPen("#ffffff", width=1),
                    name=f"Mode {m.mode_number}" if count == 0 else None,
                )
                # Small text label right next to the marker.
                txt = pg.TextItem(
                    f"  M{m.mode_number}",
                    color="#d62728",
                    anchor=(0.0, 0.5),
                )
                txt.setPos(m.period, sa + y_offset)
                self._plot.addItem(txt)

        total_mass_ratio = sum(m.mass_ratio for m in part.modes)
        damping = (
            f" (damping {format_number(part.damping_ratio)})"
            if part.damping_ratio is not None
            else ""
        )
        text = (
            f"Case '{results.case_name}' — "
            f"direction {results.direction_label()}, {results.combination} combination{damping}"
            f"{f', eigen solver {results.solver}' if results.solver else ''}. "
            f"Cumulative mass participation: {total_mass_ratio * 100:.1f}%"
        )
        if part.torques:
            torque = sum(t.torque for t in part.torques)
            unit = f"{self._converter.labels.force}·{self._converter.labels.length}"
            value = torque * self._converter.force * self._converter.length
            text += f"<br>Accidental torsion, all floors: {format_number(value)} {unit}"
        for warning in results.warnings:
            text += "<br>" + tone_span(f"Warning: {warning}", "warning")
        self._info.setText(text)

        # ── Mass participation table ──
        self._table.setRowCount(len(part.modes))
        enable_full_copy(self._table)
        for row, m in enumerate(part.modes):
            cells = [
                str(m.mode_number),
                rounded("{}", m.period),
                rounded("{}", m.frequency),
                rounded("{:+.4g}", m.participation_factor),
                rounded("{}", m.effective_mass),
                rounded("{:.2f}", m.mass_ratio * 100),
                rounded("{}", m.sa_at_period * self._converter.length),
            ]
            for col, txt in enumerate(cells):
                item = table_item(txt)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self._table.setItem(row, col, item)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        self._info = QLabel("")
        set_text_tone(self._info, "muted")
        root.addWidget(self._info)

        self._direction = QComboBox()
        self._direction.currentIndexChanged.connect(self._show_direction)
        self._direction_row = QWidget()
        row = QHBoxLayout(self._direction_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel("Direction:"))
        row.addWidget(self._direction)
        row.addStretch(1)
        root.addWidget(self._direction_row)

        splitter = QSplitter(Qt.Orientation.Vertical)
        root.addWidget(splitter, 1)

        pg.setConfigOptions(antialias=True)
        self._plot = readable_plot()
        self._plot.setLabel("left", axis_label("Sa", f"{self._converter.labels.length}/s²"))
        self._plot.setLabel("bottom", axis_label("Period", "s"))
        add_legend(self._plot)
        splitter.addWidget(self._plot)

        self._table = QTableWidget(0, 7)
        self._table.setHorizontalHeaderLabels(
            [
                "Mode",
                "T (s)",
                "f (Hz)",
                "Γ",
                "M_eff",
                "Mass %",
                "Sa(T)",
            ]
        )
        # The Sa(T) header carries the display unit, refreshed by `set_results`.
        self._table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch,
        )
        splitter.addWidget(self._table)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self._hide_btn = QPushButton("Hide")
        self._hide_btn.clicked.connect(self.closed.emit)
        btn_row.addWidget(self._hide_btn)
        root.addLayout(btn_row)
