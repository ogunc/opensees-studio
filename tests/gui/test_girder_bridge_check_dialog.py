"""Design → Girder Bridge: the dialog over the girder bridge example."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from opensees_studio.services import load_project
from opensees_studio.views.dialogs.girder_bridge_check import GirderBridgeCheckDialog

pytestmark = pytest.mark.gui

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "girder_bridge_2span.osmodel"


def test_without_results_it_says_to_run(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    dialog = GirderBridgeCheckDialog(project, {})
    qtbot.addWidget(dialog)
    assert dialog.table.rowCount() == 0
    assert "Influence girder" in dialog.error
    assert not dialog.select_failing.isEnabled()


def test_with_results(qtbot) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("openseespy.opensees")
    from opensees_studio.services.opensees_runner import OpenSeesRunner

    project = load_project(EXAMPLE)
    runner = OpenSeesRunner(project)
    results = {c.id: runner.run(c) for c in project.analyses}
    dialog = GirderBridgeCheckDialog(project, results)
    qtbot.addWidget(dialog)
    report = dialog.report()
    assert dialog.table.rowCount() == len(report.stations) > 0
    assert {s.girder for s in report.stations} == {"interior", "exterior"}
    assert not report.failing
    assert "largest ratio" in dialog.summary_text()
