"""Help → Verify Calculations, run the way an analysis runs.

The analysis CLI solves the cases of the Verification Manual in a child process
(``--verify``) and prints one line per case; this object turns them into a
:class:`~opensees_studio.services.verification.record.VerificationRecord` that
grows while the child works.
"""

from __future__ import annotations

import json
import os
from typing import Any

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from opensees_studio.child_cli import analysis_cli_command, is_frozen
from opensees_studio.services import engines
from opensees_studio.services.stderr_tail import StderrTail
from opensees_studio.services.verification.record import CaseRecord, VerificationRecord
from opensees_studio.viewmodels.analysis_runner import (
    KILL_AFTER_TERMINATE_MS,
    STDERR_TAIL_LINES,
    _hide_child_console,
)


class VerificationRunner(QObject):
    """Solve the verification cases in a child process."""

    started = Signal(object)  # VerificationRecord, still empty
    caseFinished = Signal(object)  # CaseRecord
    #: The record and why it is not complete ("" when it is, or when the user stopped it).
    finished = Signal(object, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._process: QProcess | None = None
        self._stdout = b""
        self._stderr = StderrTail()
        self._error = ""
        self._cancelled = False
        self.record: VerificationRecord | None = None

    @property
    def is_running(self) -> bool:
        return self._process is not None

    def run(self, keys: tuple[str, ...] = ()) -> None:
        """Start the run (every case without ``keys``); ``finished`` always follows."""
        if self._process is not None:
            return
        self.record = None
        self._stdout, self._stderr = b"", StderrTail()
        self._error, self._cancelled = "", False
        process = QProcess(self)
        command = analysis_cli_command()
        process.setProgram(command[0])
        process.setArguments([*command[1:], "--verify", *keys])
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        # Where the solver is, when it is not in this environment (Options → Solver).
        for key, value in engines.child_environment().items():
            env.insert(key, value)
        process.setProcessEnvironment(env)
        if is_frozen() and os.name == "nt":
            _hide_child_console(process)
        process.readyReadStandardOutput.connect(self._on_stdout)
        process.readyReadStandardError.connect(self._on_stderr)
        process.finished.connect(self._on_finished)
        process.errorOccurred.connect(self._on_error)
        self._process = process
        process.start()

    def cancel(self) -> None:
        """Stop the child; what it finished stays in the record."""
        if self._process is None or self._cancelled:
            return
        self._cancelled = True
        self._process.terminate()
        QTimer.singleShot(KILL_AFTER_TERMINATE_MS, self._kill_if_alive)

    def _kill_if_alive(self) -> None:
        if self._process is not None:
            self._process.kill()

    def _on_stdout(self) -> None:
        if self._process is None:
            return
        self._stdout += bytes(self._process.readAllStandardOutput().data())
        while b"\n" in self._stdout:
            line, self._stdout = self._stdout.split(b"\n", 1)
            try:
                message = json.loads(line)
            except ValueError:
                continue
            self._handle(message)

    def _on_stderr(self) -> None:
        if self._process is not None:
            self._stderr.feed(bytes(self._process.readAllStandardError().data()))

    def _handle(self, message: dict[str, Any]) -> None:
        kind = message.get("type")
        if kind == "verification_started":
            self.record = VerificationRecord(
                total=int(message["total"]),
                version=str(message["version"]),
                solver=str(message["solver"]),
                system=str(message["system"]),
            )
            self.started.emit(self.record)
        elif kind == "verification_case" and self.record is not None:
            case = CaseRecord.from_dict(message["record"])
            self.record.cases.append(case)
            self.caseFinished.emit(case)
        elif kind == "error":
            self._error = str(message.get("message", ""))

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._error = "The verification could not start its process."
            self._finish()

    def _on_finished(self, exit_code: int, _status: QProcess.ExitStatus) -> None:
        self._on_stdout()
        self._on_stderr()
        complete = self.record is not None and self.record.complete
        if not complete and not self._error and not self._cancelled:
            tail = self._stderr.tail(STDERR_TAIL_LINES).strip()
            self._error = f"The process ended early (exit code {exit_code}).\n{tail}".strip()
        self._finish()

    def _finish(self) -> None:
        process, self._process = self._process, None
        if process is not None:
            process.deleteLater()
        self.finished.emit(self.record, "" if self._cancelled else self._error)
