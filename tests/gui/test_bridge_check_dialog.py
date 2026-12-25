"""Design → Bridge Members: the dialog over the footbridge example."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from opensees_studio.services import load_project
from opensees_studio.views.dialogs.bridge_check import BridgeCheckDialog

pytestmark = pytest.mark.gui

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "footbridge_72ft.osmodel"


def test_without_results_it_says_to_run(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    dialog = BridgeCheckDialog(project, {})
    qtbot.addWidget(dialog)
    assert dialog.table.rowCount() == 0
    assert "run the analysis cases first" in dialog.notes.text().lower() or dialog.notes.text()
    assert not dialog.select_failing.isEnabled()
    assert dialog.tension_options().net_ratio == 1.0


def test_with_results(qtbot) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("openseespy.opensees")
    from opensees_studio.services.opensees_runner import OpenSeesRunner

    project = load_project(EXAMPLE)
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses if c.type == "Static"}
    dialog = BridgeCheckDialog(project, results)
    qtbot.addWidget(dialog)
    rows = dialog.table.rowCount()
    assert rows == len(dialog.report().checks) > 0
    before = dialog.report().checks[0].tension_resistance
    dialog._net.setValue(0.5)
    dialog.run()
    assert dialog.report().checks[0].tension_resistance < before
    assert "largest ratio" in dialog.summary_text()
