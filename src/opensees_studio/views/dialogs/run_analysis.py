"""Run Analysis dialog - pick a case, watch it run, see results when done.

With a results cache the list also offers the load combinations: running one
runs, in one child process, only the cases it needs that have no current
results, then combines (``combinationFinished``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from opensees_studio.core import COMBINATION_LABELS
from opensees_studio.core.combination_pruning import (
    describe_skip,
    effective_project,
    prune,
    skip_reason,
)
from opensees_studio.core.combinations import combination_problems, required_case_ids
from opensees_studio.services.combination import MissingCaseResultsError
from opensees_studio.viewmodels import AnalysisRunner, ProjectViewModel
from opensees_studio.viewmodels.case_results import CaseResultsCache
from opensees_studio.views.float_field import FloatField
from opensees_studio.views.screen_fit import FittedDialog


def describe_results(results: Any) -> str:
    """*Dead · Static*: the case and the kind of analysis, not the class name."""
    name = getattr(results, "case_name", "") or f"case {getattr(results, 'case_id', '?')}"
    return f"{name} · {type(results).__name__.removesuffix('Results')}"


class RunAnalysisDialog(FittedDialog):
    """Select a case, hit Run, watch the log; modeless, so the model stays usable."""

    combinationFinished = Signal(object)  # CombinationResults

    def __init__(
        self,
        vm: ProjectViewModel,
        runner: AnalysisRunner,
        parent: QWidget | None = None,
        case_results: CaseResultsCache | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Run Analysis")
        self.resize(640, 480)
        self._vm = vm
        self._runner = runner
        self._case_results = case_results
        self._pending_combination: int | None = None
        self._results: Any = None
        self._build_ui()
        self._wire()
        self._populate_cases()

    @property
    def results(self) -> Any:
        """Set after a successful run; ``None`` if cancelled or failed."""
        return self._results

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        row = QHBoxLayout()
        row.addWidget(QLabel("Case:"))
        self._case_combo = QComboBox()
        row.addWidget(self._case_combo, stretch=1)
        layout.addLayout(row)

        # Run-time damping overrides for transient cases only.
        self._damping_box = QGroupBox("Rayleigh damping (transient only)")
        form = QFormLayout(self._damping_box)

        self._alpha_m = FloatField()
        self._alpha_m.setRange(0.0, 1e6)
        self._alpha_m.setSingleStep(0.01)
        form.addRow("alphaM (mass-prop.):", self._alpha_m)

        self._beta_k = FloatField()
        self._beta_k.setRange(0.0, 1e6)
        self._beta_k.setSingleStep(1e-4)
        form.addRow("betaK (stiffness-prop.):", self._beta_k)

        self._mode1_damping = FloatField()
        self._mode1_damping.setRange(0.0, 1.0)
        self._mode1_damping.setSingleStep(0.01)
        form.addRow("Mode-1 damping zeta:", self._mode1_damping)

        form.addRow(
            QLabel(
                "<i>Values are applied for this run only. If mode-1 damping is "
                "greater than zero, the runner computes betaK from the first "
                "mode after preload and overrides the manual betaK value.</i>",
            )
        )
        layout.addWidget(self._damping_box)

        self._progress = QProgressBar()
        self._progress.setRange(0, 0)
        self._progress.setVisible(False)
        layout.addWidget(self._progress)

        layout.addWidget(QLabel("<b>Log:</b>"))
        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        layout.addWidget(self._log, stretch=1)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Close,
            parent=self,
        )
        self._run_btn = QPushButton("Run")
        self._buttons.addButton(self._run_btn, QDialogButtonBox.ButtonRole.ActionRole)
        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setToolTip("Stop the running analysis process. The project is unchanged.")
        self._cancel_btn.setEnabled(False)
        self._buttons.addButton(self._cancel_btn, QDialogButtonBox.ButtonRole.ActionRole)
        # The main window already shows the results of a finished run; this
        # closes the log and brings them to the front.
        self._show_results_btn = QPushButton("Show Results")
        self._show_results_btn.setToolTip("Close this dialog and look at the results in the model.")
        self._show_results_btn.setVisible(False)
        self._buttons.addButton(self._show_results_btn, QDialogButtonBox.ButtonRole.AcceptRole)
        layout.addWidget(self._buttons)

    def _wire(self) -> None:
        self._run_btn.clicked.connect(self._on_run)
        self._cancel_btn.clicked.connect(self._on_cancel)
        self._buttons.rejected.connect(self.reject)
        self._buttons.accepted.connect(self.accept)
        self._case_combo.currentIndexChanged.connect(self._on_case_changed)
        # Modeless: cases can be added, renamed or deleted while it is open.
        self._vm.modelMutated.connect(self._refresh_cases)
        self._vm.projectChanged.connect(self._refresh_cases)

        self._runner.started.connect(self._on_started)
        self._runner.log.connect(self._on_log)
        self._runner.finished.connect(self._on_finished)
        self._runner.failed.connect(self._on_failed)
        self._runner.runningChanged.connect(self._on_running_changed)
        self._runner.progress.connect(self._on_progress)
        self._runner.cancelled.connect(self._on_cancelled)

    def _on_case_changed(self, _idx: int) -> None:
        """Show damping controls only for transient cases; pre-fill from the case."""
        if self._vm.project is None:
            self._damping_box.setVisible(False)
            return
        cid = self._case_combo.currentData()
        case = next((c for c in self._vm.project.analyses if c.id == cid), None)
        is_transient = case is not None and case.type == "Transient"
        self._damping_box.setVisible(is_transient)
        if is_transient:
            self._alpha_m.setValue(float(getattr(case, "rayleigh_alpha_m", 0.0)))
            self._beta_k.setValue(float(getattr(case, "rayleigh_beta_k", 0.0)))
            self._mode1_damping.setValue(
                float(getattr(case, "rayleigh_mode1_damping", 0.0) or 0.0),
            )

    def _case_items(self) -> list[tuple[str, int | str]]:
        """(label, data) of every case, then every combination when combinations can run."""
        project = self._vm.project
        if project is None:
            return []
        items: list[tuple[str, int | str]] = [
            (f"#{case.id}  {case.name or '(unnamed)'}  [{case.type}]", case.id)
            for case in project.analyses
        ]
        if self._case_results is not None:
            items += [
                (
                    f"Combination: {combo.name or '(unnamed)'}  "
                    f"[{COMBINATION_LABELS[combo.combination_type]}]",
                    f"combination:{combo.id}",
                )
                for combo in project.combinations
            ]
        return items

    def _refresh_cases(self, *_args: object) -> None:
        """Follow the model's cases, keeping the chosen one (and its damping) if it is still there."""
        if self._runner.is_running:
            return
        current = [
            (self._case_combo.itemText(i), self._case_combo.itemData(i))
            for i in range(self._case_combo.count())
        ]
        if current == self._case_items():
            return
        chosen = self._case_combo.currentData()
        self._populate_cases()
        index = self._case_combo.findData(chosen)
        if index >= 0:
            self._case_combo.setCurrentIndex(index)

    def _populate_cases(self) -> None:
        self._case_combo.clear()
        if self._vm.project is None:
            return
        for label, data in self._case_items():
            self._case_combo.addItem(label, userData=data)
        self._run_btn.setEnabled(self._case_combo.count() > 0)
        if self._case_combo.count() == 0:
            self._log.appendPlainText("No analysis cases. Define one in Analyze -> Cases...")

    def _on_run(self) -> None:
        if self._runner.is_running or self._vm.project is None:
            return
        case_id = self._case_combo.currentData()
        if isinstance(case_id, str) and case_id.startswith("combination:"):
            self.run_combination(int(case_id.split(":", 1)[1]))
            return
        case = next((c for c in self._vm.project.analyses if c.id == case_id), None)
        if case is None:
            return
        if case.type == "Transient":
            mode1 = float(self._mode1_damping.value())
            case = case.model_copy(
                update={
                    "rayleigh_alpha_m": float(self._alpha_m.value()),
                    "rayleigh_beta_k": float(self._beta_k.value()),
                    "rayleigh_mode1_damping": mode1 if mode1 > 0.0 else None,
                }
            )
        self._results = None
        self._log.clear()
        results_dir: Path | None = None
        if case.type == "Transient" and self._vm.path is not None:
            results_dir = self._vm.path.parent / f"{self._vm.path.stem}_results"
        try:
            self._runner.run(
                self._vm.project,
                case,
                results_dir=results_dir,
                project_path=self._vm.path,
            )
        except Exception as exc:
            self._log.appendPlainText(f"Could not start: {exc}")

    def select_combination(self, combination_id: int) -> None:
        """Pick a combination in the list (no-op when the list does not offer it)."""
        index = self._case_combo.findData(f"combination:{combination_id}")
        if index >= 0:
            self._case_combo.setCurrentIndex(index)

    def run_combination(self, combination_id: int) -> None:
        """Run what ``combination_id`` still needs, then combine; combine at once if nothing."""
        project = self._vm.project
        if project is None or self._case_results is None or self._runner.is_running:
            return
        self._results = None
        self._log.clear()
        combo = project.combination(combination_id)
        problems = combination_problems(project, combo)
        if problems:
            self._log.appendPlainText("--- Cannot combine ---")
            for problem in problems:
                self._log.appendPlainText(problem)
            return
        pruning = prune(project)
        reason = skip_reason(project, pruning, "combination", combination_id)
        if reason is not None:
            self._log.appendPlainText(
                f"'{combo.name}' is left out of runs and design: "
                f"{describe_skip(reason, 'combination')}."
            )
            if reason[0] == "empty":
                return
        missing = self._case_results.missing_cases(project, combination_id)
        if not missing:
            n = len(required_case_ids(effective_project(project, pruning), combination_id))
            self._log.appendPlainText(
                f"All {n} case(s) of '{combo.name}' have current results: combining without "
                "running."
            )
            self._combine(combination_id)
            return
        by_id = {c.id: c for c in project.analyses}
        names = ", ".join(f"'{by_id[cid].name}'" for cid in missing)
        self._log.appendPlainText(f"Running the case(s) '{combo.name}' needs: {names}.")
        self._pending_combination = combination_id
        try:
            self._runner.run_cases(
                project, [by_id[cid] for cid in missing], project_path=self._vm.path
            )
        except Exception as exc:
            self._pending_combination = None
            self._log.appendPlainText(f"Could not start: {exc}")

    def _combine(self, combination_id: int) -> None:
        project = self._vm.project
        if project is None or self._case_results is None:
            return
        try:
            combined = self._case_results.combine(project, combination_id)
        except (MissingCaseResultsError, ValueError) as exc:
            self._log.appendPlainText("--- Cannot combine ---")
            self._log.appendPlainText(str(exc))
            return
        self._results = combined
        for warning in combined.warnings:
            self._log.appendPlainText(f"Warning: {warning}")
        self._log.appendPlainText(f"--- Combination '{combined.combination_name}' ready. ---")
        self.combinationFinished.emit(combined)
        self._show_results_btn.setVisible(True)

    def _on_cancel(self) -> None:
        self._runner.cancel()

    def _on_started(self) -> None:
        self._log.appendPlainText("--- Analysis started ---")

    def _on_progress(self, step: int, total: int) -> None:
        if total > 0:
            self._progress.setRange(0, total)
            self._progress.setValue(step)

    def _on_cancelled(self) -> None:
        self._pending_combination = None
        self._log.appendPlainText("--- Cancelled ---")

    def _on_log(self, message: str) -> None:
        self._log.appendPlainText(message)

    def _on_finished(self, results: Any) -> None:
        self._results = results
        self._log.appendPlainText(f"--- Done: {describe_results(results)} ---")
        pending, self._pending_combination = self._pending_combination, None
        if pending is not None:
            self._combine(pending)
        self._show_results_btn.setVisible(True)
        self._show_results_btn.setDefault(True)

    def _on_failed(self, traceback_str: str) -> None:
        self._pending_combination = None
        self._log.appendPlainText("--- FAILED ---")
        self._log.appendPlainText(traceback_str)

    def _on_running_changed(self, running: bool) -> None:
        if running:
            self._show_results_btn.setVisible(False)
            self._progress.setRange(0, 0)  # busy until the first progress line
        self._progress.setVisible(running)
        self._run_btn.setEnabled(not running)
        self._cancel_btn.setEnabled(running and getattr(self._runner, "can_cancel", True))
        self._case_combo.setEnabled(not running)
