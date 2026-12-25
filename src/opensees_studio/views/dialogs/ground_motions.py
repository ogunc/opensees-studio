"""Ground Motions catalog dialog (Define menu, beside Material Tester).

Import acceleration records (format auto-detected, with an explicit
override and a dt field for bare value lists), inspect their metadata
(PGA, D5-95, status), preview the acceleration trace, remove unused
entries and relink a missing or changed file (hash re-checked).

GM-2 additions: a response-spectrum plot (log period axis, Sa in g) of
the selected records with the project's target spectrum overlaid, a
target editor (TBDY 2018 from SDS and SD1, or a user period/Sa table)
and a Scale panel (PGA, Sa(T1), period range) whose Apply writes the
factors to the Path time series backed by the records through one
undoable command. Records are never modified by scaling.

Records enter the project as catalog references (relative path +
content hash) via undoable commands; sample values are never embedded
in ``.osmodel``.
"""

from __future__ import annotations

import contextlib
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.commands import AddTimeSeriesCommand, ReplaceTimeSeriesCommand
from opensees_studio.commands.ground_motions import (
    AddGroundMotionCommand,
    AddSpectrumCommand,
    RelinkGroundMotionCommand,
    RemoveGroundMotionCommand,
    SetGroundMotionUnitsCommand,
    SetSeriesFactorsCommand,
    SetTargetSpectrumCommand,
)
from opensees_studio.core import (
    ASCE_SITE_CLASSES,
    EARTHQUAKE_LEVEL_LABELS,
    EARTHQUAKE_LEVELS,
    RANGE_PRESETS,
    SITE_CLASSES,
    TBDY_RANGE_PRESET,
    TL_DEFAULT,
    ASCEDesignValues,
    ScalingMethod,
    TargetSpectrum,
    asce7_corner_periods,
    asce7_design_values,
    target_to_case_spectrum,
    tbdy2018_corner_periods,
    tbdy2018_design_accelerations,
    tbdy2018_vertical_corner_periods,
)
from opensees_studio.core.nscm import NSCM_IMPORTANCE
from opensees_studio.core.number_format import format_number
from opensees_studio.core.rnc07 import RNC07_REGULARITY_LABELS, RNC07_ZONE_A0
from opensees_studio.viewmodels import ProjectViewModel
from opensees_studio.viewmodels.ground_motion_catalog_vm import (
    FORMAT_CHOICES,
    METHOD_CHOICES,
    PLOT_PERIODS,
    UNIT_CHOICES,
    GroundMotionCatalogViewModel,
    ScalingPreview,
    accel_axis_units,
)
from opensees_studio.views.dialogs.generate_excitation import GenerateExcitationDialog
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.plot_style import TARGET_PEN, add_legend, axis_label, readable_plot
from opensees_studio.views.screen_fit import FittedDialog, MessageArea, scroll_area
from opensees_studio.views.table_copy import enable_full_copy, rounded, table_item

_COLUMNS = ("Name", "dt [s]", "npts", "PGA", "D5-95 [s]", "Units", "Status")

_FILE_FILTER = "Ground-motion records (*.AT2 *.at2 *.acc *.txt *.dat);;All files (*)"
_TABLE_FILTER = "Spectrum tables (*.txt *.csv *.dat);;All files (*)"

_RECORD_PENS = ("#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b", "#e377c2")


_FORMS_MIN_WIDTH = 240
"""Narrowest the forms column gets; below its content width it scrolls sideways."""


class GroundMotionsDialog(FittedDialog):
    """Catalog of the project's ground-motion records."""

    def __init__(self, vm: ProjectViewModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Ground Motions")
        self.setModal(False)
        self.resize(1180, 760)
        self._vm = vm
        self._catalog = GroundMotionCatalogViewModel(vm.project, self._base_dir())
        self._curve: Any | None = None
        self._spectrum_curves: list[Any] = []
        self._target_curve: Any | None = None
        self._scaled_curve: Any | None = None
        self._preview: ScalingPreview | None = None
        self._syncing = False
        self._build_ui()
        self._refresh()
        vm.projectChanged.connect(self._on_project_changed)
        vm.modelMutated.connect(self._refresh)

    @property
    def view_model(self) -> GroundMotionCatalogViewModel:
        return self._catalog

    def _base_dir(self):  # type: ignore[no-untyped-def]
        return self._vm.path.parent if self._vm.path is not None else None

    # ---- construction ------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        controls = QHBoxLayout()
        self._import_btn = QPushButton("&Import…")
        self._import_btn.clicked.connect(self._on_import)
        controls.addWidget(self._import_btn)

        controls.addWidget(QLabel("Format:"))
        self._format = QComboBox()
        for key, label in FORMAT_CHOICES:
            self._format.addItem(tr(label), key)
        self._format.currentIndexChanged.connect(self._on_format_changed)
        self._format.setToolTip("Override the content-based auto-detection for the next import.")
        controls.addWidget(self._format)

        self._dt_label = QLabel("dt [s]:")
        controls.addWidget(self._dt_label)
        self._dt = FloatField()
        self._dt.setRange(1e-6, 10.0)
        self._dt.setSingleStep(0.005)
        self._dt.setValue(0.01)
        self._dt.setToolTip("Sampling interval for a bare value list (single-column import).")
        controls.addWidget(self._dt)
        controls.addStretch(1)
        root.addLayout(controls)

        # Two rows so the dialog fits a narrow screen: importing above, the
        # selected record's units and actions below.
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Units:"))
        self._units = QComboBox()
        for key, label in UNIT_CHOICES:
            self._units.addItem(tr(label), key)
        self._units.setToolTip("Acceleration units of the selected record (needed for scaling).")
        self._units.currentIndexChanged.connect(self._on_units_changed)
        controls.addWidget(self._units)

        controls.addStretch(1)
        self._relink_btn = QPushButton("Re&link…")
        self._relink_btn.clicked.connect(self._on_relink)
        controls.addWidget(self._relink_btn)
        self._remove_btn = QPushButton("&Remove")
        self._remove_btn.clicked.connect(self._on_remove)
        controls.addWidget(self._remove_btn)
        self._generate_btn = QPushButton("&Generate…")
        self._generate_btn.setToolTip(
            "Sine or sine-beat excitation stored as a time series (never as a record)."
        )
        self._generate_btn.clicked.connect(self._on_generate)
        controls.addWidget(self._generate_btn)
        root.addLayout(controls)

        # Refusals, warnings and status stay at the top, outside the scrolling forms.
        self._status = MessageArea()
        root.addWidget(self._status)
        self._scale_warning = MessageArea()
        root.addWidget(self._scale_warning)

        self._table = QTableWidget(0, len(_COLUMNS))
        self._table.setHorizontalHeaderLabels(_COLUMNS)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.itemSelectionChanged.connect(self._on_selection_changed)

        pg.setConfigOptions(antialias=True)
        self._plot = readable_plot()
        self._plot.setLabel("bottom", axis_label("Time", "s"))
        self._plot.setLabel("left", "Acceleration")

        self._spectrum_plot = readable_plot()
        self._spectrum_plot.setLogMode(x=True, y=False)
        self._spectrum_plot.setLabel("bottom", axis_label("Period", "s"))
        self._spectrum_plot.setLabel("left", axis_label("Sa, 5 % damping", "g"))
        add_legend(self._spectrum_plot, offset=(-10, 10))

        # Left: the target, scale and generated-input forms, scrolling on a short or
        # narrow screen. Right: the record table and both plots, resizable against
        # each other.
        forms = QWidget()
        forms_layout = QVBoxLayout(forms)
        forms_layout.setContentsMargins(0, 0, 0, 0)
        forms_layout.addWidget(self._build_target_group())
        forms_layout.addWidget(self._build_scale_group())
        forms_layout.addWidget(self._build_generated_group())
        forms_layout.addStretch(1)
        self._forms_scroll = scroll_area(forms)
        self._forms_scroll.setMinimumWidth(_FORMS_MIN_WIDTH)

        views = QSplitter(Qt.Orientation.Vertical)
        views.addWidget(self._table)
        views.addWidget(self._plot)
        views.addWidget(self._spectrum_plot)
        views.setChildrenCollapsible(False)
        views.setSizes([140, 240, 300])

        body = QSplitter(Qt.Orientation.Horizontal)
        body.addWidget(self._forms_scroll)
        body.addWidget(views)
        body.setChildrenCollapsible(False)
        body.setStretchFactor(0, 0)
        body.setStretchFactor(1, 1)
        body.setSizes([610, 570])
        root.addWidget(body, 1)

        self._on_format_changed()
        self._on_method_changed()

    @staticmethod
    def _spin(lo: float, hi: float, value: float, step: float = 0.1) -> FloatField:
        spin = FloatField()
        spin.setRange(lo, hi)
        spin.setSingleStep(step)
        spin.setValue(value)
        return spin

    def _build_target_group(self) -> QGroupBox:
        group = QGroupBox("Target spectrum [g]")
        form = QFormLayout(group)
        self._target_kind = QComboBox()
        self._target_kind.addItem(tr("TBDY 2018 (SDS, SD1)"), "tbdy2018")
        self._target_kind.addItem(tr("TBDY 2018 (Ss, S1, site class)"), "tbdy2018_site")
        self._target_kind.addItem(tr("ASCE 7-16 (SDS, SD1, TL)"), "asce7_16")
        self._target_kind.addItem(tr("ASCE 7-16 (Ss, S1, site class)"), "asce7_16_site")
        self._target_kind.addItem(tr("RNC-07 Nicaragua (a0, soil, group)"), "rnc07")
        self._target_kind.addItem(tr("NSCM Managua (a0, site class, category)"), "nscm2021")
        self._target_kind.addItem(tr("User table (period, Sa)"), "user")
        self._target_kind.currentIndexChanged.connect(self._on_target_kind_changed)
        form.addRow("Kind:", self._target_kind)
        self._sds = self._spin(0.001, 10.0, 1.0, step=0.05)
        self._sds.setToolTip("Short-period design spectral acceleration from the AFAD TDTH map.")
        form.addRow("SDS [g]:", self._sds)
        self._sd1 = self._spin(0.001, 10.0, 0.4, step=0.05)
        self._sd1.setToolTip("1 s design spectral acceleration from the AFAD TDTH map.")
        form.addRow("SD1 [g]:", self._sd1)
        self._ss = self._spin(0.001, 10.0, 1.0, step=0.05)
        self._ss.setToolTip("Mapped short-period spectral acceleration Ss (AFAD TDTH map).")
        form.addRow("Ss [g]:", self._ss)
        self._s1 = self._spin(0.001, 10.0, 0.3, step=0.05)
        self._s1.setToolTip("Mapped 1 s spectral acceleration S1 (AFAD TDTH map).")
        form.addRow("S1 [g]:", self._s1)
        self._site_class = QComboBox()
        for site in SITE_CLASSES:
            self._site_class.addItem(site, site)
        self._site_class.setCurrentIndex(2)  # ZC
        self._site_class.setToolTip("TBDY 2018 site class (Table 2.1 and 2.2); ZF is refused.")
        form.addRow("Site class:", self._site_class)
        self._level = QComboBox()
        for level in EARTHQUAKE_LEVELS:
            self._level.addItem(tr(EARTHQUAKE_LEVEL_LABELS[level]), level)
        self._level.setCurrentIndex(1)  # DD-2
        self._level.setToolTip("Earthquake level the mapped Ss and S1 were read for (label only).")
        form.addRow("Level:", self._level)
        self._asce_site_class = QComboBox()
        for site in ASCE_SITE_CLASSES:
            self._asce_site_class.addItem(site, site)
        self._asce_site_class.setCurrentIndex(ASCE_SITE_CLASSES.index("D"))
        self._asce_site_class.setToolTip(
            "ASCE 7-16 site class (Table 20.3-1). D is the default when the soil is not "
            "known; F, and E beyond the tables, require a site-specific study (§11.4.8)."
        )
        form.addRow("ASCE site class:", self._asce_site_class)
        self._asce_d_default = QCheckBox("Site class D assumed (soil unknown: Fa >= 1.2)")
        self._asce_d_default.setToolTip(
            "§11.4.3: where D is selected as the default site class, Fa shall not be less "
            "than 1.2. Tick it only when D was assumed rather than determined."
        )
        form.addRow("", self._asce_d_default)
        self._tl = self._spin(0.1, 30.0, TL_DEFAULT, step=0.5)
        self._tl.setToolTip(
            "Long-period transition period TL from the maps of Figs. 22-14 to 22-19 "
            "(4 s to 16 s across the United States)."
        )
        form.addRow("TL [s]:", self._tl)
        self._build_nicaragua_rows(form)
        self._vertical = QCheckBox("Vertical spectrum SaeD (TAD = TA/3, TBD = TB/3)")
        form.addRow("", self._vertical)
        self._derived_label = QLabel("")
        self._derived_label.setWordWrap(True)
        self._derived_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        form.addRow("Derived:", self._derived_label)
        for spin in (self._sds, self._sd1, self._ss, self._s1, self._tl, self._a0, self._reduction):
            spin.valueChanged.connect(self._refresh_derived)
        for combo in (self._nic_zone, self._nic_soil, self._nic_class, self._nic_regularity):
            combo.currentIndexChanged.connect(self._refresh_derived)
        self._nic_reduced.toggled.connect(self._on_target_kind_changed)
        self._site_class.currentIndexChanged.connect(self._refresh_derived)
        self._vertical.toggled.connect(self._refresh_derived)
        self._asce_d_default.toggled.connect(self._refresh_derived)
        # The site class also decides whether the §11.4.3 checkbox applies.
        self._asce_site_class.currentIndexChanged.connect(self._on_target_kind_changed)
        self._table_btn = QPushButton("Import &table…")
        self._table_btn.clicked.connect(self._on_import_table)
        form.addRow("", self._table_btn)
        self._case_btn = QPushButton("Use as &case spectrum")
        self._case_btn.setToolTip(
            "Add the spectrum this form describes to the project as a tabulated response "
            "spectrum, so a response-spectrum analysis case can point at it (a case reads "
            "Sa in the project's acceleration unit; the design spectrum here is in g)."
        )
        self._case_btn.clicked.connect(self._on_use_as_case)
        form.addRow("", self._case_btn)
        self._set_target_btn = QPushButton("Set &target")
        self._set_target_btn.clicked.connect(self._on_set_target)
        form.addRow("", self._set_target_btn)
        self._target_label = QLabel("No target spectrum.")
        self._target_label.setWordWrap(True)
        form.addRow(self._target_label)
        self._on_target_kind_changed()
        return group

    def _build_nicaragua_rows(self, form: QFormLayout) -> None:
        """a0, soil, importance and reduction rows of the RNC-07 and NSCM spectra."""
        self._a0 = self._spin(0.01, 2.0, 0.3, step=0.01)
        self._a0.setToolTip(
            "Peak ground acceleration a0: RNC-07 zone value (A 0.1, B 0.2, C 0.3) or the "
            "Annex C map; NSCM Table 14.2 per municipality (Managua 0.36667)."
        )
        form.addRow("a0 [g]:", self._a0)
        self._nic_zone = QComboBox()
        self._nic_zone.addItem("From a0", None)
        for zone in RNC07_ZONE_A0:
            self._nic_zone.addItem(f"Zone {zone}", zone)
        self._nic_zone.setToolTip("RNC-07 Fig. 2 zone for the soil factor S of Table 2.")
        form.addRow("RNC-07 zone:", self._nic_zone)
        self._nic_soil = QComboBox()
        self._nic_soil.setToolTip(
            "RNC-07 soil type I-III (Art. 25) or NSCM site class A-D (Table 6.3.1). "
            "Type IV and class E need a site-specific spectrum."
        )
        form.addRow("Soil / site class:", self._nic_soil)
        self._nic_class = QComboBox()
        self._nic_class.setToolTip("RNC-07 group (Art. 20) or NSCM risk category (Table 5.2.1).")
        form.addRow("Group / category:", self._nic_class)
        self._nic_reduced = QCheckBox("Reduced design spectrum")
        self._nic_reduced.setToolTip(
            "RNC-07: a / (Ω Q'(T)) with Ω = 2 (Art. 33, Eq. 19). NSCM: A(T) / Ro with the "
            "rising branch of Eq. 6.9-1. A case spectrum applies no reduction of its own."
        )
        form.addRow("", self._nic_reduced)
        self._reduction = self._spin(1.0, 12.0, 2.0, step=0.5)
        self._reduction.setToolTip("RNC-07 ductility factor Q (Art. 21) or NSCM Ro = R ΦP ΦE.")
        form.addRow("Q / Ro:", self._reduction)
        self._nic_regularity = QComboBox()
        for key, label in RNC07_REGULARITY_LABELS.items():
            self._nic_regularity.addItem(label, key)
        form.addRow("RNC-07 regularity:", self._nic_regularity)

    def _fill_nicaragua_choices(self, kind: str) -> None:
        """Soil and importance choices of the code on screen."""
        if getattr(self, "_nic_choices", None) == kind:
            return
        self._nic_choices = kind
        rnc = kind == "rnc07"
        soils = ("I", "II", "III") if rnc else ("A", "B", "C", "D")
        classes = (
            [("A (essential, × 1.5)", "A"), ("B (normal)", "B"), ("C (minor)", "C")]
            if rnc
            else [(f"{c} (I = {NSCM_IMPORTANCE[c]:g})", c) for c in NSCM_IMPORTANCE]
        )
        for combo, items, default in (
            (self._nic_soil, [(s, s) for s in soils], 1 if rnc else 3),
            (self._nic_class, classes, 1),
        ):
            combo.blockSignals(True)
            combo.clear()
            for label, data in items:
                combo.addItem(label, data)
            combo.setCurrentIndex(default)
            combo.blockSignals(False)

    def nicaragua_target(self) -> TargetSpectrum:
        """The RNC-07 / NSCM target the form describes (raises ValueError if refused)."""
        kind = self._target_kind.currentData()
        return self._catalog.build_target_nicaragua(
            kind,
            a0=self._a0.value(),
            soil=self._nic_soil.currentData(),
            importance_class=self._nic_class.currentData(),
            reduction=self._reduction.value() if self._nic_reduced.isChecked() else None,
            regularity=self._nic_regularity.currentData(),
            zone=self._nic_zone.currentData(),
        )

    def _build_scale_group(self) -> QGroupBox:
        group = QGroupBox("Scale selected records (factors go to their time series)")
        outer = QVBoxLayout(group)
        form = QFormLayout()
        self._method = QComboBox()
        for key, label in METHOD_CHOICES:
            self._method.addItem(tr(label), key)
        self._method.currentIndexChanged.connect(self._on_method_changed)
        form.addRow("Method:", self._method)
        self._target_pga = self._spin(0.001, 10.0, 0.4, step=0.05)
        form.addRow("Target PGA [g]:", self._target_pga)
        self._t1 = self._spin(0.01, 20.0, 1.0, step=0.05)
        self._t1.setToolTip("Fundamental period of the structure.")
        form.addRow("T1 [s]:", self._t1)
        self._standard = QComboBox()
        self._standard.addItem(tr("TBDY 2018 (SRSS of a pair)"), "tbdy")
        self._standard.addItem(tr("ASCE 7-16 16.2.3 (maximum direction of a pair)"), "asce7_16")
        self._standard.setToolTip(
            tr(
                "Sets the period range, the floor of the mean spectrum and how a pair's two "
                "components make one spectrum"
            )
        )
        self._standard.currentIndexChanged.connect(self._on_standard_changed)
        form.addRow("Standard:", self._standard)
        preset = TBDY_RANGE_PRESET
        self._range_a = self._spin(0.01, 5.0, preset.a, step=0.05)
        self._range_b = self._spin(0.02, 10.0, preset.b, step=0.05)
        self._alpha = self._spin(0.1, 5.0, preset.alpha, step=0.05)
        self._alpha.setToolTip(
            f"{preset.label}: alpha {preset.alpha:g} for SRSS pairs; "
            "for single components alpha is the engineer's choice."
        )
        form.addRow("Range a, b (x T1):", self._range_a)
        form.addRow("", self._range_b)
        form.addRow("alpha (mean / target floor):", self._alpha)
        self._individual = QCheckBox("Individual factors (shape-fit each, then uniform)")
        form.addRow("", self._individual)
        self._pairs = QCheckBox("Pair consecutive selections as H1, H2")
        form.addRow("", self._pairs)
        outer.addLayout(form)
        buttons = QHBoxLayout()
        self._preview_btn = QPushButton("&Preview")
        self._preview_btn.clicked.connect(self.preview_scaling)
        buttons.addWidget(self._preview_btn)
        self._apply_btn = QPushButton("&Apply")
        self._apply_btn.clicked.connect(self.apply_scaling)
        self._apply_btn.setEnabled(False)
        buttons.addWidget(self._apply_btn)
        buttons.addStretch(1)
        outer.addLayout(buttons)
        self._factors_label = QLabel("")
        self._factors_label.setWordWrap(True)
        outer.addWidget(self._factors_label)
        return group

    def _build_generated_group(self) -> QGroupBox:
        group = QGroupBox("Generated inputs (time series, not records)")
        layout = QVBoxLayout(group)
        self._generated_list = QListWidget()
        self._generated_list.setMinimumHeight(60)
        self._generated_list.itemDoubleClicked.connect(self._on_edit_generated)
        layout.addWidget(self._generated_list, 1)
        self._edit_generated_btn = QPushButton("&Edit…")
        self._edit_generated_btn.clicked.connect(self._on_edit_generated)
        layout.addWidget(self._edit_generated_btn)
        return group

    # ---- state sync ----------------------------------------------------------
    def _on_project_changed(self, *_: object) -> None:
        self._catalog.set_project(self._vm.project, self._base_dir())
        self._refresh()

    def _on_format_changed(self, *_: object) -> None:
        # dt is consumed by single-column imports only; auto-detect may
        # still land on single_column, so keep it editable there too.
        enabled = self._format.currentData() in (None, "single_column")
        self._dt.setEnabled(enabled)
        self._dt_label.setEnabled(enabled)

    def _on_target_kind_changed(self, *_: object) -> None:
        kind = self._target_kind.currentData()
        direct = kind in ("tbdy2018", "asce7_16")
        site = kind in ("tbdy2018_site", "asce7_16_site")
        asce = kind in ("asce7_16", "asce7_16_site")
        direct_widgets: tuple[QWidget, ...] = (self._sds, self._sd1)
        site_widgets: tuple[QWidget, ...] = (self._ss, self._s1, self._site_class, self._level)
        asce_widgets: tuple[QWidget, ...] = (
            self._asce_site_class,
            self._asce_d_default,
            self._tl,
        )
        for widget in direct_widgets:
            widget.setEnabled(direct)
        for widget in site_widgets:
            widget.setEnabled(kind == "tbdy2018_site")
        for widget in asce_widgets:
            widget.setEnabled(asce)
        self._asce_d_default.setEnabled(asce and self._asce_site_class.currentData() == "D")
        nicaragua = kind in ("rnc07", "nscm2021")
        if nicaragua:
            self._fill_nicaragua_choices(kind)
        for widget in (self._a0, self._nic_soil, self._nic_class, self._nic_reduced):
            widget.setEnabled(nicaragua)
        self._reduction.setEnabled(nicaragua and self._nic_reduced.isChecked())
        self._nic_zone.setEnabled(kind == "rnc07")
        self._nic_regularity.setEnabled(kind == "rnc07" and self._nic_reduced.isChecked())
        self._vertical.setEnabled(kind in ("tbdy2018", "tbdy2018_site"))
        self._table_btn.setEnabled(kind == "user")
        self._set_target_btn.setEnabled(direct or site or nicaragua)
        self._refresh_derived()

    def _derived_values(self) -> tuple[float, float] | str:
        """``(SDS, SD1)`` for the current form, or the refusal text."""
        kind = self._target_kind.currentData()
        if kind == "tbdy2018_site":
            try:
                d = tbdy2018_design_accelerations(
                    self._ss.value(), self._s1.value(), self._site_class.currentData()
                )
            except ValueError as exc:
                return str(exc)
            return d.sds, d.sd1
        if kind == "asce7_16_site":
            try:
                values = asce7_design_values(
                    self._ss.value(),
                    self._s1.value(),
                    self._asce_site_class.currentData(),
                    site_class_d_is_default=self._asce_d_default.isChecked(),
                )
            except ValueError as exc:
                return str(exc)
            return values.sds, values.sd1
        return self._sds.value(), self._sd1.value()

    def asce_values(self) -> ASCEDesignValues | None:
        """The ASCE 7-16 derived values for the current form, or None."""
        if self._target_kind.currentData() != "asce7_16_site":
            return None
        try:
            return asce7_design_values(
                self._ss.value(),
                self._s1.value(),
                self._asce_site_class.currentData(),
                site_class_d_is_default=self._asce_d_default.isChecked(),
            )
        except ValueError:
            return None

    def _refresh_derived(self, *_: object) -> None:
        """Read-only SDS, SD1 and corner periods for the current target form."""
        if self._target_kind.currentData() == "user":
            self._derived_label.setText("")
            return
        if self._target_kind.currentData() in ("rnc07", "nscm2021"):
            try:
                target = self.nicaragua_target()
            except ValueError as exc:
                self._derived_label.setText(str(exc))
                return
            corners = ", ".join(f"{format_number(t)}" for t in target.corner_periods())
            peak = float(np.max(target.sa_at(np.linspace(0.0, 4.0, 401))))
            self._derived_label.setText(
                f"{target.describe()}; corner periods {corners} s; peak {format_number(peak)} g"
            )
            return
        derived = self._derived_values()
        if isinstance(derived, str):
            self._derived_label.setText(derived)
            return
        sds, sd1 = derived
        kind = self._target_kind.currentData()
        text = f"SDS = {format_number(sds)} g, SD1 = {format_number(sd1)} g"
        if kind in ("asce7_16", "asce7_16_site"):
            values = self.asce_values()
            if values is not None:
                text += f" (Fa = {format_number(values.fa)}, Fv = {format_number(values.fv)})"
            t0, ts, tl = asce7_corner_periods(sds, sd1, self._tl.value())
            self._derived_label.setText(
                f"{text}; T0 = {format_number(t0)} s, Ts = {format_number(ts)} s, TL = {format_number(tl)} s"
            )
            return
        if kind == "tbdy2018_site":
            d = tbdy2018_design_accelerations(
                self._ss.value(), self._s1.value(), self._site_class.currentData()
            )
            text += f" (Fs = {format_number(d.fs)}, F1 = {format_number(d.f1)})"
        if self._vertical.isChecked():
            tad, tbd, tld = tbdy2018_vertical_corner_periods(sds, sd1)
            text += f"; TAD = {format_number(tad)} s, TBD = {format_number(tbd)} s, TLD = {format_number(tld)} s"
        else:
            ta, tb = tbdy2018_corner_periods(sds, sd1)
            text += f"; TA = {format_number(ta)} s, TB = {format_number(tb)} s, TL = 6 s"
        self._derived_label.setText(text)

    def derived_text(self) -> str:
        """The read-only derived SDS, SD1 and corner-period line of the target editor."""
        return self._derived_label.text()

    def scale_warning_text(self) -> str:
        """The warning shown under the scaling factors (empty when none)."""
        return self._scale_warning.text()

    def _on_method_changed(self, *_: object) -> None:
        method = self._method.currentData()
        self._target_pga.setEnabled(method == "pga")
        self._t1.setEnabled(method != "pga")
        for w in (self._range_a, self._range_b, self._alpha, self._individual, self._pairs):
            w.setEnabled(method == "period_range")
        self._clear_preview()

    def _show_scale_warning(self, warnings: list[str]) -> None:
        self._scale_warning.show_message("\n".join(warnings), "warning")

    def _clear_preview(self) -> None:
        self._show_scale_warning([])
        self._preview = None
        self._apply_btn.setEnabled(False)
        self._factors_label.setText("")
        if self._scaled_curve is not None:
            with contextlib.suppress(Exception):
                self._spectrum_plot.removeItem(self._scaled_curve)
            self._scaled_curve = None

    def selected_record(self):  # type: ignore[no-untyped-def]
        row = self._table.currentRow()
        records = self._catalog.records()
        return records[row] if 0 <= row < len(records) else None

    def selected_records(self) -> list:  # type: ignore[type-arg]
        """Selected catalog entries in row order (multi-selection)."""
        records = self._catalog.records()
        rows = sorted({index.row() for index in self._table.selectionModel().selectedRows()})
        return [records[r] for r in rows if 0 <= r < len(records)]

    def select_records(self, record_ids: list[int]) -> None:
        """Select the rows of ``record_ids`` (clearing any other selection)."""
        model = self._table.selectionModel()
        model.clearSelection()
        wanted = set(record_ids)
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        for row, rec in enumerate(self._catalog.records()):
            if rec.id in wanted:
                index = self._table.model().index(row, 0)
                model.select(index, flags)
                model.setCurrentIndex(index, QItemSelectionModel.SelectionFlag.NoUpdate)
        self._on_selection_changed()

    def status_text(self) -> str:
        return self._status.text()

    def _set_status(self, text: str, level: str = "info") -> None:
        self._status.show_message(text, level)

    def _refresh(self, *_: object) -> None:
        self._catalog.set_project(self._vm.project, self._base_dir())
        selected = self._table.currentRow()
        records = self._catalog.records()
        self._table.setRowCount(len(records))
        enable_full_copy(self._table)
        for row, rec in enumerate(records):
            md = self._catalog.metadata_for(rec)
            cells = (
                rec.name or str(rec.id),
                rounded("{:g}", rec.dt),
                str(rec.npts),
                rounded("{}", md.pga) if md else "-",
                rounded("{}", md.d5_95) if md else "-",
                rec.accel_units,
                rec.status,
            )
            for col, text in enumerate(cells):
                item = table_item(text)
                if col > 0:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self._table.setItem(row, col, item)
        self._table.resizeColumnsToContents()
        if 0 <= selected < len(records) and not self._table.selectionModel().selectedRows():
            self._table.selectRow(selected)
        self._refresh_target_label()
        self._refresh_generated_list()
        self._on_selection_changed()

    def _refresh_generated_list(self) -> None:
        current = self.selected_generated_id()
        self._generated_list.clear()
        for ts in self._catalog.generated_series():
            kind = ts.generator.get("kind", ts.type) if ts.generator else ts.type
            detail = "Trig" if ts.type == "Trig" else f"{len(getattr(ts, 'values', []))} pts"
            self._generated_list.addItem(f"#{ts.id} {ts.name or kind} ({kind}, {detail})")
            self._generated_list.item(self._generated_list.count() - 1).setData(
                Qt.ItemDataRole.UserRole, ts.id
            )
            if ts.id == current:
                self._generated_list.setCurrentRow(self._generated_list.count() - 1)
        self._edit_generated_btn.setEnabled(self._generated_list.count() > 0)

    def selected_generated_id(self) -> int | None:
        item = self._generated_list.currentItem() if hasattr(self, "_generated_list") else None
        return None if item is None else int(item.data(Qt.ItemDataRole.UserRole))

    def select_generated(self, series_id: int) -> None:
        for row in range(self._generated_list.count()):
            if int(self._generated_list.item(row).data(Qt.ItemDataRole.UserRole)) == series_id:
                self._generated_list.setCurrentRow(row)
                return

    def _refresh_target_label(self) -> None:
        target = self._catalog.active_target()
        self._target_label.setText(
            "No target spectrum." if target is None else f"Active: {target.describe()}"
        )

    def _on_selection_changed(self, *_: object) -> None:
        rec = self.selected_record()
        self._relink_btn.setEnabled(rec is not None)
        self._remove_btn.setEnabled(rec is not None)
        self._units.setEnabled(rec is not None)
        self._syncing = True
        try:
            if rec is not None:
                self._units.setCurrentIndex(max(0, self._units.findData(rec.accel_units)))
        finally:
            self._syncing = False
        self._plot_record(rec)
        self._clear_preview()
        self._plot_spectra(self.selected_records())

    def _on_units_changed(self, *_: object) -> None:
        if self._syncing:
            return
        rec = self.selected_record()
        units = self._units.currentData()
        if rec is None or units is None or units == rec.accel_units:
            return
        self._vm.apply_command(SetGroundMotionUnitsCommand(self._vm, rec.id, units))
        self._set_status(f"'{rec.name}' units set to {units}.")

    def set_selected_units(self, units: str) -> None:
        """Set the selected record's acceleration units (undoable)."""
        self._units.setCurrentIndex(max(0, self._units.findData(units)))

    # ---- spectra ---------------------------------------------------------------
    def _plot_spectra(self, records: list) -> None:  # type: ignore[type-arg]
        for curve in self._spectrum_curves:
            with contextlib.suppress(Exception):
                self._spectrum_plot.removeItem(curve)
        self._spectrum_curves = []
        if self._target_curve is not None:
            with contextlib.suppress(Exception):
                self._spectrum_plot.removeItem(self._target_curve)
            self._target_curve = None
        problems: list[str] = []
        for i, rec in enumerate(records):
            try:
                spectrum = self._catalog.spectrum_for(rec)
            except ValueError as exc:
                problems.append(str(exc))
                continue
            pen = pg.mkPen(_RECORD_PENS[i % len(_RECORD_PENS)], width=1.5)
            self._spectrum_curves.append(
                self._spectrum_plot.plot(spectrum.periods, spectrum.sa, pen=pen, name=rec.name)
            )
        target = self._catalog.active_target()
        if target is not None:
            # A vertical TBDY target is NaN beyond TLD: draw only the defined part.
            target_sa = target.sa_at(PLOT_PERIODS)
            defined = np.isfinite(target_sa)
            self._target_curve = self._spectrum_plot.plot(
                PLOT_PERIODS[defined],
                target_sa[defined],
                pen=pg.mkPen(TARGET_PEN, width=2, style=Qt.PenStyle.DashLine),
                name="Target",
            )
        self._spectrum_plot.enableAutoRange()
        if problems:
            self._set_status(" ".join(problems), "error")

    def spectrum_curve_count(self) -> int:
        """Record curves plus the target overlay (the scaled mean is separate)."""
        return len(self._spectrum_curves) + (1 if self._target_curve is not None else 0)

    def spectrum_curve_data(self) -> list[tuple[Any, Any]]:
        return [c.getData() for c in self._spectrum_curves]

    def _plot_record(self, rec) -> None:  # type: ignore[no-untyped-def]
        if self._curve is not None:
            with contextlib.suppress(Exception):
                self._plot.removeItem(self._curve)
            self._curve = None
        if rec is None:
            return
        values = self._catalog.values_for(rec)
        if values is None:
            self._set_status(
                f"'{rec.name}': cannot read {rec.source_path} (status: {rec.status}).", "error"
            )
            return
        times = [i * rec.dt for i in range(len(values))]
        self._plot.setLabel("left", axis_label("Acceleration", accel_axis_units(rec.accel_units)))
        self._curve = self._plot.plot(times, values, pen=pg.mkPen("#1f77b4", width=1))
        self._plot.enableAutoRange()

    def curve_data(self) -> tuple[Any, Any] | None:
        """The plotted (time, acceleration) arrays, or None when empty."""
        return self._curve.getData() if self._curve is not None else None

    # ---- actions ---------------------------------------------------------------
    def _on_import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import ground-motion record", "", _FILE_FILTER)
        if not path:
            return
        self.import_file(path)

    def import_file(self, path: str) -> bool:
        """Import ``path`` with the current format override; True on success."""
        if self._vm.project is None:
            return False
        try:
            record = self._catalog.build_import(
                path,
                format=self._format.currentData(),
                dt=self._dt.value(),
            )
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Import failed", str(exc))
            self._set_status(f"Import failed: {exc}", "error")
            return False
        self._vm.apply_command(AddGroundMotionCommand(self._vm, record))
        self._set_status(f"Imported '{record.name}' ({record.npts} points, dt {record.dt:g}).")
        self._select_record(record.id)
        return True

    def _on_relink(self) -> None:
        rec = self.selected_record()
        if rec is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, f"Relink '{rec.name}'", "", _FILE_FILTER)
        if not path:
            return
        self.relink_selected(path)

    def relink_selected(self, path: str) -> bool:
        """Relink the selected record to ``path``; True on success."""
        rec = self.selected_record()
        if rec is None:
            return False
        try:
            relinked, values = self._catalog.build_relink(rec, path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Relink failed", str(exc))
            self._set_status(f"Relink failed: {exc}", "error")
            return False
        self._vm.apply_command(RelinkGroundMotionCommand(self._vm, relinked, values))
        self._set_status(f"Relinked '{relinked.name}' to {relinked.source_path}.")
        self._select_record(relinked.id)
        return True

    def remove_selected(self) -> bool:
        """Remove the selected record; refused while a series uses it."""
        rec = self.selected_record()
        if rec is None:
            return False
        in_use = self._catalog.series_using(rec.id)
        if in_use:
            QMessageBox.warning(
                self,
                "Record in use",
                f"'{rec.name}' is used by time series {in_use}. "
                "Remove or relink those series first.",
            )
            return False
        self._vm.apply_command(RemoveGroundMotionCommand(self._vm, rec.id))
        self._set_status(f"Removed '{rec.name}'.")
        return True

    def _on_remove(self) -> None:
        self.remove_selected()

    # ---- target spectrum -----------------------------------------------------
    def _on_set_target(self) -> None:
        vertical = self._vertical.isChecked()
        kind = self._target_kind.currentData()
        if kind == "asce7_16_site":
            self.set_target_asce_site(
                self._ss.value(),
                self._s1.value(),
                self._asce_site_class.currentData(),
                self._asce_d_default.isChecked(),
                self._tl.value(),
            )
        elif kind == "asce7_16":
            self.set_target_asce_direct(self._sds.value(), self._sd1.value(), self._tl.value())
        elif kind in ("rnc07", "nscm2021"):
            self._apply_target(self.nicaragua_target)
        elif kind == "tbdy2018_site":
            self.set_target_tbdy_site(
                self._ss.value(),
                self._s1.value(),
                self._site_class.currentData(),
                self._level.currentData(),
                vertical=vertical,
            )
        else:
            self.set_target_tbdy(self._sds.value(), self._sd1.value(), vertical=vertical)

    def _apply_target(self, build) -> bool:  # type: ignore[no-untyped-def]
        try:
            spectrum = build()
        except ValueError as exc:
            QMessageBox.warning(self, "Target spectrum", str(exc))
            self._set_status(f"Target rejected: {exc}", "error")
            return False
        self._vm.apply_command(SetTargetSpectrumCommand(self._vm, spectrum))
        self._set_status(f"Target set: {spectrum.describe()}.")
        return True

    def set_target_tbdy(self, sds: float, sd1: float, *, vertical: bool = False) -> bool:
        """Make a TBDY 2018 spectrum (horizontal or vertical) the project's target (undoable)."""
        return self._apply_target(
            lambda: self._catalog.build_target_tbdy(sds, sd1, vertical=vertical)
        )

    def set_target_tbdy_site(
        self,
        ss: float,
        s1: float,
        site_class: str,
        earthquake_level: str | None = None,
        *,
        vertical: bool = False,
    ) -> bool:
        """Make a TBDY 2018 spectrum from Ss, S1 and the site class the target (undoable)."""
        return self._apply_target(
            lambda: self._catalog.build_target_tbdy_site(
                ss, s1, site_class, earthquake_level, vertical=vertical
            )
        )

    def set_target_asce_site(
        self,
        ss: float,
        s1: float,
        site_class: str,
        site_class_is_default: bool = False,
        tl: float = TL_DEFAULT,
    ) -> bool:
        """Make an ASCE 7-16 spectrum from Ss, S1, the site class and TL (undoable)."""
        return self._apply_target(
            lambda: self._catalog.build_target_asce(
                ss=ss,
                s1=s1,
                site_class=site_class,
                tl=tl,
                site_class_is_default=site_class_is_default,
            )
        )

    def set_target_asce_direct(self, sds: float, sd1: float, tl: float = TL_DEFAULT) -> bool:
        """Make an ASCE 7-16 spectrum from SDS, SD1 and TL the user already has."""
        return self._apply_target(lambda: self._catalog.build_target_asce(sds=sds, sd1=sd1, tl=tl))

    def current_target(self) -> TargetSpectrum | None:
        """The target spectrum the form describes right now, or None if it refuses.

        Built without touching the project: it is what the *case spectrum* button
        converts, and what the derivation line describes.
        """
        kind = self._target_kind.currentData()
        try:
            if kind == "asce7_16_site":
                return self._catalog.build_target_asce(
                    ss=self._ss.value(),
                    s1=self._s1.value(),
                    site_class=self._asce_site_class.currentData(),
                    tl=self._tl.value(),
                    site_class_is_default=self._asce_d_default.isChecked(),
                )
            if kind == "asce7_16":
                return self._catalog.build_target_asce(
                    sds=self._sds.value(), sd1=self._sd1.value(), tl=self._tl.value()
                )
            if kind == "tbdy2018_site":
                return self._catalog.build_target_tbdy_site(
                    self._ss.value(),
                    self._s1.value(),
                    self._site_class.currentData(),
                    self._level.currentData(),
                    vertical=self._vertical.isChecked(),
                )
            if kind in ("rnc07", "nscm2021"):
                return self.nicaragua_target()
            if kind == "tbdy2018":
                return self._catalog.build_target_tbdy(
                    self._sds.value(), self._sd1.value(), vertical=self._vertical.isChecked()
                )
        except ValueError:
            return None
        return self._catalog.active_target()

    def _on_use_as_case(self) -> None:
        """Turn the spectrum on screen into the project's case spectrum."""
        target = self.current_target()
        if target is None:
            QMessageBox.warning(
                self,
                "Case spectrum",
                "This form does not describe a spectrum yet: check the values, or import "
                "a table first.",
            )
            return
        project = self._vm.project
        if project is None:  # pragma: no cover - the dialog needs a project to exist
            return
        spectrum = target_to_case_spectrum(
            target,
            project.next_spectrum_id(),
            units=project.meta.units,
            name=target.name,
        )
        self._vm.apply_command(AddSpectrumCommand(self._vm, spectrum))
        self._set_status(
            f"Case spectrum #{spectrum.id} added: {len(spectrum.periods)} points, Sa in the "
            "project's acceleration unit."
        )

    def _on_import_table(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import target spectrum table", "", _TABLE_FILTER
        )
        if path:
            self.set_target_table(path)

    def set_target_table(self, path: str) -> bool:
        """Make a user period/Sa table the project's target (undoable)."""
        try:
            spectrum = self._catalog.build_target_user(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Target spectrum", str(exc))
            self._set_status(f"Target table rejected: {exc}", "error")
            return False
        self._vm.apply_command(SetTargetSpectrumCommand(self._vm, spectrum))
        self._set_status(f"Target set: {spectrum.describe()}.")
        return True

    # ---- scaling -----------------------------------------------------------------
    def _on_standard_changed(self) -> None:
        """Put the chosen standard's range, floor and pairing in the form."""
        preset, _combine = RANGE_PRESETS[self._standard.currentData()]
        self._range_a.setValue(preset.a)
        self._range_b.setValue(preset.b)
        self._alpha.setValue(preset.alpha)
        if self._standard.currentData() == "asce7_16":
            self._pairs.setChecked(True)

    def preview_scaling(self) -> ScalingPreview | None:
        """Compute factors for the selected records; None with the reason shown."""
        self._clear_preview()
        method: ScalingMethod = self._method.currentData()
        ids = [rec.id for rec in self.selected_records()]
        try:
            preview = self._catalog.preview_scaling(
                method,
                ids,
                target_pga=self._target_pga.value(),
                t1=self._t1.value(),
                a=self._range_a.value(),
                b=self._range_b.value(),
                alpha=self._alpha.value(),
                individual=self._individual.isChecked(),
                pair_consecutive=self._pairs.isChecked(),
                standard=self._standard.currentData(),
            )
        except (KeyError, ValueError) as exc:
            self._set_status(f"Scaling refused: {exc}", "error")
            return None
        self._preview = preview
        names = {rec.id: rec.name for rec in self._catalog.records()}
        lines = [
            f"{names.get(rid, rid)}: k = {format_number(k)}" for rid, k in preview.factors.items()
        ]
        if preview.series_factors:
            lines.append(
                "Series factors: "
                + ", ".join(
                    f"#{sid} = {format_number(f)}" for sid, f in preview.series_factors.items()
                )
            )
        if preview.unbacked:
            lines.append(
                "No time series is backed by record(s) "
                + ", ".join(names.get(rid, str(rid)) for rid in preview.unbacked)
                + "; nothing to write for them."
            )
        self._factors_label.setText("\n".join(lines))
        self._show_scale_warning(preview.warnings)
        self._set_status(preview.summary)
        if preview.periods is not None and preview.scaled_mean_sa is not None:
            self._scaled_curve = self._spectrum_plot.plot(
                preview.periods,
                preview.scaled_mean_sa,
                pen=pg.mkPen("#ffd700", width=2, style=Qt.PenStyle.DotLine),
                name="Scaled mean",
            )
        self._apply_btn.setEnabled(bool(preview.series_factors))
        return preview

    def apply_scaling(self) -> bool:
        """Write the previewed factors to the series through one undoable command."""
        preview = self._preview
        if preview is None:
            preview = self.preview_scaling()
        if preview is None or not preview.series_factors:
            return False
        self._vm.apply_command(
            SetSeriesFactorsCommand(
                self._vm, preview.series_factors, f"Scale ground motions ({preview.method})"
            )
        )
        self._set_status(
            f"Applied factors to time series {sorted(preview.series_factors)}. {preview.summary}"
        )
        return True

    # ---- generated inputs ------------------------------------------------------
    def generator_dialog(self, series_id: int | None = None) -> GenerateExcitationDialog:
        """The generator sub-dialog, blank or loaded with the stored parameters of a series."""
        existing = None
        if series_id is not None and self._vm.project is not None:
            existing = next(ts for ts in self._vm.project.time_series if ts.id == series_id)
        return GenerateExcitationDialog(self._catalog, existing=existing, parent=self)

    def apply_generator(self, dialog: GenerateExcitationDialog) -> bool:
        """Add (or replace) the generated series through one undoable command."""
        try:
            ts = dialog.time_series()
        except ValueError as exc:
            QMessageBox.warning(self, "Generate excitation", str(exc))
            return False
        if dialog._existing is None:
            self._vm.apply_command(AddTimeSeriesCommand(self._vm, ts))
            self._set_status(f"Added generated time series #{ts.id} '{ts.name}'.")
        else:
            self._vm.apply_command(ReplaceTimeSeriesCommand(self._vm, ts))
            self._set_status(f"Updated generated time series #{ts.id} '{ts.name}'.")
        self.select_generated(ts.id)
        return True

    def _run_generator(self, series_id: int | None) -> None:
        dialog = self.generator_dialog(series_id)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.apply_generator(dialog)

    def _on_generate(self) -> None:
        self._run_generator(None)

    def _on_edit_generated(self, *_: object) -> None:
        series_id = self.selected_generated_id()
        if series_id is not None:
            self._run_generator(series_id)

    def _select_record(self, record_id: int) -> None:
        for row, rec in enumerate(self._catalog.records()):
            if rec.id == record_id:
                self._table.selectRow(row)
                return
