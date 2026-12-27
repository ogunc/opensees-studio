"""Forms for analysis case parameters.

Same pattern as material/section forms: a tiny widget per case type,
exposing ``populate(case)`` and ``read(id)``. Pattern selection uses
a multi-select list filtered to the project's existing patterns.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QWidget,
)

from opensees_studio.core import (
    NUMBERERS,
    SYSTEM_NOTES,
    SYSTEMS,
    AnalysisCase,
    BucklingCase,
    ConstructionStage,
    IdaCase,
    InfluenceLineCase,
    LoadPattern,
    ModalCase,
    PushoverCase,
    ResponseSpectrumCase,
    SpectrumDirection,
    StagedCase,
    StaticCase,
    TransientCase,
)
from opensees_studio.core.analysis import (
    ALGORITHMS,
    CONSTRAINT_HANDLERS,
    DEFAULT_IDA_FACTORS,
    EXPLICIT_INTEGRATORS,
    NORM_TESTS,
    STATIC_INTEGRATORS,
    TEST_NORMS,
    TESTS,
    TRANSIENT_INTEGRATORS,
    TRANSIENT_PARAMS,
    Axle,
    transient_case_problem,
)
from opensees_studio.core.modal import (
    SOLVER_ARPACK,
    SOLVER_AUTO,
    SOLVER_DENSE,
    dense_eigen_max_free_dof,
)
from opensees_studio.views.float_field import FloatField, format_float
from opensees_studio.views.i18n import tr
from opensees_studio.views.table_copy import table_item
from opensees_studio.views.unverified_mark import add_mark


# ─────────────────────────── helpers ───────────────────────────
def _spin(
    default: float = 0.0,
    *,
    minimum: float = -1e15,
    maximum: float = 1e15,
    step: float = 1.0,
) -> FloatField:
    sb = FloatField()
    sb.setRange(minimum, maximum)
    sb.setSingleStep(step)
    sb.setValue(default)
    return sb


def _note(text: str) -> QLabel:
    """A word-wrapped hint row, so a long note never widens the form."""
    label = QLabel(text)
    label.setWordWrap(True)
    return label


def _int_spin(default: int = 1, minimum: int = 1, maximum: int = 1000000) -> QSpinBox:
    sb = QSpinBox()
    sb.setRange(minimum, maximum)
    sb.setValue(default)
    return sb


def _make_pattern_picker(patterns: list[LoadPattern]) -> QListWidget:
    """A multi-select list of pattern ids (their labels)."""
    lst = QListWidget()
    lst.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
    lst.setMaximumHeight(120)
    for p in patterns:
        item = QListWidgetItem(f"#{p.id}  {p.name or '(unnamed)'}  [{p.type}]")
        item.setData(Qt.ItemDataRole.UserRole, p.id)
        lst.addItem(item)
    return lst


def _make_analysis_picker(cases: list[AnalysisCase], *, only_static: bool = False) -> QListWidget:
    """A multi-select list of analysis-case ids (their labels)."""
    lst = QListWidget()
    lst.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
    lst.setMaximumHeight(120)
    lst.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
    lst.setToolTip("Select Static cases. Drag rows to set their execution order.")
    for case in cases:
        if only_static and not isinstance(case, StaticCase):
            continue
        item = QListWidgetItem(f"#{case.id}  {case.name or '(unnamed)'}  [{case.type}]")
        item.setData(Qt.ItemDataRole.UserRole, case.id)
        lst.addItem(item)
    return lst


def _selected_pattern_ids(picker: QListWidget) -> list[int]:
    return [item.data(Qt.ItemDataRole.UserRole) for item in picker.selectedItems()]


def _select_pattern_ids(picker: QListWidget, ids: list[int]) -> None:
    wanted = set(ids)
    present = {picker.item(i).data(Qt.ItemDataRole.UserRole) for i in range(picker.count())}
    for pid in ids:
        if pid not in present:
            item = QListWidgetItem(f"#{pid} [Missing pattern]")
            item.setData(Qt.ItemDataRole.UserRole, pid)
            picker.addItem(item)
    for i in range(picker.count()):
        item = picker.item(i)
        item.setSelected(item.data(Qt.ItemDataRole.UserRole) in wanted)


def _selected_case_ids(picker: QListWidget) -> list[int]:
    return [item.data(Qt.ItemDataRole.UserRole) for item in picker.selectedItems()]


def _select_case_ids(picker: QListWidget, ids: list[int]) -> None:
    # Keep saved execution order, including missing IDs so Apply cannot silently drop them.
    for position, cid in enumerate(ids):
        row = next(
            (
                i
                for i in range(picker.count())
                if picker.item(i).data(Qt.ItemDataRole.UserRole) == cid
            ),
            None,
        )
        if row is None:
            item = QListWidgetItem(f"#{cid} [Missing or non-Static case]")
            item.setData(Qt.ItemDataRole.UserRole, cid)
        else:
            item = picker.takeItem(row)
        picker.insertItem(position, item)
        item.setSelected(True)


# ─────────────────────────── base ───────────────────────────
class CaseFormBase(QWidget):
    type_label: str = "Analysis case"
    # Created by the stepped forms (Static, Transient, Pushover); Modal and
    # Response Spectrum never call _update_algorithm_args.
    _algorithm: QComboBox
    _algorithm_args: QComboBox

    def __init__(
        self,
        patterns: list[LoadPattern],
        analyses: list[AnalysisCase],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._case_id: int | None = None
        self._patterns = patterns
        self._analyses = analyses
        self._layout = QFormLayout(self)
        self._name_edit = QLineEdit()
        self._layout.addRow("Name:", self._name_edit)
        add_mark(self)

    def populate(self, case: AnalysisCase) -> None:
        self._case_id = case.id
        self._name_edit.setText(case.name)
        self._populate_specific(case)

    def _update_algorithm_args(self) -> None:
        offered = self._algorithm.currentText() in ("Newton", "ModifiedNewton")
        self._algorithm_args.setEnabled(offered)
        if not offered:
            self._algorithm_args.setCurrentIndex(0)

    def _populate_specific(self, case: AnalysisCase) -> None: ...

    def read(self, case_id: int | None = None) -> AnalysisCase:
        cid = self._case_id if self._case_id is not None else case_id
        if cid is None:
            raise ValueError("Case id required.")
        return self._read_specific(cid)

    def _read_specific(self, case_id: int) -> AnalysisCase:
        raise NotImplementedError


# ─────────────────────────── Static ───────────────────────────
class _SolverRows:
    """Numberer and system rows shared by the stepped case forms."""

    def __init__(self, layout: QFormLayout) -> None:
        self.numberer = QComboBox()
        self.numberer.addItems(list(NUMBERERS))
        self.numberer.setCurrentText("RCM")
        self.system = QComboBox()
        for name in SYSTEMS:
            self.system.addItem(name)
            note = SYSTEM_NOTES.get(name)
            if note:
                self.system.setItemData(
                    self.system.count() - 1, f"{name}: {note}", Qt.ItemDataRole.ToolTipRole
                )
        self.system.setCurrentText("BandGeneral")
        layout.addRow("Numberer:", self.numberer)
        layout.addRow("System:", self.system)

    def add_norm(self, layout: QFormLayout, test: QComboBox) -> None:
        """The convergence norm row, under ``test``: enabled for the tests that take a norm."""
        self.norm = QComboBox()
        for value, label in TEST_NORMS.items():
            self.norm.addItem(tr(label), value)
        self.norm.setToolTip(
            tr(
                "The vector norm the convergence test measures (OpenSees nType). Only the "
                "norm tests take one; the others keep the 2-norm."
            )
        )
        self._test = test
        test.currentTextChanged.connect(self._update_norm)
        layout.addRow("Convergence norm:", self.norm)
        self._update_norm()

    def _update_norm(self) -> None:
        takes = self._test.currentText() in NORM_TESTS
        if not takes:
            self.norm.setCurrentIndex(0)
        self.norm.setEnabled(takes)

    def populate(self, case: StaticCase | TransientCase | PushoverCase) -> None:
        self.numberer.setCurrentText(case.numberer)
        if hasattr(self, "norm"):
            self.norm.setCurrentIndex(max(self.norm.findData(case.test_norm), 0))
        if self.system.findText(case.system) < 0:
            # A solver a file names but this build does not offer: show it as stored.
            self.system.addItem(case.system)
        self.system.setCurrentText(case.system)

    def values(self) -> dict[str, object]:
        out: dict[str, object] = {
            "numberer": self.numberer.currentText(),
            "system": self.system.currentText(),
        }
        if hasattr(self, "norm"):
            out["test_norm"] = int(self.norm.currentData())
        return out


_CONSTRAINTS = list(CONSTRAINT_HANDLERS)
_INTEGRATORS_STATIC = list(STATIC_INTEGRATORS)
_ALGORITHMS = list(ALGORITHMS)
_TESTS = list(TESTS)


class StaticCaseForm(CaseFormBase):
    type_label = "Static — linear or nonlinear pushover"

    def __init__(
        self,
        patterns: list[LoadPattern],
        analyses: list[AnalysisCase],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(patterns, analyses, parent)
        self._patterns_picker = _make_pattern_picker(patterns)
        self._n_steps = _int_spin(1)
        self._lf = _spin(1.0, minimum=-1e6, maximum=1e6, step=0.1)
        self._constraints = self._combo(_CONSTRAINTS, "Plain")
        self._integrator = self._combo(_INTEGRATORS_STATIC, "LoadControl")
        self._algorithm = self._combo(_ALGORITHMS, "Linear")
        self._test = self._combo(_TESTS, "NormDispIncr")
        self._tol = _spin(1e-8, minimum=1e-15, step=1e-9)
        self._max_iter = _int_spin(25)

        self._layout.addRow(QLabel("<b>Patterns to apply (multi-select):</b>"))
        self._layout.addRow(self._patterns_picker)
        self._layout.addRow("Steps:", self._n_steps)
        self._layout.addRow("Load factor / step:", self._lf)
        self._solver = _SolverRows(self._layout)
        self._layout.addRow("Constraints:", self._constraints)
        self._layout.addRow("Integrator:", self._integrator)
        self._algorithm_args = QComboBox()
        self._algorithm_args.addItems(["Current tangent", "Initial tangent (-initial)"])
        self._algorithm.currentTextChanged.connect(self._update_algorithm_args)
        self._update_algorithm_args()
        algorithm_row = QHBoxLayout()
        algorithm_row.addWidget(self._algorithm)
        algorithm_row.addWidget(self._algorithm_args)
        self._layout.addRow("Algorithm:", algorithm_row)
        self._layout.addRow("Test:", self._test)
        self._solver.add_norm(self._layout, self._test)
        self._layout.addRow("Tolerance:", self._tol)
        self._layout.addRow("Max iterations:", self._max_iter)
        #: The case being edited: what the form does not show is kept from it.
        self._source: StaticCase | None = None
        self._kept_note = _note("")
        self._kept_note.setVisible(False)
        self._layout.addRow(self._kept_note)

    @staticmethod
    def _combo(items: list[str], default: str) -> QComboBox:
        cb = QComboBox()
        cb.addItems(items)
        cb.setCurrentText(default)
        return cb

    def _populate_specific(self, c: StaticCase) -> None:
        self._source = c
        kept = []
        if c.pattern_factors:
            factors = ", ".join(f"{pid} x{c.factor_of(k):g}" for k, pid in enumerate(c.pattern_ids))
            kept.append(f"pattern factors ({factors})")
        if c.p_delta:
            kept.append("P-Delta in every frame")
        if c.stiffness_factor != 1.0:
            kept.append(f"stiffness x{c.stiffness_factor:g}")
        if c.notional_ratio:
            kept.append(f"notional loads {c.notional_ratio:g} Yi along {c.notional_direction}")
        if c.preload_case_ids:
            kept.append(f"preload cases {', '.join(str(i) for i in c.preload_case_ids)}")
            if c.exclude_preload:
                kept.append("results of its own loads on the preloaded stiffness")
        self._kept_note.setText(f"<i>Kept as they are: {'; '.join(kept)}.</i>" if kept else "")
        self._kept_note.setVisible(bool(kept))
        _select_pattern_ids(self._patterns_picker, c.pattern_ids)
        self._n_steps.setValue(c.n_steps)
        self._lf.setValue(c.load_factor_increment)
        self._solver.populate(c)
        self._constraints.setCurrentText(c.constraints)
        self._integrator.setCurrentText(c.integrator)
        self._algorithm.setCurrentText(c.algorithm)
        self._algorithm_args.setCurrentIndex(1 if c.algorithm_args else 0)
        self._test.setCurrentText(c.test)
        self._tol.setValue(c.tolerance)
        self._max_iter.setValue(c.max_iter)

    def _kept_fields(self, pattern_ids: list[int]) -> dict[str, Any]:
        """What the form does not show, from the case it was opened on.

        A pattern keeps its factor; one added in the form gets 1.0.
        """
        source = self._source
        if source is None:
            return {}
        factors = {pid: source.factor_of(k) for k, pid in enumerate(source.pattern_ids)}
        kept_factors = [factors.get(pid, 1.0) for pid in pattern_ids]
        return {
            "pattern_factors": [] if all(f == 1.0 for f in kept_factors) else kept_factors,
            "preload_case_ids": source.preload_case_ids,
            "exclude_preload": source.exclude_preload,
            "p_delta": source.p_delta,
            "stiffness_factor": source.stiffness_factor,
            "notional_ratio": source.notional_ratio,
            "notional_direction": source.notional_direction,
            "direct_analysis": source.direct_analysis,
        }

    def _read_specific(self, cid: int) -> StaticCase:
        pattern_ids = _selected_pattern_ids(self._patterns_picker) or [1]
        return StaticCase(
            id=cid,
            name=self._name_edit.text(),
            pattern_ids=pattern_ids,
            **self._kept_fields(pattern_ids),
            n_steps=self._n_steps.value(),
            load_factor_increment=self._lf.value(),
            **self._solver.values(),  # type: ignore[arg-type]
            constraints=self._constraints.currentText(),
            integrator=self._integrator.currentText(),
            algorithm=self._algorithm.currentText(),
            algorithm_args=("-initial",) if self._algorithm_args.currentIndex() == 1 else (),
            test=self._test.currentText(),
            tolerance=self._tol.value(),
            max_iter=self._max_iter.value(),
        )


# ─────────────────────────── Modal ───────────────────────────
class ModalCaseForm(CaseFormBase):
    type_label = "Modal — eigenvalue analysis"

    def __init__(
        self,
        patterns: list[LoadPattern],
        analyses: list[AnalysisCase],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(patterns, analyses, parent)
        self._n_modes = _int_spin(3)
        self._solver = QComboBox()
        threshold = dense_eigen_max_free_dof()
        self._solver.addItem(f"Auto (fullGenLapack at or below {threshold} free DOF)", SOLVER_AUTO)
        self._solver.addItem(tr("genBandArpack (ARPACK, iterative)"), SOLVER_ARPACK)
        self._solver.addItem(tr("fullGenLapack (dense, deterministic)"), SOLVER_DENSE)
        self._stiffness = _spin(1.0, minimum=0.1, maximum=1.0, step=0.05)
        self._stiffness.setToolTip(
            tr("1 for periods. 0.8 is the AISC 360 C2.3 reduction, to compare with ETABS.")
        )
        self._layout.addRow("Number of modes:", self._n_modes)
        self._layout.addRow("Solver:", self._solver)
        self._layout.addRow("Stiffness factor:", self._stiffness)
        self._preload_picker = _make_analysis_picker(analyses, only_static=True)
        self._layout.addRow(QLabel("<b>Preload static cases (optional):</b>"))
        self._layout.addRow(self._preload_picker)
        self._layout.addRow(
            _note(
                tr(
                    "<i>The modes of the structure under these loads: a preload with "
                    "P-Delta (1.2D + L, say) adds its geometric stiffness, as ETABS's "
                    "P-Delta modal case does. Response spectrum cases on this modal "
                    "case use the same stiffness for their forces.</i>"
                )
            )
        )
        self._layout.addRow(
            _note(
                "<i>Auto gives history-independent results: dense below the threshold, "
                "ARPACK above it as the first eigen call of a fresh process. ARPACK falls "
                "back to fullGenLapack for very small models.</i>"
            )
        )

    def _populate_specific(self, c: ModalCase) -> None:
        self._n_modes.setValue(c.n_modes)
        index = self._solver.findData(c.solver)
        if index < 0:
            # A stored name this build does not offer (symmBandLapack is refused
            # at run time): show it so the user sees what the case asks for.
            self._solver.addItem(f"{c.solver} (not offered, refused at run time)", c.solver)
            index = self._solver.count() - 1
        self._solver.setCurrentIndex(index)
        self._stiffness.setValue(c.stiffness_factor)
        _select_case_ids(self._preload_picker, c.preload_case_ids)

    def _read_specific(self, cid: int) -> ModalCase:
        return ModalCase(
            id=cid,
            name=self._name_edit.text(),
            n_modes=self._n_modes.value(),
            solver=str(self._solver.currentData()),
            stiffness_factor=self._stiffness.value(),
            preload_case_ids=_selected_case_ids(self._preload_picker),
        )


# ─────────────────────────── Buckling ───────────────────────────
class BucklingCaseForm(CaseFormBase):
    type_label = "Buckling — critical load factors and buckled shapes"

    def __init__(
        self,
        patterns: list[LoadPattern],
        analyses: list[AnalysisCase],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(patterns, analyses, parent)
        self._patterns_picker = _make_pattern_picker(patterns)
        self._n_modes = _int_spin(6, maximum=100)
        self._layout.addRow(QLabel("<b>Reference load (multi-select):</b>"))
        self._layout.addRow(self._patterns_picker)
        self._layout.addRow("Number of modes:", self._n_modes)
        self._layout.addRow(
            _note(
                "<i>Each mode buckles at its load factor times the reference load. The "
                "frames and trusses take the consistent geometric stiffness of their axial "
                "force under that load; shells and links take none.</i>"
            )
        )
        self._factors: dict[int, float] = {}

    def _populate_specific(self, c: AnalysisCase) -> None:
        assert isinstance(c, BucklingCase)
        self._factors = {pid: c.factor_of(k) for k, pid in enumerate(c.pattern_ids)}
        _select_pattern_ids(self._patterns_picker, c.pattern_ids)
        self._n_modes.setValue(c.n_modes)

    def _read_specific(self, cid: int) -> BucklingCase:
        pattern_ids = _selected_pattern_ids(self._patterns_picker) or [1]
        factors = [self._factors.get(pid, 1.0) for pid in pattern_ids]
        return BucklingCase(
            id=cid,
            name=self._name_edit.text(),
            pattern_ids=pattern_ids,
            pattern_factors=[] if all(f == 1.0 for f in factors) else factors,
            n_modes=self._n_modes.value(),
        )


class IdaCaseForm(CaseFormBase):
    type_label = "IDA — incremental dynamic analysis of a transient case"

    def __init__(
        self,
        patterns: list[LoadPattern],
        analyses: list[AnalysisCase],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(patterns, analyses, parent)
        self._transient = QComboBox()
        for case in analyses:
            if isinstance(case, TransientCase):
                self._transient.addItem(f"{case.id}: {case.name}", case.id)
        self._factors = QLineEdit(", ".join(f"{f:g}" for f in DEFAULT_IDA_FACTORS))
        self._collapse = _spin(0.10, minimum=1e-4, maximum=1.0, step=0.01)
        self._refinements = _int_spin(3, minimum=0, maximum=10)
        self._im_per_unit = _spin(1.0, minimum=1e-9, step=0.1)
        self._im_label = QLineEdit("Scale factor")
        self._layout.addRow("Transient case:", self._transient)
        self._layout.addRow("Scale factors:", self._factors)
        self._layout.addRow("Collapse drift ratio:", self._collapse)
        self._layout.addRow("Bisections after collapse:", self._refinements)
        self._layout.addRow("IM at scale factor 1:", self._im_per_unit)
        self._layout.addRow("IM name:", self._im_label)
        self._layout.addRow(
            _note(
                "<i>Runs the transient case once per scale factor (its uniform excitation "
                "and imposed support motion times the factor), in increasing order, and "
                "takes the largest peak storey drift ratio of each run. A run that stops "
                "early or passes the collapse drift is a collapse: the larger factors are "
                "skipped and the gap is bisected. Needs storeys.</i>"
            )
        )

    def _populate_specific(self, c: AnalysisCase) -> None:
        assert isinstance(c, IdaCase)
        self._transient.setCurrentIndex(max(0, self._transient.findData(c.transient_case_id)))
        self._factors.setText(", ".join(f"{f:g}" for f in c.scale_factors))
        self._collapse.setValue(c.collapse_drift)
        self._refinements.setValue(c.refinements)
        self._im_per_unit.setValue(c.im_per_unit)
        self._im_label.setText(c.im_label)

    def _read_specific(self, cid: int) -> IdaCase:
        text = self._factors.text().replace(";", ",")
        factors = [float(t) for t in text.split(",") if t.strip()]
        return IdaCase(
            id=cid,
            name=self._name_edit.text(),
            transient_case_id=self._transient.currentData() or 1,
            scale_factors=factors,
            collapse_drift=self._collapse.value(),
            refinements=self._refinements.value(),
            im_per_unit=self._im_per_unit.value(),
            im_label=self._im_label.text() or "Scale factor",
        )


# ─────────────────────────── Transient ───────────────────────────
_INTEGRATORS_TRANSIENT = list(TRANSIENT_INTEGRATORS)


class TransientCaseForm(CaseFormBase):
    type_label = "Transient — direct-integration time history"

    def __init__(
        self,
        patterns: list[LoadPattern],
        analyses: list[AnalysisCase],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(patterns, analyses, parent)
        self._patterns_picker = _make_pattern_picker(patterns)
        self._preload_picker = _make_analysis_picker(analyses, only_static=True)
        self._remove_patterns_picker = _make_pattern_picker(patterns)
        self._dt = _spin(0.01, minimum=1e-12, step=1e-3)
        self._n_steps = _int_spin(1000, minimum=1, maximum=10_000_000)
        self._constraints = QComboBox()
        self._constraints.addItems(_CONSTRAINTS)
        self._integrator = QComboBox()
        self._integrator.addItems(_INTEGRATORS_TRANSIENT)
        self._gamma = _spin(0.5, minimum=0.0, maximum=1.0, step=0.01)
        self._beta = _spin(0.25, minimum=0.0, maximum=1.0, step=0.01)
        self._algorithm = QComboBox()
        self._algorithm.addItems(_ALGORITHMS)
        self._algorithm.setCurrentText("Newton")
        self._test = QComboBox()
        self._test.addItems(_TESTS)
        self._tol = _spin(1e-6, minimum=1e-15, step=1e-7)
        self._max_iter = _int_spin(25)
        self._alpha_m = _spin(0.0, minimum=0.0, maximum=1e12, step=1e-4)
        self._beta_k = _spin(0.0, minimum=0.0, maximum=1e12, step=1e-6)
        self._beta_k_init = _spin(0.0, minimum=0.0, maximum=1e12, step=1e-6)
        self._beta_k_comm = _spin(0.0, minimum=0.0, maximum=1e12, step=1e-6)
        self._mode1_damping = _spin(0.0, minimum=0.0, maximum=1.0, step=0.01)
        self._modal_damping = _spin(0.0, minimum=0.0, maximum=0.99, step=0.01)
        self._modal_damping_modes = _int_spin(10)
        self._energy_balance = QCheckBox("Record the energy balance")

        self._layout.addRow(QLabel("<b>Patterns to apply (multi-select):</b>"))
        self._layout.addRow(self._patterns_picker)
        self._layout.addRow(QLabel("<b>Preload static cases (optional):</b>"))
        self._layout.addRow(self._preload_picker)
        self._layout.addRow(
            _note(
                "<i>Run these Static cases first, then hold them constant via "
                "loadConst -time 0.0 before the transient starts.</i>"
            )
        )
        self._layout.addRow(QLabel("<b>Patterns to remove after preload (optional):</b>"))
        self._layout.addRow(self._remove_patterns_picker)
        self._layout.addRow("dt:", self._dt)
        self._layout.addRow("Number of steps:", self._n_steps)
        self._solver = _SolverRows(self._layout)
        self._layout.addRow("Constraints:", self._constraints)
        self._layout.addRow("Integrator:", self._integrator)
        self._layout.addRow("Newmark γ:", self._gamma)
        self._layout.addRow("Newmark β:", self._beta)
        self._populating = False
        self._integrator.currentTextChanged.connect(self._on_integrator)
        self._algorithm_args = QComboBox()
        self._algorithm_args.addItems(["Current tangent", "Initial tangent (-initial)"])
        self._algorithm.currentTextChanged.connect(self._update_algorithm_args)
        self._update_algorithm_args()
        algorithm_row = QHBoxLayout()
        algorithm_row.addWidget(self._algorithm)
        algorithm_row.addWidget(self._algorithm_args)
        self._layout.addRow("Algorithm:", algorithm_row)
        self._layout.addRow("Test:", self._test)
        self._solver.add_norm(self._layout, self._test)
        self._layout.addRow("Tolerance:", self._tol)
        self._layout.addRow("Max iterations:", self._max_iter)
        self._layout.addRow("Rayleigh αM:", self._alpha_m)
        self._layout.addRow("Rayleigh βK (current tangent):", self._beta_k)
        self._layout.addRow("Rayleigh βK (initial):", self._beta_k_init)
        self._layout.addRow("Rayleigh βK (committed):", self._beta_k_comm)
        self._layout.addRow(
            _note(
                "<i>For a nonlinear model prefer the committed or initial stiffness: "
                "damping on the current tangent changes inside every iteration once "
                "the model softens and can stop Newton from converging.</i>"
            )
        )
        self._layout.addRow("Mode-1 damping ratio:", self._mode1_damping)
        self._layout.addRow(
            _note(
                "<i>If mode-1 damping is > 0, the runner computes βK = 2ζ/√λ1 "
                "after preload and applies it to the committed stiffness, instead "
                "of the three βK values above.</i>"
            )
        )
        self._layout.addRow("Modal damping ratio ζ:", self._modal_damping)
        self._layout.addRow("Modal damping modes:", self._modal_damping_modes)
        self._layout.addRow(
            _note(
                "<i>Modal damping (OpenSees modalDamping): every one of the first N modes "
                "gets the ratio ζ, on top of any Rayleigh damping. 0 = none.</i>"
            )
        )
        self._layout.addRow(self._energy_balance)
        self._layout.addRow(
            _note(
                "<i>Energy balance: input, kinetic, deformation and damping energy at "
                "every step (Time History → Energy balance). Slower on large models.</i>"
            )
        )

    def _relabel(self, integrator: str) -> None:
        """Name the two parameter rows after what ``integrator`` reads (hide unused ones)."""
        params = TRANSIENT_PARAMS.get(integrator, ())
        for k, field in enumerate((self._gamma, self._beta)):
            label = self._layout.labelForField(field)
            used = k < len(params) and "unused" not in params[k][0]
            if label is not None:
                label.setText(f"{integrator} {params[k][0]}:" if k < len(params) else "(not used):")
                label.setVisible(used)
            field.setVisible(used)

    def _on_integrator(self, integrator: str) -> None:
        self._relabel(integrator)
        if not self._populating:
            for field, (_name, default) in zip(
                (self._gamma, self._beta), TRANSIENT_PARAMS.get(integrator, ()), strict=False
            ):
                field.setValue(default)
            if integrator in EXPLICIT_INTEGRATORS:  # the one algorithm it runs with
                self._algorithm.setCurrentText("Linear")

    def _populate_specific(self, c: TransientCase) -> None:
        _select_pattern_ids(self._patterns_picker, c.pattern_ids)
        _select_case_ids(self._preload_picker, c.preload_case_ids)
        _select_pattern_ids(self._remove_patterns_picker, c.remove_patterns)
        self._dt.setValue(c.dt)
        self._n_steps.setValue(c.n_steps)
        self._solver.populate(c)
        self._constraints.setCurrentText(c.constraints)
        self._populating = True
        self._integrator.setCurrentText(c.integrator)
        self._populating = False
        self._relabel(c.integrator)
        self._gamma.setValue(c.integrator_params[0])
        self._beta.setValue(c.integrator_params[1])
        self._algorithm.setCurrentText(c.algorithm)
        self._algorithm_args.setCurrentIndex(1 if c.algorithm_args else 0)
        self._test.setCurrentText(c.test)
        self._tol.setValue(c.tolerance)
        self._max_iter.setValue(c.max_iter)
        self._alpha_m.setValue(c.rayleigh_alpha_m)
        self._beta_k.setValue(c.rayleigh_beta_k)
        self._beta_k_init.setValue(c.rayleigh_beta_k_init)
        self._beta_k_comm.setValue(c.rayleigh_beta_k_comm)
        self._mode1_damping.setValue(c.rayleigh_mode1_damping or 0.0)
        self._modal_damping.setValue(c.modal_damping or 0.0)
        self._modal_damping_modes.setValue(c.modal_damping_modes)
        self._energy_balance.setChecked(c.energy_balance)

    def _read_specific(self, cid: int) -> TransientCase:
        case = self._read_case(cid)
        problem = transient_case_problem(case)
        if problem is not None:
            raise ValueError(problem)
        return case

    def _read_case(self, cid: int) -> TransientCase:
        mode1_damping = self._mode1_damping.value()
        return TransientCase(
            id=cid,
            name=self._name_edit.text(),
            pattern_ids=_selected_pattern_ids(self._patterns_picker) or [1],
            preload_case_ids=_selected_case_ids(self._preload_picker),
            remove_patterns=_selected_pattern_ids(self._remove_patterns_picker),
            dt=self._dt.value(),
            n_steps=self._n_steps.value(),
            **self._solver.values(),  # type: ignore[arg-type]
            constraints=self._constraints.currentText(),
            integrator=self._integrator.currentText(),
            integrator_params=(self._gamma.value(), self._beta.value()),
            algorithm=self._algorithm.currentText(),
            algorithm_args=("-initial",) if self._algorithm_args.currentIndex() == 1 else (),
            test=self._test.currentText(),
            tolerance=self._tol.value(),
            max_iter=self._max_iter.value(),
            rayleigh_alpha_m=self._alpha_m.value(),
            rayleigh_beta_k=self._beta_k.value(),
            rayleigh_beta_k_init=self._beta_k_init.value(),
            rayleigh_beta_k_comm=self._beta_k_comm.value(),
            rayleigh_mode1_damping=mode1_damping if mode1_damping > 0.0 else None,
            modal_damping=self._modal_damping.value() or None,
            modal_damping_modes=self._modal_damping_modes.value(),
            energy_balance=self._energy_balance.isChecked(),
        )


class PushoverCaseForm(CaseFormBase):
    type_label = "Pushover — monotonic displacement-controlled"

    def __init__(
        self,
        patterns: list[LoadPattern],
        analyses: list[AnalysisCase],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(patterns, analyses, parent)
        self._patterns_picker = _make_pattern_picker(patterns)
        self._preload_picker = _make_analysis_picker(analyses, only_static=True)
        self._control_node = _int_spin(1, minimum=1)
        self._control_dof = _int_spin(1, minimum=1, maximum=6)
        self._target = _spin(0.1, minimum=-1e6, maximum=1e6, step=0.001)
        self._step = _spin(0.001, minimum=1e-12, step=1e-4)
        self._base_nodes = QLineEdit()
        self._base_nodes.setPlaceholderText(
            "comma-separated node ids (leave blank for all supports)"
        )
        self._constraints = QComboBox()
        self._constraints.addItems(_CONSTRAINTS)
        self._algorithm = QComboBox()
        self._algorithm.addItems(_ALGORITHMS)
        self._algorithm.setCurrentText("Newton")
        self._test = QComboBox()
        self._test.addItems(_TESTS)
        self._tol = _spin(1e-6, minimum=1e-15, step=1e-7)
        self._max_iter = _int_spin(25)

        self._layout.addRow(QLabel("<b>Patterns (applied as reference):</b>"))
        self._layout.addRow(self._patterns_picker)
        self._layout.addRow("Static preloads (drag to order):", self._preload_picker)
        self._layout.addRow("Control node:", self._control_node)
        self._layout.addRow("Control DOF:", self._control_dof)
        self._layout.addRow("Target displacement:", self._target)
        self._layout.addRow("Step size:", self._step)
        self._layout.addRow("Base nodes:", self._base_nodes)
        self._solver = _SolverRows(self._layout)
        self._layout.addRow("Constraints:", self._constraints)
        self._algorithm_args = QComboBox()
        self._algorithm_args.addItems(["Current tangent", "Initial tangent (-initial)"])
        self._algorithm.currentTextChanged.connect(self._update_algorithm_args)
        self._update_algorithm_args()
        algorithm_row = QHBoxLayout()
        algorithm_row.addWidget(self._algorithm)
        algorithm_row.addWidget(self._algorithm_args)
        self._layout.addRow("Algorithm:", algorithm_row)
        self._layout.addRow("Test:", self._test)
        self._solver.add_norm(self._layout, self._test)
        self._layout.addRow("Tolerance:", self._tol)
        self._layout.addRow("Max iterations:", self._max_iter)

    def _populate_specific(self, c: PushoverCase) -> None:
        _select_pattern_ids(self._patterns_picker, c.pattern_ids)
        _select_case_ids(self._preload_picker, c.preload_case_ids)
        self._control_node.setValue(c.control_node)
        self._control_dof.setValue(c.control_dof)
        self._target.setValue(c.target_disp)
        self._step.setValue(c.step_size)
        self._base_nodes.setText(", ".join(str(n) for n in c.base_nodes))
        self._solver.populate(c)
        self._constraints.setCurrentText(c.constraints)
        self._algorithm.setCurrentText(c.algorithm)
        self._algorithm_args.setCurrentIndex(1 if c.algorithm_args else 0)
        self._test.setCurrentText(c.test)
        self._tol.setValue(c.tolerance)
        self._max_iter.setValue(c.max_iter)

    def _read_specific(self, cid: int) -> PushoverCase:
        txt = self._base_nodes.text().strip()
        base_ids = [int(x) for x in txt.replace(",", " ").split() if x] if txt else []
        return PushoverCase(
            id=cid,
            name=self._name_edit.text(),
            pattern_ids=_selected_pattern_ids(self._patterns_picker) or [1],
            preload_case_ids=_selected_case_ids(self._preload_picker),
            control_node=self._control_node.value(),
            control_dof=self._control_dof.value(),
            target_disp=self._target.value(),
            step_size=self._step.value(),
            base_nodes=base_ids,
            **self._solver.values(),  # type: ignore[arg-type]
            constraints=self._constraints.currentText(),
            algorithm=self._algorithm.currentText(),
            algorithm_args=("-initial",) if self._algorithm_args.currentIndex() == 1 else (),
            test=self._test.currentText(),
            tolerance=self._tol.value(),
            max_iter=self._max_iter.value(),
        )


class _DirectionRow(QWidget):
    """An optional further direction of a spectrum case: DOF, spectrum and scale factor."""

    def __init__(self, direction: int) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.use = QCheckBox("Add")
        self.direction = _int_spin(direction, minimum=1, maximum=6)
        self.spectrum_id = _int_spin(1, minimum=1)
        self.scale = _spin(1.0, minimum=1e-6, maximum=1e6, step=0.05)
        layout.addWidget(self.use)
        for text, field in (
            ("DOF", self.direction),
            ("Spectrum ID", self.spectrum_id),
            ("Scale factor", self.scale),
        ):
            layout.addWidget(QLabel(text))
            layout.addWidget(field, 1)
            self.use.toggled.connect(field.setEnabled)
            field.setEnabled(False)

    def show_item(self, item: SpectrumDirection | None) -> None:
        self.use.setChecked(item is not None)
        if item is not None:
            self.direction.setValue(item.direction)
            self.spectrum_id.setValue(item.spectrum_id)
            self.scale.setValue(item.scale_factor)

    def item(self) -> SpectrumDirection | None:
        if not self.use.isChecked():
            return None
        return SpectrumDirection(
            direction=self.direction.value(),
            spectrum_id=self.spectrum_id.value(),
            scale_factor=self.scale.value(),
        )


class ResponseSpectrumCaseForm(CaseFormBase):
    type_label = "Response Spectrum — modal SRSS/CQC combination"

    def __init__(
        self,
        patterns: list[LoadPattern],
        analyses: list[AnalysisCase],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(patterns, analyses, parent)
        # Patterns aren't used by RS case but base class wants the param.
        self._modal_case = _int_spin(1, minimum=1)
        self._spectrum_id = _int_spin(1, minimum=1)
        self._direction = _int_spin(1, minimum=1, maximum=6)
        self._combination = QComboBox()
        self._combination.addItems(["CQC", "SRSS"])
        self._damping = _spin(0.0, minimum=0.0, maximum=1.0, step=0.01)
        self._damping.setSpecialValueText("spectrum damping")
        self._scale = _spin(1.0, minimum=1e-6, maximum=1e6, step=0.05)
        self._scale.setToolTip(
            "Multiplies the spectrum for this case: the base-shear correction of the code "
            "(RNC-07 Art. 33 a, NSCM Eq. 8.2-14 Vb / Vt, ASCE 7 §12.9.1.4)."
        )

        self._layout.addRow("Modal case ID:", self._modal_case)
        self._layout.addRow("Spectrum ID:", self._spectrum_id)
        self._layout.addRow("Direction (DOF):", self._direction)
        self._layout.addRow("Combination:", self._combination)
        self._layout.addRow("Modal damping (CQC):", self._damping)
        self._layout.addRow("Scale factor:", self._scale)
        self._eccentricity = _spin(0.0, minimum=0.0, maximum=1.0, step=0.01)
        self._eccentricity.setToolTip(
            "Accidental eccentricity as a fraction of the floor's dimension across the "
            "earthquake: 0.05 by ASCE 7 12.8.4.2 and NSCM 9.8, 0.1 by RNC-07 Art. 32 d. Each "
            "floor takes its force times it as a static torque; 0 leaves the torsion out."
        )
        self._layout.addRow("Accidental eccentricity:", self._eccentricity)
        self._others = [_DirectionRow(2), _DirectionRow(3)]
        self._layout.addRow("Second direction:", self._others[0])
        self._layout.addRow("Third direction:", self._others[1])
        self._directional = QComboBox()
        self._directional.addItem("SRSS", "SRSS")
        self._directional.addItem(tr("100 % of one + a share of the others"), "ABS")
        self._directional.setToolTip(
            "How the peaks of the directions are joined: the square root of the sum of the "
            "squares (NSCM Ec. 8.2-13), or the worst of 100 % of one direction plus the share "
            "of the others (RNC-07 Art. 32 f)."
        )
        self._share = _spin(0.3, minimum=0.0, maximum=1.0, step=0.05)
        self._layout.addRow("Directional combination:", self._directional)
        self._layout.addRow("Share of the others:", self._share)
        for row in self._others:
            row.use.toggled.connect(self._sync_directions)
        self._directional.currentIndexChanged.connect(self._sync_directions)
        self._sync_directions()
        self._layout.addRow(
            _note(
                "<i>CQC (default) is independent of the eigen basis inside closely spaced "
                "mode pairs; SRSS is not and warns about them after a run. The damping feeds "
                "the CQC correlation only: 0 means the spectrum's own damping ratio.</i>",
            )
        )
        self._combination.currentTextChanged.connect(self._sync_damping_enabled)
        self._sync_damping_enabled(self._combination.currentText())

    def _sync_damping_enabled(self, rule: str) -> None:
        self._damping.setEnabled(rule == "CQC")

    def _sync_directions(self, *_args: object) -> None:
        several = any(row.use.isChecked() for row in self._others)
        self._directional.setEnabled(several)
        self._share.setEnabled(several and self._directional.currentData() == "ABS")

    def _populate_specific(self, c: ResponseSpectrumCase) -> None:
        self._modal_case.setValue(c.modal_case_id)
        self._spectrum_id.setValue(c.spectrum_id)
        self._direction.setValue(c.direction)
        self._combination.setCurrentText(c.combination)
        self._damping.setValue(c.damping_ratio if c.damping_ratio is not None else 0.0)
        self._scale.setValue(c.scale_factor)
        self._sync_damping_enabled(c.combination)
        self._eccentricity.setValue(c.accidental_eccentricity)
        for k, row in enumerate(self._others):
            row.show_item(c.other_directions[k] if k < len(c.other_directions) else None)
        self._directional.setCurrentIndex(self._directional.findData(c.directional_combination))
        self._share.setValue(c.orthogonal_factor)
        self._sync_directions()

    def _read_specific(self, cid: int) -> ResponseSpectrumCase:
        damp_val = self._damping.value()
        return ResponseSpectrumCase(
            id=cid,
            name=self._name_edit.text(),
            modal_case_id=self._modal_case.value(),
            spectrum_id=self._spectrum_id.value(),
            direction=self._direction.value(),
            combination=self._combination.currentText(),  # type: ignore[arg-type]
            damping_ratio=damp_val if damp_val > 0.0 else None,
            scale_factor=self._scale.value(),
            accidental_eccentricity=self._eccentricity.value(),
            other_directions=[d for row in self._others if (d := row.item()) is not None],
            directional_combination=self._directional.currentData(),
            orthogonal_factor=self._share.value(),
        )


class InfluenceLineCaseForm(CaseFormBase):
    type_label = "Influence line — a unit load walked along a chain of members"

    def __init__(
        self,
        patterns: list[LoadPattern],
        analyses: list[AnalysisCase],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(patterns, analyses, parent)
        self._path = QLineEdit()
        self._path.setPlaceholderText("member ids in travel order, e.g. 1, 2, 3")
        self._stations = _int_spin(10, minimum=1, maximum=200)
        self._direction = QComboBox()
        self._direction.addItems(["Z", "X", "Y"])
        self._load = _spin(-1.0, minimum=-1e15, maximum=1e15, step=1.0)
        self._axles = QLineEdit()
        self._axles.setPlaceholderText("load@offset, … e.g. 35@0, 145@4.3, 145@8.6")
        self._layout.addRow("Path (members):", self._path)
        self._layout.addRow("Stops per member:", self._stations)
        self._layout.addRow("Load direction:", self._direction)
        self._layout.addRow("Load value:", self._load)
        self._layout.addRow("Vehicle axles:", self._axles)
        self._layout.addRow(
            _note(
                "<i>One linear static solve per stop: every displacement, reaction and member "
                "end force with the load there. Consecutive members must share a joint. The "
                "default load, -1 along Z, is a unit load downward. Display → Influence "
                "Line plots any response and moves the vehicle across it.</i>"
            )
        )

    def _populate_specific(self, c: AnalysisCase) -> None:
        assert isinstance(c, InfluenceLineCase)
        self._path.setText(", ".join(str(e) for e in c.path))
        self._stations.setValue(c.stations)
        self._direction.setCurrentText(c.direction)
        self._load.setValue(c.load)
        self._axles.setText(
            ", ".join(f"{format_float(a.load)}@{format_float(a.offset)}" for a in c.axles)
        )

    def _read_specific(self, cid: int) -> InfluenceLineCase:
        path = [int(x) for x in self._path.text().replace(",", " ").split() if x]
        axles = []
        for chunk in self._axles.text().split(","):
            chunk = chunk.strip()
            if not chunk:
                continue
            load, _, offset = chunk.partition("@")
            axles.append(Axle(load=float(load), offset=float(offset or 0.0)))
        return InfluenceLineCase(
            id=cid,
            name=self._name_edit.text(),
            path=path,
            stations=self._stations.value(),
            direction=self._direction.currentText(),  # type: ignore[arg-type]
            load=self._load.value(),
            axles=axles,
        )


class StagedCaseForm(CaseFormBase):
    type_label = "Staged construction — groups built and removed stage by stage"

    _COLUMNS = (
        "Stage name",
        "Build groups",
        "Remove groups",
        "Load patterns",
        "Steps",
        "Duration (days)",
        "Time steps",
    )

    def __init__(
        self,
        patterns: list[LoadPattern],
        analyses: list[AnalysisCase],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(patterns, analyses, parent)
        self._table = QTableWidget(0, len(self._COLUMNS))
        self._table.setHorizontalHeaderLabels(list(self._COLUMNS))
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.setMinimumHeight(160)
        buttons = QHBoxLayout()
        add = QPushButton("Add stage")
        add.clicked.connect(
            lambda: self._append(ConstructionStage(name=f"Stage {self._table.rowCount() + 1}"))
        )
        remove = QPushButton("Remove stage")
        remove.clicked.connect(self._remove_current)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        self._new_joints = QComboBox()
        self._new_joints.addItem(tr("At their design position"), "design")
        self._new_joints.addItem(tr("Following the deformed structure"), "follow")
        self._algorithm = QComboBox()
        self._algorithm.addItems(["Linear", "Newton", "ModifiedNewton"])
        self._timed = QCheckBox("Time-dependent (creep and shrinkage, time in days)")
        self._start = _spin(28.0, minimum=0.0, maximum=1e6, step=1.0)
        self._layout.addRow(self._table)
        self._layout.addRow(buttons)
        self._layout.addRow("New joints are built:", self._new_joints)
        self._layout.addRow("Algorithm:", self._algorithm)
        self._layout.addRow(self._timed)
        self._layout.addRow("Time of the first stage (days):", self._start)
        self._layout.addRow(
            _note(
                "<i>Ids separated by commas. Elements of a group some stage builds do not "
                "exist before it; everything else is there from the start. New elements "
                "appear stress-free, removed ones (shoring, formwork) give their forces back, "
                "then the stage's patterns are applied and kept. A pattern's self weight only "
                "weighs the elements its stage builds. One result step per stage.</i>"
            )
        )

    @staticmethod
    def _ids(text: str) -> list[int]:
        return [int(x) for x in text.replace(",", " ").split() if x]

    def _append(self, stage: ConstructionStage) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        values = (
            stage.name,
            ", ".join(map(str, stage.add_group_ids)),
            ", ".join(map(str, stage.remove_group_ids)),
            ", ".join(map(str, stage.pattern_ids)),
            str(stage.n_steps),
            format_float(stage.duration),
            str(stage.time_steps),
        )
        for column, value in enumerate(values):
            self._table.setItem(row, column, table_item(value))

    def _remove_current(self) -> None:
        row = self._table.currentRow()
        if row >= 0 and self._table.rowCount() > 1:
            self._table.removeRow(row)

    def _populate_specific(self, c: AnalysisCase) -> None:
        assert isinstance(c, StagedCase)
        self._table.setRowCount(0)
        for stage in c.stages:
            self._append(stage)
        self._new_joints.setCurrentIndex(max(0, self._new_joints.findData(c.new_joints)))
        self._algorithm.setCurrentText(c.algorithm)
        self._timed.setChecked(c.time_dependent)
        self._start.setValue(c.start_time)

    def _cell(self, row: int, column: int) -> str:
        item = self._table.item(row, column)
        return item.text().strip() if item is not None else ""

    def _read_specific(self, cid: int) -> StagedCase:
        stages = [
            ConstructionStage(
                name=self._cell(row, 0),
                add_group_ids=self._ids(self._cell(row, 1)),
                remove_group_ids=self._ids(self._cell(row, 2)),
                pattern_ids=self._ids(self._cell(row, 3)),
                n_steps=int(self._cell(row, 4) or 1),
                duration=float(self._cell(row, 5) or 0.0),
                time_steps=int(self._cell(row, 6) or 20),
            )
            for row in range(self._table.rowCount())
        ]
        return StagedCase(
            id=cid,
            name=self._name_edit.text(),
            stages=stages,
            new_joints=self._new_joints.currentData(),
            algorithm=self._algorithm.currentText(),
            time_dependent=self._timed.isChecked(),
            start_time=self._start.value(),
        )


# ─────────────────────────── registry ───────────────────────────
FORM_REGISTRY: dict[str, type[CaseFormBase]] = {
    "Static": StaticCaseForm,
    "Staged": StagedCaseForm,
    "Modal": ModalCaseForm,
    "Transient": TransientCaseForm,
    "Pushover": PushoverCaseForm,
    "ResponseSpectrum": ResponseSpectrumCaseForm,
    "InfluenceLine": InfluenceLineCaseForm,
    "Buckling": BucklingCaseForm,
    "IDA": IdaCaseForm,
}


def form_for(
    case: AnalysisCase,
    patterns: list[LoadPattern],
    analyses: list[AnalysisCase],
) -> CaseFormBase:
    cls = FORM_REGISTRY[case.type]
    form = cls(patterns, analyses)
    form.populate(case)
    return form
