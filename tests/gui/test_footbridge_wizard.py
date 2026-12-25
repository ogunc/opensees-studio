"""Define → Create Pedestrian Bridge: the fields, the plan on the last page, one undo step."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtWidgets import QDialog, QMessageBox

from opensees_studio.core.bridges.aashto_lrfd import FOOT
from opensees_studio.views.dialogs.footbridge_wizard import FootbridgeWizard

pytestmark = pytest.mark.gui


def test_the_fields_describe_the_guides_example(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = FootbridgeWizard([])
    qtbot.addWidget(wizard)
    spec = wizard.spec()
    assert spec.half_through and spec.end_posts == "vertical"
    assert spec.span == pytest.approx(72.0 * FOOT) and spec.panels == 12
    assert wizard._page_geometry.isComplete()
    assert "H5" in wizard._geometry_summary.text()
    wizard._width.setValue(4.0)
    wizard._deck.setValue(3.5)
    assert "H10" in wizard._geometry_summary.text()
    loads = wizard.loads()
    assert loads.wind is not None and loads.wind.importance == pytest.approx(1.15)
    wizard._wind_on.setChecked(False)
    assert wizard.loads().wind is None
    assert not wizard._kz.isEnabled()


def test_the_menu_builds_the_bridge_in_one_undo_step(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.new_project(ndm=3, ndf=6, dead_case=True, default_materials=True)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: pytest.fail(str(a[2])))
    monkeypatch.setattr(FootbridgeWizard, "exec", lambda self: int(QDialog.DialogCode.Accepted))
    project = mw._vm.project
    before = project.model_dump()
    index = mw._vm.undo_stack.index()
    mw._refresh_action_enablement()
    action = mw.action("define.footbridge_wizard")
    assert action.isEnabled() and action is mw._act_footbridge_wizard

    action.trigger()

    assert mw._vm.undo_stack.index() == index + 1
    assert mw._vm.undo_stack.undoText() == "Create pedestrian bridge"
    assert project.meta.workspace == "bridge"
    assert any(p.name == "PL" for p in project.load_patterns)
    assert any(c.name == "Strength III WS +Y max" for c in project.combinations)
    mw._vm.undo_stack.undo()
    assert project.model_dump() == before


def test_the_last_page_plans_the_bridge(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core import Project
    from opensees_studio.core.bridges.footbridge import plan_footbridge

    project = Project(ndm=3, ndf=6)

    def planner(spec, sections, loads):  # type: ignore[no-untyped-def]
        return plan_footbridge(project, spec, sections=sections, loads=loads)

    wizard = FootbridgeWizard([], planner=planner)
    qtbot.addWidget(wizard)
    wizard.show()
    while wizard.currentPage() is not wizard._page_loads:
        wizard.next()
    text = wizard._loads_summary.text()
    assert "members" in text and "Pz" in text
    assert wizard._page_loads.isComplete()
    wizard.close()
