"""Define → Create Guyed Mast: the guys table, the plan on the last page, one undo step."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtWidgets import QDialog, QMessageBox, QTableWidgetItem

from opensees_studio.views.dialogs.guyed_wizard import GuyedWizard

pytestmark = pytest.mark.gui


def _window(qtbot, *, ndm: int = 3, ndf: int = 6):  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.new_project(ndm=ndm, ndf=ndf, dead_case=True, default_materials=True)
    return mw


def test_the_guys_table_reaches_the_levels(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = GuyedWizard([])
    qtbot.addWidget(wizard)
    spec = wizard.spec()
    assert spec.taper_height == 0.0 and spec.base_width == spec.top_width
    guys = wizard.guys()
    assert [g.strand for g in guys] == ["EHS 3/8", "EHS 1/2"]
    assert guys[1].elevation == pytest.approx(spec.height)
    wizard.guys_table.setItem(0, 1, QTableWidgetItem("far"))
    assert not wizard._page_guys.isComplete()
    wizard.guys_table.setItem(0, 1, QTableWidgetItem("20"))
    assert wizard._page_guys.isComplete() and wizard.guys()[0].anchor_radius == 20.0
    wizard._remove_guy()
    wizard._remove_guy()
    assert not wizard._page_guys.isComplete()


def test_the_menu_builds_the_mast_in_one_undo_step(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: pytest.fail(str(a[2])))
    monkeypatch.setattr(GuyedWizard, "exec", lambda self: int(QDialog.DialogCode.Accepted))
    project = mw._vm.project
    before = project.model_dump()
    index = mw._vm.undo_stack.index()
    mw._refresh_action_enablement()
    action = mw.action("define.guyed_wizard")
    assert action.isEnabled() and action is mw._act_guyed_wizard

    action.trigger()

    assert mw._vm.undo_stack.index() == index + 1
    assert mw._vm.undo_stack.undoText() == "Create guyed mast"
    assert project.meta.workspace == "tower"
    assert any(g.name.startswith("Guys EHS") for g in project.groups)
    assert all(c.algorithm == "Newton" for c in project.analyses if c.name != "DEAD")
    mw._vm.undo_stack.undo()
    assert project.model_dump() == before
    mw._vm.undo_stack.redo()
    project.validate_references()


def test_the_last_page_plans_the_mast(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core import Project
    from opensees_studio.core.towers.guyed import plan_guyed

    project = Project()
    wizard: GuyedWizard | None = None

    def planner(spec, sections, loads):  # type: ignore[no-untyped-def]
        assert wizard is not None
        return plan_guyed(project, spec, wizard.guys(), sections=sections, loads=loads)

    wizard = GuyedWizard([], planner=planner)
    qtbot.addWidget(wizard)
    wizard.show()
    while wizard.currentPage() is not wizard._page_wind:
        wizard.next()
    assert "members" in wizard._wind_summary.text()
    assert wizard._page_wind.isComplete()
    wizard.close()
