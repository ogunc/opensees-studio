"""Define → Create Monopole: the segment table, the plan on the last page, one undo step."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtWidgets import QDialog, QMessageBox, QTableWidgetItem

from opensees_studio.core.towers.monopole import plan_monopole
from opensees_studio.views.dialogs.monopole_wizard import MonopoleWizard

pytestmark = pytest.mark.gui


def _window(qtbot, *, ndm: int = 3, ndf: int = 6):  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.new_project(ndm=ndm, ndf=ndf, dead_case=True, default_materials=True)
    return mw


def test_the_segment_table_reaches_the_spec(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = MonopoleWizard()
    qtbot.addWidget(wizard)
    spec = wizard.spec()
    assert spec.sides == 12 and len(spec.segments) == 3
    assert spec.height == pytest.approx(30.9)
    assert wizard._preview.line_count() > 0
    assert wizard.loads().appurtenances[0].elevation == pytest.approx(30.4)

    wizard._add_segment()
    assert len(wizard.spec().segments) == 4
    wizard._remove_segment()
    wizard._segments.setItem(1, 3, QTableWidgetItem("thin"))
    assert not wizard._page_pole.isComplete()
    assert "Segment 2" in wizard._pole_summary.text()
    wizard._segments.setItem(1, 3, QTableWidgetItem("0.006"))
    assert wizard._page_pole.isComplete()
    wizard._sides.setCurrentIndex(wizard._sides.findData(0))
    assert wizard.spec().sides == 0


def test_the_last_page_plans_the_pole(qtbot) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot)
    project = mw._vm.project
    wizard = MonopoleWizard(
        units=project.meta.units,
        planner=lambda spec, loads: plan_monopole(project, spec, loads=loads),
    )
    qtbot.addWidget(wizard)
    before = project.model_dump()
    wizard.show()
    for _ in range(2):
        wizard.next()
    assert wizard.currentPage() is wizard._page_wind
    assert "Wind on the pole" in wizard._wind_summary.text()
    assert wizard._page_wind.isComplete()
    assert project.model_dump() == before
    wizard.close()


def test_the_menu_builds_the_pole_in_one_undo_step(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: pytest.fail(str(a[2])))
    monkeypatch.setattr(MonopoleWizard, "exec", lambda self: int(QDialog.DialogCode.Accepted))
    project = mw._vm.project
    before = project.model_dump()
    index = mw._vm.undo_stack.index()
    mw._refresh_action_enablement()
    action = mw.action("define.monopole_wizard")
    assert action.isEnabled() and action is mw._act_monopole_wizard

    action.trigger()

    assert mw._vm.undo_stack.index() == index + 1
    assert mw._vm.undo_stack.undoText() == "Create monopole"
    assert project.meta.workspace == "tower"
    assert "Comb: 1.2D + 1.0 WIND 0°" in [c.name for c in project.analyses]
    mw._vm.undo_stack.undo()
    assert project.model_dump() == before
    mw._vm.undo_stack.redo()
    project.validate_references()


def test_a_2d_project_is_refused(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot, ndm=2, ndf=3)
    said: list[str] = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: said.append(str(a[2])))
    monkeypatch.setattr(MonopoleWizard, "exec", lambda self: pytest.fail("no wizard"))
    mw.generators.create_monopole()
    assert said and "3D frame model" in said[0]


def test_a_pole_has_no_pattern_loads(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = MonopoleWizard()
    qtbot.addWidget(wizard)
    wizard.show()
    assert not wizard._wind.patterns.isVisible()
    assert wizard.loads().wind.patterns is False
