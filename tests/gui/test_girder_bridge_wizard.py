"""Define → Create Girder Bridge: the fields, the plan on the last page, one undo step."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtWidgets import QDialog, QMessageBox

from opensees_studio.core.bridges.aashto_lrfd import FOOT
from opensees_studio.views.dialogs.girder_bridge_wizard import GirderBridgeWizard

pytestmark = pytest.mark.gui


def test_the_fields_describe_example_2b(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = GirderBridgeWizard([])
    qtbot.addWidget(wizard)
    spec = wizard.spec()
    assert spec.spans == pytest.approx((90.0 * FOOT, 90.0 * FOOT))
    assert spec.girders == 4 and spec.roadway == pytest.approx(34.0 * FOOT)
    assert wizard._page_girders.isComplete()
    assert "2" in wizard._geometry_summary.text()
    loads = wizard.loads()
    assert loads.deck_thickness == pytest.approx(0.2159)
    assert loads.rebar_ratio == pytest.approx(0.01)
    wizard._girders.setValue(4)
    wizard._spans.setValue(3)
    assert len(wizard.spec().spans) == 3


def test_the_menu_builds_the_bridge_in_one_undo_step(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.new_project(ndm=3, ndf=6, dead_case=True, default_materials=True)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: pytest.fail(str(a[2])))
    monkeypatch.setattr(GirderBridgeWizard, "exec", lambda self: int(QDialog.DialogCode.Accepted))
    project = mw._vm.project
    before = project.model_dump()
    index = mw._vm.undo_stack.index()
    mw._refresh_action_enablement()
    action = mw.action("define.girder_bridge_wizard")
    assert action.isEnabled() and action is mw._act_girder_bridge_wizard

    action.trigger()

    assert mw._vm.undo_stack.index() == index + 1
    assert mw._vm.undo_stack.undoText() == "Create girder bridge"
    assert project.meta.workspace == "bridge"
    assert {p.name for p in project.load_patterns} >= {"DC2", "DW"}
    assert project.design is not None and project.design.girder_bridge is not None
    assert len(project.design.girder_bridge.lines) == 1
    mw._vm.undo_stack.undo()
    assert project.model_dump() == before


def test_the_last_page_plans_the_bridge(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core import Project
    from opensees_studio.core.bridges.girder import plan_girder_bridge

    project = Project(ndm=3, ndf=6)

    def planner(spec, section, loads):  # type: ignore[no-untyped-def]
        return plan_girder_bridge(project, spec, loads, section=section)

    wizard = GirderBridgeWizard([], planner=planner)
    qtbot.addWidget(wizard)
    wizard.show()
    while wizard.currentPage() is not wizard._page_deck:
        wizard.next()
    text = wizard._loads_summary.text()
    assert "members" in text and "DC1" in text
    assert wizard._page_deck.isComplete()
    wizard.close()
