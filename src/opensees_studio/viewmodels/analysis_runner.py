"""AnalysisRunner: Qt-aware controller that runs a case in a child process.

The Run dialog talks to this; it never touches QProcess or QThread
itself. By default the runner writes the pre-run snapshot, starts
``python -m opensees_studio.run`` with :class:`QProcess`, turns the JSON
line protocol into the signals below and loads the results from the
output directory when the child exits with code 0. A hard exit inside
OpenSees therefore ends the child, not the application.

``OPENSEES_STUDIO_IN_PROCESS=1`` switches to the previous in-process
mode (an :class:`~opensees_studio.services.qt_workers.AnalysisWorker` on
a ``QThread``) for debugging and for tests that need it. Cancel is not
available there: ``ops.analyze`` blocks the worker thread.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QThread, QTimer, Signal

from opensees_studio.child_cli import (
    ALLOW_CUSTOM_COMMANDS_FLAG,
    analysis_cli_command,
    in_process_mode,
    is_frozen,
)
from opensees_studio.core import Project
from opensees_studio.diagnostics.performance import perf
from opensees_studio.services import engines, write_run_snapshot
from opensees_studio.services.qt_workers import AnalysisWorker
from opensees_studio.services.result_store import load_results

CREATE_NO_WINDOW = 0x08000000
"""Windows process creation flag: no console window for the child."""


def _hide_child_console(process: QProcess) -> None:
    """Run the frozen child without flashing a console window on Windows.

    A ``--noconsole`` bundle re-runs itself for the analysis; Windows gives
    that child its own console unless it is created with ``CREATE_NO_WINDOW``.
    Qt exposes the creation flags through a modifier callable, which older
    bindings do not have — the child then still runs, it just shows a window.
    """
    modifier = getattr(process, "setCreateProcessArgumentsModifier", None)
    if modifier is None:  # pragma: no cover - depends on the Qt binding
        return

    def _apply(args: object) -> None:  # pragma: no cover - Windows only
        args.flags |= CREATE_NO_WINDOW  # type: ignore[attr-defined]

    modifier(_apply)


STDERR_TAIL_LINES = 40
KILL_AFTER_TERMINATE_MS = 1500
NO_STDERR_PLACEHOLDER = "(no stderr output was captured)"

SOLVER_BANNERS = ("eigen solver is VERY SLOW",)
"""Informational OpenSees lines about solver speed. They never reach the run log; they
stay in the raw stderr capture, which the failure report shows only when a run fails."""


PROGRESS_INTERVAL_S = 0.05
"""At most one ``progress`` signal per this many seconds: every update repaints the
progress bars, which costs milliseconds in a busy window. The last value of a case
is always delivered (before the next case starts and when the process ends)."""


def is_solver_banner(line: str) -> bool:
    """True for an OpenSees solver-speed banner line."""
    return any(marker in line for marker in SOLVER_BANNERS)


OVERRIDE_STEM_MAX = 200
"""Longest case-id stem kept in the override file name, in characters.

``case_`` + stem + ``.override.json`` must stay below the 255-byte limit of
one file-name component. Joining the ids of a large run (125 generated
combinations, for example) blew past it, and writing the file failed with
``ENAMETOOLONG`` before the solver could start.
"""


def _override_path(out_dir: Path, cases: list[Any]) -> Path:
    """Return the run-time override file path for ``cases``.

    Short runs keep the readable ``case_<ids>.override.json`` name. Long ones
    replace the id list with a case count and a hash, so the name cannot
    exceed the filesystem limit.
    """
    stem = "_".join(str(c.id) for c in cases)
    if len(stem) > OVERRIDE_STEM_MAX:
        digest = hashlib.sha1(stem.encode("utf-8")).hexdigest()[:12]
        stem = f"{len(cases)}cases_{digest}"
    return out_dir / f"case_{stem}.override.json"


def _write_case_overrides(out_dir: Path, cases: list[Any]) -> Path:
    """Write the run-time overrides beside the snapshot and return their path."""
    override = _override_path(out_dir, cases)
    override.write_text(
        json.dumps([c.model_dump(mode="json", by_alias=True) for c in cases]),
        encoding="utf-8",
    )
    return override


class AnalysisRunner(QObject):
    """Run an analysis case in a child process (or on a thread in in-process mode)."""

    started = Signal()
    log = Signal(str)
    finished = Signal(object)  # StaticResults / ModalResults / TransientResults / ...
    caseFinished = Signal(object)  # results of each case of a run, before ``finished``
    failed = Signal(str)  # human-readable report: exit code, error, stderr tail
    runningChanged = Signal(bool)
    progress = Signal(int, int)  # completed steps, total steps of the running case
    caseStarted = Signal(int, int, str)  # 1-based index, number of cases of the run, name
    cancelled = Signal()
    processFailed = Signal(int, str, str)  # exit code, last error line, stderr tail

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._thread: QThread | None = None
        self._worker: AnalysisWorker | None = None
        self._process: QProcess | None = None
        self._is_running = False
        self._cancel_requested = False
        self._stdout_buffer = ""
        self._stderr = ""
        self._last_error: dict[str, str] | None = None
        self._finished_entries: list[dict[str, Any]] = []
        self._out_dir: Path | None = None
        self._run_started_at: float | None = None
        #: True when ``_out_dir`` is a throwaway directory this runner created
        #: (no caller-supplied ``results_dir``), so it must remove it again.
        self._out_dir_is_temp = False
        self._last_results: Any = None
        self.last_exit_code: int | None = None
        self._case_count = 0  # cases of the current run
        self._case_index = 0  # how many of them have started
        #: The newest progress not shown yet, and when progress was last shown.
        self._pending_progress: tuple[int, int] | None = None
        self._progress_shown_at = float("-inf")
        self._progress_timer = QTimer(self)
        self._progress_timer.setSingleShot(True)
        self._progress_timer.timeout.connect(self._flush_progress)

    # ── public API ───────────────────────────────────────────────────
    @property
    def is_running(self) -> bool:
        return self._is_running

    @property
    def can_cancel(self) -> bool:
        """True while a child process is running (in-process runs cannot be cancelled)."""
        return self._is_running and self._process is not None

    def run(
        self,
        project: Project,
        case: Any,
        results_dir: Path | None = None,
        project_path: Path | None = None,
    ) -> None:
        """Run ``case`` of ``project``.

        Before anything else the project is written to its pre-run
        snapshot (next to ``project_path``, or in the app data directory
        for a never-saved project), so a solver crash cannot take unsaved
        work with it. The snapshot is also the input of the child process.
        """
        self.run_cases(project, [case], results_dir=results_dir, project_path=project_path)

    def run_cases(
        self,
        project: Project,
        cases: list[Any],
        results_dir: Path | None = None,
        project_path: Path | None = None,
    ) -> None:
        """Run ``cases`` of ``project`` in order, in one child process.

        ``caseFinished`` fires for each case once the child has exited
        successfully, then ``finished`` with the results of the last one. A
        failure in any case fails the run, as for a single case.
        """
        if self._is_running:
            raise RuntimeError("Another analysis is already running.")
        if not cases:
            raise ValueError("No analysis case to run.")

        self._last_results = None
        self._out_dir_is_temp = False
        self._run_started_at = time.perf_counter()
        self._case_count = len(cases)
        self._case_index = 0
        with perf.span("analysis.snapshot"):
            snapshot = write_run_snapshot(project, project_path)
        self.log.emit(f"Snapshot written: {snapshot}")

        if in_process_mode():
            self._run_in_process(project, list(cases), results_dir)
        else:
            self._run_in_child(list(cases), snapshot, results_dir)

    def cancel(self) -> None:
        """Stop the running child process: terminate, then kill after a short timeout."""
        if self._process is None or not self._is_running:
            return
        if self._cancel_requested:
            return
        self._cancel_requested = True
        self.log.emit("Cancelling analysis ...")
        self._process.terminate()
        QTimer.singleShot(KILL_AFTER_TERMINATE_MS, self._kill_if_alive)

    # ── in-process mode ──────────────────────────────────────────────
    def _run_in_process(self, project: Project, cases: list[Any], results_dir: Path | None) -> None:
        self.log.emit("Running in-process (OPENSEES_STUDIO_IN_PROCESS is set).")
        self._thread = QThread(self)
        self._worker = AnalysisWorker(project, cases, results_dir=results_dir)
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.started.connect(self._on_started)
        self._worker.log.connect(self._emit_log)
        self._worker.caseFinished.connect(self.caseFinished.emit)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)

        self._set_running(True)
        self._thread.start()

    # ── child process mode ───────────────────────────────────────────
    def _run_in_child(self, cases: list[Any], snapshot: Path, results_dir: Path | None) -> None:
        self._out_dir_is_temp = results_dir is None
        out_dir = results_dir or Path(tempfile.mkdtemp(prefix="osstudio_"))
        out_dir.mkdir(parents=True, exist_ok=True)
        # The dialog may pass a modified copy of the case (run-time damping
        # overrides): it travels beside the snapshot, never inside it.
        override = _write_case_overrides(out_dir, cases)

        self._out_dir = out_dir
        self._stdout_buffer = ""
        self._pending_progress = None
        self._progress_shown_at = float("-inf")
        self._stderr = ""
        self._last_error = None
        self._finished_entries = []
        self._cancel_requested = False
        self.last_exit_code = None

        process = QProcess(self)
        command = analysis_cli_command()
        process.setProgram(command[0])
        # Unbuffered child: whatever it wrote before a hard exit reaches the pipe.
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        # Where the solver is, when it is not in this environment (Options → Solver).
        for key, value in engines.child_environment().items():
            env.insert(key, value)
        process.setProcessEnvironment(env)
        process.setArguments(
            [
                *command[1:],
                "--project",
                str(snapshot),
                "--cases",
                *(str(c.id) for c in cases),
                "--out",
                str(out_dir),
                "--case-override",
                str(override),
                # A block is enabled here only once the user trusted the file.
                ALLOW_CUSTOM_COMMANDS_FLAG,
            ]
        )
        if is_frozen() and os.name == "nt":
            _hide_child_console(process)
        process.readyReadStandardOutput.connect(self._on_stdout)
        process.readyReadStandardError.connect(self._on_stderr)
        process.started.connect(self._on_started)
        process.finished.connect(self._on_process_finished)
        process.errorOccurred.connect(self._on_process_error)
        self._process = process

        self._set_running(True)
        self.log.emit(f"Starting analysis process: {' '.join(command)}")
        process.start()

    def _kill_if_alive(self) -> None:
        if self._process is not None and self._process.state() != QProcess.ProcessState.NotRunning:
            self.log.emit("Analysis process did not stop; killing it.")
            self._process.kill()

    def _on_stdout(self) -> None:
        if self._process is None:
            return
        chunk = bytes(self._process.readAllStandardOutput()).decode("utf-8", errors="replace")
        # One split per chunk: splitting the rest of the buffer again after each line
        # copies it once per line, which grows with the square of the chunk.
        *lines, self._stdout_buffer = (self._stdout_buffer + chunk).split("\n")
        for line in lines:
            self._handle_line(line.strip())

    def _on_stderr(self) -> None:
        if self._process is None:
            return
        self._stderr += bytes(self._process.readAllStandardError()).decode(
            "utf-8", errors="replace"
        )

    def _handle_line(self, line: str) -> None:
        if not line:
            return
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            self._emit_log(line)
            return
        kind = payload.get("type")
        if kind == "log":
            self._emit_log(str(payload.get("message", "")))
        elif kind == "progress":
            self._queue_progress(int(payload.get("step", 0)), int(payload.get("total", 0)))
        elif kind == "case_started":
            self._flush_progress()
            # The log line that follows says the same; this feeds the status bar.
            self._case_index += 1
            self.caseStarted.emit(
                self._case_index,
                max(self._case_count, self._case_index),
                str(payload.get("case_name", "")),
            )
        elif kind == "case_finished":
            self._flush_progress()
            self._finished_entries.append(payload)
        elif kind == "error":
            self._last_error = {
                "message": str(payload.get("message", "")),
                "traceback": str(payload.get("traceback", "")),
            }
            self.log.emit(f"Error: {self._last_error['message']}")

    def _queue_progress(self, step: int, total: int) -> None:
        """Show ``step`` of ``total`` now, or with the next update within the interval."""
        self._pending_progress = (step, total)
        if time.monotonic() - self._progress_shown_at >= PROGRESS_INTERVAL_S:
            self._flush_progress()
        elif not self._progress_timer.isActive():
            self._progress_timer.start(round(PROGRESS_INTERVAL_S * 1000))

    def _flush_progress(self) -> None:
        """Emit the newest progress not shown yet, if any."""
        self._progress_timer.stop()
        if self._pending_progress is None:
            return
        step, total = self._pending_progress
        self._pending_progress = None
        self._progress_shown_at = time.monotonic()
        self.progress.emit(step, total)

    def _emit_log(self, message: str) -> None:
        if not is_solver_banner(message):
            self.log.emit(message)

    def _stderr_tail(self) -> str:
        lines = self._stderr.splitlines()
        return "\n".join(lines[-STDERR_TAIL_LINES:])

    def _on_process_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart and self._process is not None:
            self.last_exit_code = -1
            report = (
                f"The analysis process could not be started: {self._process.errorString()}\n"
                f"Program: {sys.executable}"
            )
            self.processFailed.emit(-1, report, "")
            self._on_failed(report)

    def _on_process_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        if self._process is None:
            return
        self._on_stdout()
        self._on_stderr()
        if self._stdout_buffer.strip():
            self._handle_line(self._stdout_buffer.strip())
            self._stdout_buffer = ""
        self._flush_progress()
        crashed = exit_status == QProcess.ExitStatus.CrashExit
        self.last_exit_code = exit_code if not crashed else (exit_code or -2)

        if self._cancel_requested:
            self.log.emit("Analysis cancelled.")
            self._record_run_wall()
            self.cancelled.emit()
            self._teardown()
            return

        if exit_code == 0 and not crashed:
            try:
                if not self._finished_entries or self._out_dir is None:
                    raise RuntimeError("The analysis process reported no finished case.")
                all_results = [
                    load_results(entry, self._out_dir) for entry in self._finished_entries
                ]
                results = all_results[-1]
                # The temp directory is kept while any of them streams from its .h5.
                self._last_results = next(
                    (r for r in all_results if getattr(r, "h5_path", None) is not None),
                    results,
                )
            except Exception:
                self._on_failed(
                    "Results could not be loaded from the analysis output:\n"
                    + traceback.format_exc()
                )
                return
            for case_results in all_results:
                self.caseFinished.emit(case_results)
            self._on_finished(results)
            return

        # Non-zero exit or death: report code, last error line and the stderr tail.
        tail = self._stderr_tail()
        status = "crashed" if crashed else f"exited with code {exit_code}"
        parts = [f"The analysis process {status}."]
        if self._last_error is not None:
            parts.append(f"Last error: {self._last_error['message']}")
            if self._last_error["traceback"].strip():
                parts.append(self._last_error["traceback"].rstrip())
        else:
            parts.append(
                "No error line was reported: the process died (hard exit inside OpenSees)."
            )
        parts.append(f"--- stderr (last {STDERR_TAIL_LINES} lines) ---")
        parts.append(tail if tail.strip() else NO_STDERR_PLACEHOLDER)
        last_error = self._last_error["message"] if self._last_error is not None else ""
        self.processFailed.emit(self.last_exit_code, last_error, tail)
        self._on_failed("\n".join(parts))

    # ── slots shared by both modes ───────────────────────────────────
    def _on_started(self) -> None:
        self.started.emit()

    def _on_finished(self, results: Any) -> None:
        self._record_run_wall()
        self.finished.emit(results)
        self._teardown()

    def _on_failed(self, report: str) -> None:
        self._record_run_wall()
        self.failed.emit(report)
        self._teardown()

    def _record_run_wall(self) -> None:
        """Record the parent-observed duration, including the child process."""
        started = self._run_started_at
        self._run_started_at = None
        if started is not None:
            perf.record("analysis.run_wall", (time.perf_counter() - started) * 1000.0)

    def _set_running(self, running: bool) -> None:
        self._is_running = running
        self.runningChanged.emit(running)

    def _discard_temp_out_dir(self) -> None:
        """Remove the throwaway results directory of a finished run.

        ``load_results`` materializes every result kind in memory except
        ``TransientResults``, which streams its history from the ``.h5`` file;
        a transient run without a project path therefore keeps its directory
        (it is the only thing that can read the history back). A caller that
        passed ``results_dir`` owns that directory and it is never touched.
        """
        out_dir, is_temp, results = self._out_dir, self._out_dir_is_temp, self._last_results
        if is_temp and out_dir is not None and getattr(results, "h5_path", None) is None:
            shutil.rmtree(out_dir, ignore_errors=True)
        self._out_dir = None
        self._out_dir_is_temp = False
        self._last_results = None

    def _teardown(self) -> None:
        self._progress_timer.stop()
        self._pending_progress = None
        self._discard_temp_out_dir()
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait()
        if self._worker is not None:
            self._worker.deleteLater()
        if self._thread is not None:
            self._thread.deleteLater()
        if self._process is not None:
            if self._process.state() != QProcess.ProcessState.NotRunning:
                self._process.kill()
                self._process.waitForFinished(2000)
            self._process.deleteLater()
        self._worker = None
        self._thread = None
        self._process = None
        self._cancel_requested = False
        self._set_running(False)
