"""A case whose steps were accepted out of balance warns in the Results panel and on
its row of the Model Explorer; a case without the warning shows nothing."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
pytest.importorskip("openseespy.opensees")

from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.step_balance import balance_notes
from opensees_studio.views.main_window import MainWindow
from tests.integration.test_step_balance import _bar

pytestmark = pytest.mark.gui


def _case_row(window: MainWindow, case_id: int):  # type: ignore[no-untyped-def]
    category = window._tree.categories["Analyses"]
    for i in range(category.childCount()):
        child = category.child(i)
        if child.data(0, 0x0100)[1] == case_id:
            return child
    raise AssertionError(f"no row for case {case_id}")


@pytest.mark.parametrize("test", ["FixedNumIter", "NormDispIncr"])
def test_the_warning_shows_in_the_panel_and_on_the_case(qtbot, test: str) -> None:  # type: ignore[no-untyped-def]
    project, case = _bar(test, 1 if test == "FixedNumIter" else 50)
    window = MainWindow()
    qtbot.addWidget(window)
    window._vm.adopt(project)
    results = OpenSeesRunner(window._vm.project).run(case)
    window.results_view.on_case_finished(results)
    window.results_view.on_finished(results)
    notes = balance_notes(results)
    panel = window.results_view.panel._warning
    row = _case_row(window, case.id)
    if test == "FixedNumIter":
        assert len(notes) == 1
        assert panel.isVisibleTo(window.results_view.panel)
        assert f"Warning: {notes[0]}" in panel.text()
        assert row.toolTip(0) == f"Warning: {notes[0]}"
        assert not row.icon(0).isNull()
        # A model change takes the results back, and the mark with them.
        window.results_view.drop()
        assert _case_row(window, case.id).toolTip(0) == ""
        assert not panel.isVisibleTo(window.results_view.panel)
    else:
        assert notes == []
        assert not panel.isVisibleTo(window.results_view.panel)
        assert row.toolTip(0) == ""
        assert row.icon(0).isNull()
