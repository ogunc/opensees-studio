"""Design → Steel Frame Check (AISC 360) and Design → Storey Drift Check.

Both dialogs read the results of the cases run in this session (the window's
case results cache) and never run an analysis themselves: a load set whose
cases have no current result is listed and skipped, with the case to run.

The settings (method, Fy, load sets, member overrides, drift limit) are kept
in ``Project.design``; the dialog hands them back and the window stores them
with one undoable command, so OK is the only thing that changes the project.
"""

from __future__ import annotations

from typing import Any, get_args

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core.analysis import ResponseSpectrumCase, StaticCase
from opensees_studio.core.design.settings import (
    DRIFT_PRESETS,
    DesignLoadSet,
    DesignSettings,
    SeismicSystem,
    SteelMemberDesign,
)
from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.units import labels_for
from opensees_studio.services.design_cache import steel_frame_report
from opensees_studio.services.member_steel import default_fu, default_fy
from opensees_studio.services.steel_design import (
    CheckCancelledError,
    DesignReport,
    default_load_sets,
    load_set_label,
)
from opensees_studio.services.steel_drift import storey_drift_check
from opensees_studio.views.design_progress import DesignProgress
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.i18n import tr
from opensees_studio.views.screen_fit import FittedDialog, MessageArea
from opensees_studio.views.table_copy import enable_full_copy, rounded, table_item

_RESULT_COLUMNS = [
    "Element",
    "Shape",
    "Ratio",
    "Status",
    "Governs",
    "Equation",
    "Load set",
    "Station",
    "Notes",
]
#: The sheeted flange of a cold-formed member: label and value; the first leaves it as it is.
_KEEP = "keep"
_SHEETED_CHOICES: tuple[tuple[str, str | None], ...] = (
    ("Unchanged", _KEEP),
    ("No sheeting", None),
    ("On the + side of the local axis", "+"),
    ("On the - side of the local axis", "-"),
)
_FAIL = QColor("#f8d7da")
_SKIP = QColor("#eeeeee")
#: Text on those light tints, in both themes.
_ON_TINT = QColor("#1f2937")


class SteelDesignDialog(FittedDialog):
    """Settings, member overrides and the result table of the steel frame check."""

    def __init__(
        self,
        project: Any,
        results: dict[int, Any],
        *,
        selected_elements: frozenset[int] = frozenset(),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._results = results
        self._selected = sorted(selected_elements)
        settings = project.design or DesignSettings()
        self._members = {m.element_id: m for m in settings.members}
        self._settings = settings
        self._report: DesignReport | None = None
        self.setWindowTitle(tr("Steel Frame Check — {code}").format(code=settings.code))
        self.setProperty(TOPIC_PROPERTY, "design.steel_check")
        self._build_ui()
        self._load_settings(settings)

    # ── ui ──────────────────────────────────────────────────────────
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Frame members whose section is an AISC <b>W, M, S, HP, channel, tee, "
                "equal-leg angle, HSS or pipe</b> shape, a built-up shape or a <b>double "
                "angle</b> (by name, or named below) are checked for tension, compression, "
                "flexure, shear and the H1 interaction, over the results of the load sets "
                "ticked here."
            )
        )
        layout.addWidget(
            QLabel(
                "A member with a <b>cold-formed</b> section (lipped or plain channel, lipped "
                "zee) is checked by AISI S100-16 with the Direct Strength Method; Fy and Fu "
                "are those of the section's material."
            )
        )
        layout.addWidget(
            QLabel(
                "Only <b>steel</b> members are checked: one whose section's material is "
                "concrete or masonry is left out. Fy and Fu are the grade of the shape's "
                "family, else those of the section's steel material, else the values below."
            )
        )
        top = QHBoxLayout()
        form = QFormLayout()
        self._method = QComboBox()
        self._method.addItems(["LRFD", "ASD"])
        form.addRow("Method:", self._method)
        self._code = QComboBox()
        self._code.addItems(["AISC 360-22", "AISC 360-16", "EN 1993-1-1:2022"])
        self._code.setToolTip(
            "Code of the member check. AISC 360-22 is the edition of new projects; 360-16 "
            "keeps the equations of a project checked with it. EN 1993-1-1:2022 (Eurocode 3) checks I and H "
            "shapes and hollow sections with the partial factors γM; the method, Ry, "
            "P-δ and the AISC 341 seismic system do not apply to it."
        )
        form.addRow("Edition:", self._code)
        self._gamma = [FloatField() for _ in range(3)]
        gammas = QHBoxLayout()
        for field, name in zip(self._gamma, ("γM0", "γM1", "γM2"), strict=True):
            field.setRange(0.5, 3.0)
            field.setToolTip(tr("EN 1993-1-1 partial factor {name} (8.1).").format(name=name))
            gammas.addWidget(QLabel(name))
            gammas.addWidget(field)
        form.addRow("Partial factors:", gammas)
        stress = labels_for(self._project.meta.units).stress
        self._fy = FloatField()
        self._fy.setRange(1e-9, 1e15)
        form.addRow(f"Fy [{stress}]:", self._fy)
        self._fu = FloatField()
        self._fu.setRange(1e-9, 1e15)
        form.addRow(f"Fu [{stress}]:", self._fu)
        self._limit = FloatField()
        self._limit.setRange(0.01, 100.0)
        form.addRow("Ratio limit:", self._limit)
        self._p_delta = QCheckBox("Amplify P-δ (B1)")
        self._p_delta.setToolTip(
            "AISC 360 Appendix 8 (A-8-3): amplify the moments of members in compression by B1 "
            "when the analysis includes P-Δ but not the member's own curvature. "
            "Pe1 is taken on 0.8 τb EI."
        )
        form.addRow("", self._p_delta)
        self._seismic = QComboBox()
        self._seismic.addItems(list(get_args(SeismicSystem)))
        self._seismic.setToolTip(
            "AISC 341-22 system: adds the Table D1.1 width-to-thickness check for "
            "the ductility class of its members (SMF/SCBF highly ductile, IMF/OCBF "
            "moderately ductile). R3, OMF, EBF and BRBF are checked against AISC 360 "
            "only."
        )
        form.addRow("Seismic system:", self._seismic)
        self._ry = FloatField()
        self._ry.setRange(0.1, 3.0)
        self._ry.setToolTip("Ry: expected yield stress over the specified one (AISC 341).")
        form.addRow("Ry:", self._ry)
        top.addLayout(form)

        self._load_sets = QListWidget()
        self._load_sets.setMinimumHeight(110)
        top.addWidget(self._load_sets, 1)
        layout.addLayout(top)

        self._overrides = QGroupBox(
            tr("Overrides for the {n} selected member(s)").format(n=len(self._selected))
        )
        over = QFormLayout(self._overrides)
        self._shape = QLineEdit()
        self._shape.setPlaceholderText("from the section's name")
        over.addRow("AISC shape:", self._shape)
        self._k_major = FloatField()
        self._k_major.setRange(0.1, 10.0)
        self._k_major.setValue(1.0)
        over.addRow("K, major axis:", self._k_major)
        self._k_minor = FloatField()
        self._k_minor.setRange(0.1, 10.0)
        self._k_minor.setValue(1.0)
        over.addRow("K, minor axis:", self._k_minor)
        length = labels_for(self._project.meta.units).length
        self._lx = FloatField()
        self._lx.setRange(0.0, 1e9)
        self._lx.setToolTip(
            "Unbraced length for major-axis buckling; 0 = between the bracing points "
            "(Design → Member Classification)."
        )
        over.addRow(f"Lx, major axis [{length}]:", self._lx)
        self._ly = FloatField()
        self._ly.setRange(0.0, 1e9)
        self._ly.setToolTip(
            "Unbraced length for minor-axis buckling; 0 = between the bracing points "
            "(Design → Member Classification)."
        )
        over.addRow(f"Ly, minor axis [{length}]:", self._ly)
        self._lb = FloatField()
        self._lb.setRange(0.0, 1e9)
        self._lb.setToolTip(
            "Unbraced length of the compression flange; 0 = between the bracing points."
        )
        over.addRow(f"Lb (LTB) [{length}]:", self._lb)
        self._lz = FloatField()
        self._lz.setRange(0.0, 1e9)
        self._lz.setToolTip(
            "I-shapes: length between the points braced against twist (AISC 360 E4); 0 = Ly, "
            "or the whole member when a bracing offset is given."
        )
        over.addRow(f"Lz, torsion [{length}]:", self._lz)
        self._offset = FloatField()
        self._offset.setRange(0.0, 1e9)
        self._offset.setToolTip(
            "I-shapes, AISC 360-22 E4(d): distance along the web from the centre of the "
            "section to minor-axis braces that do not hold the twist, such as girts on one "
            "flange. 0 = no offset."
        )
        over.addRow(f"Bracing offset ya [{length}]:", self._offset)
        self._shown_lengths: dict[str, float] = {}
        self._cb = FloatField()
        self._cb.setRange(0.0, 3.0)
        self._cb.setToolTip("0 = from the moment diagram (F1-1). Use 1.0 for a cantilever.")
        over.addRow("Cb, 0 = from the diagram:", self._cb)
        area = labels_for(self._project.meta.units).length
        self._net_area = FloatField()
        self._net_area.setRange(0.0, 1e15)
        self._net_area.setToolTip("Net area An for D2-2 tension rupture; 0 = rupture not checked.")
        over.addRow(f"Net area An [{area}²], 0 = unchecked:", self._net_area)
        self._shear_lag = FloatField()
        self._shear_lag.setRange(0.01, 1.0)
        self._shear_lag.setValue(1.0)
        self._shear_lag.setToolTip("Shear-lag factor U in Ae = U An (D2-2).")
        over.addRow("Shear lag U:", self._shear_lag)
        self._sheeted = QComboBox()
        for label, _value in _SHEETED_CHOICES:
            self._sheeted.addItem(tr(label))
        self._sheeted.setToolTip(
            "Cold-formed members: the flange a sheeting is screwed to, by the side of the "
            "local axis the member bends along about its major axis (local z in a 3D model). "
            "That flange is braced when it is in compression; with it in tension the check "
            "uses Lb, or the R factor of AISI S100 I6.2.1 where it applies."
        )
        over.addRow("Sheeting on the flange:", self._sheeted)
        apply = QPushButton("Apply to the selected members")
        apply.clicked.connect(self._apply_overrides)
        over.addRow(apply)
        self._overrides.setEnabled(bool(self._selected))
        layout.addWidget(self._overrides)

        run_row = QHBoxLayout()
        self._run = QPushButton("Check")
        self._run.clicked.connect(self.run_check)
        run_row.addWidget(self._run)
        self._select_failing = QPushButton("Select failing members")
        self._select_failing.setEnabled(False)
        self._select_failing.clicked.connect(self.accept_and_select)
        run_row.addWidget(self._select_failing)
        self._show_ratios = QPushButton("Show ratios on the model")
        self._show_ratios.setToolTip("Close with OK and paint every member by its governing ratio.")
        self._show_ratios.setEnabled(False)
        self._show_ratios.clicked.connect(self.accept_and_show)
        run_row.addWidget(self._show_ratios)
        run_row.addStretch(1)
        layout.addLayout(run_row)

        self._table = QTableWidget(0, len(_RESULT_COLUMNS))
        self._table.setHorizontalHeaderLabels(_RESULT_COLUMNS)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setMinimumHeight(200)
        layout.addWidget(self._table, 1)

        self._summary = MessageArea()
        layout.addWidget(self._summary)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.select_failing_requested = False
        self.show_ratios_requested = False

    def _load_settings(self, settings: DesignSettings) -> None:
        self._method.setCurrentText(settings.method)
        self._code.setCurrentText(settings.code)
        for field, value in zip(self._gamma, settings.gamma_m, strict=True):
            field.setValue(value)
        units = self._project.meta.units
        self._fy.setValue(settings.fy if settings.fy is not None else default_fy(units))
        self._fu.setValue(settings.fu if settings.fu is not None else default_fu(units))
        self._limit.setValue(settings.ratio_limit)
        self._p_delta.setChecked(settings.p_delta)
        self._seismic.setCurrentText(settings.seismic_system)
        self._ry.setValue(settings.ry)
        chosen = {
            (s.source, s.ref_id) for s in (settings.load_sets or default_load_sets(self._project))
        }
        candidates = [
            DesignLoadSet(source="combination", ref_id=c.id) for c in self._project.combinations
        ] + [
            DesignLoadSet(source="case", ref_id=c.id)
            for c in self._project.analyses
            if isinstance(c, StaticCase | ResponseSpectrumCase)
        ]
        for load_set in candidates:
            label = load_set_label(self._project, load_set)
            if load_set.source == "case" and load_set.ref_id not in self._results:
                label += "  (no result: run it first)"
            item = QListWidgetItem(label)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            on = (load_set.source, load_set.ref_id) in chosen
            item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            item.setData(Qt.ItemDataRole.UserRole, (load_set.source, load_set.ref_id))
            self._load_sets.addItem(item)
        if len(self._selected) == 1 and self._selected[0] in self._members:
            member = self._members[self._selected[0]]
            self._shape.setText(member.shape or "")
            self._k_major.setValue(member.k_major)
            self._k_minor.setValue(member.k_minor)
            self._cb.setValue(member.cb or 0.0)
            self._net_area.setValue(member.net_area or 0.0)
            self._shear_lag.setValue(member.shear_lag)
            values = [value for _label, value in _SHEETED_CHOICES]
            self._sheeted.setCurrentIndex(values.index(member.sheeted_flange))
        # The lengths the selection shares; 0 (automatic) where the members differ.
        for name, field in self._length_fields().items():
            own = {
                getattr(self._members.get(e) or SteelMemberDesign(element_id=e), name)
                for e in self._selected
            }
            shown = (own.pop() or 0.0) if len(own) == 1 else 0.0
            field.setValue(shown)
            self._shown_lengths[name] = shown

    def _length_fields(self) -> dict[str, FloatField]:
        return {
            "length_major": self._lx,
            "length_minor": self._ly,
            "length_ltb": self._lb,
            "length_torsion": self._lz,
            "bracing_offset": self._offset,
        }

    def _apply_overrides(self) -> None:
        shape = self._shape.text().strip() or None
        sheeted = _SHEETED_CHOICES[self._sheeted.currentIndex()][1]
        for element_id in self._selected:
            # What this dialog does not edit (the role, the grade) stays as it is, and
            # so does a length left as shown (each member keeps the one a wizard wrote).
            lengths = {
                name: field.value() or None
                for name, field in self._length_fields().items()
                if field.value() != self._shown_lengths.get(name, 0.0)
            }
            current = self._members.get(element_id) or SteelMemberDesign(element_id=element_id)
            self._members[element_id] = current.model_copy(
                update={
                    "shape": shape,
                    "k_major": self._k_major.value(),
                    "k_minor": self._k_minor.value(),
                    "cb": self._cb.value() or None,
                    "net_area": self._net_area.value() or None,
                    "shear_lag": self._shear_lag.value(),
                }
                | lengths
                | ({} if sheeted == _KEEP else {"sheeted_flange": sheeted})
            )
        self._shown_lengths = {n: f.value() for n, f in self._length_fields().items()}
        self._summary.show_message(f"Overrides set on {len(self._selected)} member(s).")

    # ── what the caller needs ───────────────────────────────────────
    def settings(self) -> DesignSettings:
        """The settings as the dialog shows them (stored by the caller on OK)."""
        chosen: list[DesignLoadSet] = []
        for row in range(self._load_sets.count()):
            item = self._load_sets.item(row)
            if item.checkState() == Qt.CheckState.Checked:
                source, ref_id = item.data(Qt.ItemDataRole.UserRole)
                chosen.append(DesignLoadSet(source=source, ref_id=ref_id))
        default = [(s.source, s.ref_id) for s in default_load_sets(self._project)]
        fy = self._fy.value()
        fu = self._fu.value()
        units = self._project.meta.units
        base = self._project.design or DesignSettings()
        ticked = [(s.source, s.ref_id) for s in chosen]
        # A list stored on purpose stays one, though it is what would be taken by default.
        given = ticked == [(s.source, s.ref_id) for s in base.load_sets]
        same_as_default = ticked == default and not given

        def strength(value: float, stored: float | None, default: float) -> float | None:
            """A value left as it was keeps the way it was stored, given or by default."""
            if stored is not None and value == stored:
                return stored
            return None if abs(value - default) <= 1e-9 * value else value

        members = [
            m
            for _, m in sorted(self._members.items())
            if m != SteelMemberDesign(element_id=m.element_id)
        ]
        return base.model_copy(
            update={
                "method": self._method.currentText(),
                "code": self._code.currentText(),
                "gamma_m": tuple(field.value() for field in self._gamma),
                "fy": strength(fy, base.fy, default_fy(units)),
                "fu": strength(fu, base.fu, default_fu(units)),
                "ratio_limit": self._limit.value(),
                "p_delta": self._p_delta.isChecked(),
                "seismic_system": self._seismic.currentText(),
                "ry": self._ry.value(),
                "load_sets": [] if same_as_default else chosen,
                "members": members,
            }
        )

    def report(self) -> DesignReport | None:
        return self._report

    def failing_elements(self) -> set[int]:
        return {m.element_id for m in self._report.failing} if self._report else set()

    def accept_and_select(self) -> None:
        self.select_failing_requested = True
        self.accept()

    def accept_and_show(self) -> None:
        self.show_ratios_requested = True
        self.accept()

    # ── running ─────────────────────────────────────────────────────
    def run_check(self) -> DesignReport:
        try:
            with DesignProgress(self, tr("Steel Frame Check"), tr("Checking members")) as bar:
                report = steel_frame_report(
                    self._project, self._results, self.settings(), progress=bar
                )
        except CheckCancelledError:
            return self._report or DesignReport()
        self._report = report
        self._table.setRowCount(len(report.members))
        enable_full_copy(self._table)
        for row, member in enumerate(sorted(report.members, key=lambda m: -m.ratio)):
            cells = [
                str(member.element_id),
                member.shape or "—",
                rounded("{:.3f}", member.ratio) if member.status != "not designed" else "",
                member.status,
                member.check,
                member.equation,
                member.load_set,
                rounded("{:.2f}", member.station),
                " ".join(member.notes),
            ]
            for column, text in enumerate(cells):
                item = table_item(text)
                if member.status == "NG":
                    item.setBackground(QBrush(_FAIL))
                    item.setForeground(QBrush(_ON_TINT))
                elif member.status == "not designed":
                    item.setBackground(QBrush(_SKIP))
                    item.setForeground(QBrush(_ON_TINT))
                self._table.setItem(row, column, item)
        self._table.resizeColumnsToContents()
        text = report.summary()
        if report.notes:
            text += " " + " ".join(report.notes)
        self._summary.show_message(
            text, level="warning" if report.failing or report.notes else "info"
        )
        self._select_failing.setEnabled(bool(report.failing))
        self._show_ratios.setEnabled(bool(report.members))
        return report


class DriftCheckDialog(FittedDialog):
    """Amplified storey drift ratios of the current results against a limit."""

    def __init__(
        self, project: Any, results: dict[int, Any], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._results = results
        self.setWindowTitle("Storey Drift Check")
        self.setProperty(TOPIC_PROPERTY, "design.drift_check")
        settings = project.design or DesignSettings()
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Inter-storey drift ratio of each storey, times the amplification, against the "
                "allowable ratio, for every static and response spectrum case with a result."
            )
        )
        form = QFormLayout()
        self._preset = QComboBox()
        self._preset.addItem(tr("Custom"), None)
        for label, values in DRIFT_PRESETS.items():
            self._preset.addItem(label, values)
        self._preset.currentIndexChanged.connect(self._on_preset)
        form.addRow("Code:", self._preset)
        self._limit = FloatField()
        self._limit.setRange(1e-6, 1.0)
        self._limit.setValue(settings.drift_limit)
        form.addRow("Allowable drift ratio:", self._limit)
        self._amplification = FloatField()
        self._amplification.setRange(1e-3, 100.0)
        self._amplification.setValue(settings.drift_amplification)
        self._amplification.setToolTip("Cd / Ie for ASCE 7; 1 when the drifts are design values.")
        form.addRow("Amplification:", self._amplification)
        layout.addLayout(form)
        run = QPushButton("Check")
        run.clicked.connect(self.run_check)
        layout.addWidget(run)
        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(["Case", "Storey", "Drift X", "Drift Y", "Ratio"])
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self._table, 1)
        self._summary = MessageArea()
        layout.addWidget(self._summary)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _on_preset(self) -> None:
        values = self._preset.currentData()
        if values:
            self._limit.setValue(values[0])
            self._amplification.setValue(values[1])

    def settings(self) -> DesignSettings:
        base = self._project.design or DesignSettings()
        return base.model_copy(
            update={
                "drift_limit": self._limit.value(),
                "drift_amplification": self._amplification.value(),
            }
        )

    def run_check(self) -> list[Any]:
        settings = self.settings()
        reports = []
        for case_id in sorted(self._results):
            found = storey_drift_check(self._project, self._results[case_id], settings)
            if found is not None:
                reports.append(found)
        rows = [(report, row) for report in reports for row in report.rows]
        self._table.setRowCount(len(rows))
        enable_full_copy(self._table)
        for k, (report, row) in enumerate(rows):
            drift = [*row.drift, 0.0][:2]
            cells = [
                report.load_set,
                row.storey,
                rounded("{}", drift[0]),
                rounded("{}", drift[1]) if len(row.drift) > 1 else "—",
                rounded("{:.3f}", row.ratio),
            ]
            for column, text in enumerate(cells):
                item = table_item(text)
                if row.ratio > 1.0:
                    item.setBackground(QBrush(_FAIL))
                    item.setForeground(QBrush(_ON_TINT))
                self._table.setItem(k, column, item)
        self._table.resizeColumnsToContents()
        if not self._project.storeys:
            self._summary.show_message(
                "The project has no storeys: define them (Define → Storeys) to check drifts.",
                level="warning",
            )
        elif not reports:
            self._summary.show_message(
                "No static or response spectrum result to check: run a case first.",
                level="warning",
            )
        else:
            worst = max(report.worst for report in reports)
            failing = sum(1 for _, row in rows if row.ratio > 1.0)
            self._summary.show_message(
                f"Largest ratio {worst:.3f}; {failing} storey row(s) over the limit.",
                level="warning" if failing else "info",
            )
        return reports
