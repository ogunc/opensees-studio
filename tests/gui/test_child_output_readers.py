"""Every reader of a child process's output splits each read once, not once per line.

Splitting what is left of the buffer after each line copies it once per line:
200 000 lines took 229 s that way on Windows, against under a second split once
per read. The Run All runner was fixed first (57f4b3a1); the batch runner and
the stability check now use the same ``child_cli.LineSplitter``. Each reader
here gets 200 000 lines in one read and must hand every line, the last one
intact, to its handler within the budget.
"""

from __future__ import annotations

import json
import time
from typing import Any

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QByteArray, QProcess

from opensees_studio.viewmodels.analysis_runner import AnalysisRunner
from opensees_studio.viewmodels.batch_runner import BatchRunner, _Running
from opensees_studio.viewmodels.stability_checker import StabilityChecker

LINES = 200_000
BUDGET_S = 10.0
"""Generous for a CI runner: about 0.3 s each here; the line-by-line split did not
finish 200 000 lines in minutes."""


class _FakeProcess:
    """Hands its whole output over on the first read, as a fast child fills the pipe."""

    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def readAllStandardOutput(self) -> QByteArray:
        payload, self._payload = self._payload, b""
        return QByteArray(payload)

    def state(self) -> QProcess.ProcessState:
        return QProcess.ProcessState.Running


def _payload() -> tuple[bytes, str]:
    lines = [
        json.dumps({"type": "progress", "case_id": 1, "step": step, "total": LINES})
        for step in range(1, LINES + 1)
    ]
    return ("\n".join(lines) + "\n").encode("utf-8"), lines[-1]


def _check(seen: list[str], last: str, elapsed: float) -> None:
    assert len(seen) == LINES
    assert seen[-1].strip() == last
    assert json.loads(seen[-1])["step"] == LINES
    assert elapsed < BUDGET_S, elapsed


@pytest.mark.gui
def test_the_run_all_runner_splits_each_read_once(qtbot: Any) -> None:
    payload, last = _payload()
    runner = AnalysisRunner()
    seen: list[str] = []
    runner._handle_line = seen.append  # type: ignore[method-assign]
    runner._process = _FakeProcess(payload)  # type: ignore[assignment]
    start = time.perf_counter()
    runner._on_stdout()
    _check(seen, last, time.perf_counter() - start)


@pytest.mark.gui
def test_the_batch_runner_splits_each_read_once(qtbot: Any) -> None:
    payload, last = _payload()
    runner = BatchRunner()
    seen: list[str] = []
    runner._handle = lambda _running, line: seen.append(line)  # type: ignore[method-assign]
    running = _Running(index=0, job=None, process=_FakeProcess(payload), clock=None)  # type: ignore[arg-type]
    start = time.perf_counter()
    runner._on_stdout(running)
    _check(seen, last, time.perf_counter() - start)


@pytest.mark.gui
def test_the_stability_check_splits_each_read_once(qtbot: Any) -> None:
    payload, last = _payload()
    checker = StabilityChecker()
    seen: list[str] = []
    checker._handle = seen.append  # type: ignore[method-assign]
    checker._process = _FakeProcess(payload)  # type: ignore[assignment]
    start = time.perf_counter()
    checker._on_stdout()
    _check(seen, last, time.perf_counter() - start)


@pytest.mark.gui
def test_a_line_cut_between_reads_arrives_whole(qtbot: Any) -> None:
    checker = StabilityChecker()
    seen: list[str] = []
    checker._handle = seen.append  # type: ignore[method-assign]
    text = (
        json.dumps({"type": "log", "message": "β = 0.5"}, ensure_ascii=False).encode("utf-8")
        + b"\n"
    )
    cut = text.index("β".encode()) + 1  # inside the two bytes of the Greek letter
    for part in (text[:cut], text[cut:]):
        checker._process = _FakeProcess(part)  # type: ignore[assignment]
        checker._on_stdout()
    assert seen == [text.decode("utf-8").strip()]
