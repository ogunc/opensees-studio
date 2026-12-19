"""The window keeps pace with a child process that reports progress on every step.

The analysis CLI reports about a hundred progress lines per case, but nothing in the
runner relied on that: every line it read became a ``progress`` signal, and every
signal repaints the progress bars (milliseconds each in a busy window). A child that
reports 50 000 steps one by one now costs a handful of updates, the last one carries
the last step, and Cancel still stops it at once.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("PySide6")

from opensees_studio.child_cli import IN_PROCESS_ENV
from opensees_studio.core import StaticCase
from opensees_studio.viewmodels import analysis_runner
from opensees_studio.viewmodels.analysis_runner import AnalysisRunner

STEPS = 50_000
BUDGET_S = 5.0
"""Generous for a CI runner: this machine takes 0.3 s (0.7 s before the change)."""
MAX_UPDATES = 100
"""One update per 50 ms at most: 50 000 updates before the change."""

FLOOD = """
import json, sys, time
n = int(sys.argv[1]); pause = float(sys.argv[2])
print(json.dumps({{"type": "case_started", "case_id": 1, "case_name": "Flood"}}), flush=True)
for i in range(1, n + 1):
    sys.stdout.write(json.dumps({{"type": "progress", "case_id": 1, "step": i, "total": n}}) + "\\n")
    if pause:
        sys.stdout.flush(); time.sleep(pause)
sys.stdout.flush()
sys.exit(3)
"""


def _fake_child(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, steps: int, pause: float) -> None:
    script = tmp_path / "flood.py"
    script.write_text(FLOOD.format(), encoding="utf-8")
    monkeypatch.setattr(
        analysis_runner,
        "analysis_cli_command",
        lambda: [sys.executable, str(script), str(steps), str(pause)],
    )
    monkeypatch.delenv(IN_PROCESS_ENV, raising=False)


def _start(runner: AnalysisRunner, tmp_path: Path) -> None:
    runner._run_in_child([StaticCase(id=1, pattern_ids=[1])], tmp_path / "x.osmodel", None)


@pytest.mark.gui
def test_fifty_thousand_progress_lines_cost_a_handful_of_updates(
    qtbot: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_child(tmp_path, monkeypatch, STEPS, 0.0)
    runner = AnalysisRunner()
    shown: list[tuple[int, int]] = []
    runner.progress.connect(lambda step, total: shown.append((step, total)))
    start = time.monotonic()
    with qtbot.waitSignal(runner.failed, timeout=60_000):  # the fake reports no case
        _start(runner, tmp_path)
    elapsed = time.monotonic() - start
    assert shown[-1] == (STEPS, STEPS), "the last step is shown"
    assert len(shown) <= MAX_UPDATES, len(shown)
    assert elapsed < BUDGET_S, elapsed


@pytest.mark.gui
def test_cancel_stops_a_child_that_reports_every_step(
    qtbot: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_child(tmp_path, monkeypatch, STEPS, 0.001)
    runner = AnalysisRunner()
    shown: list[int] = []
    runner.progress.connect(lambda step, _total: shown.append(step))
    _start(runner, tmp_path)
    qtbot.waitUntil(lambda: bool(shown), timeout=30_000)
    start = time.monotonic()
    with qtbot.waitSignal(runner.cancelled, timeout=10_000):
        runner.cancel()
    assert time.monotonic() - start < analysis_runner.KILL_AFTER_TERMINATE_MS / 1000 + 2.0
    assert not runner.is_running
    assert 0 < shown[-1] < STEPS, "stopped part way"
