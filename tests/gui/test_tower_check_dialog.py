"""Design → Tower Members (TIA-222-H): the dialog lists every member of the tower."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("openseespy.opensees")

from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.persistence import load_project
from opensees_studio.views.dialogs.tower_check import TowerCheckDialog

pytestmark = pytest.mark.gui

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "tower_lattice_30m.osmodel"


def test_the_dialog_checks_the_example(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses[:3]}
    dialog = TowerCheckDialog(project, results)
    qtbot.addWidget(dialog)
    report = dialog.report()
    assert report is not None and len(report.members) == len(project.elements)
    assert dialog.table.rowCount() == len(project.elements)
    # Combinations whose cases did not run are named in the notes.
    assert "skipped" in dialog.notes.text()
    first = dialog.table.item(0, 10).text()
    assert float(first) == pytest.approx(report.max_ratio, rel=1e-3)
    before = [m.klr for m in report.members if m.role != "leg"]
    dialog.multi_bolt.setChecked(True)
    after = [m.klr for m in dialog.report().members if m.role != "leg"]  # type: ignore[union-attr]
    assert len(after) == len(before)
    dialog.standard.setCurrentIndex(1)
    asce = dialog.report()
    assert asce is not None and len(asce.members) == len(project.elements)
    assert "ASCE 10-15" in dialog.windowTitle()
    assert [m.klr for m in asce.members] != [m.klr for m in report.members]


def test_without_results_the_dialog_says_so(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    dialog = TowerCheckDialog(project, {})
    qtbot.addWidget(dialog)
    assert not dialog.report().members  # type: ignore[union-attr]
    assert not dialog.select_failing.isEnabled()


def test_a_monopole_fills_the_pole_table(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE.with_name("monopole_30m.osmodel"))
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses}
    dialog = TowerCheckDialog(project, results)
    qtbot.addWidget(dialog)
    report = dialog.report()
    assert report is not None and not report.members
    assert dialog.poles.rowCount() == len(report.poles) == len(project.elements)
    assert dialog.poles.item(0, 2).text() == "12"
    assert float(dialog.poles.item(0, 13).text()) == pytest.approx(report.max_ratio, rel=1e-3)
