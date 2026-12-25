"""Define → Create Truss Bridge: the fields, the plan on the last page, one undo step."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtWidgets import QDialog, QMessageBox

from opensees_studio.views.dialogs.bridge_wizard import TrussBridgeWizard

pytestmark = pytest.mark.gui


def _window(qtbot, *, ndm: int = 3, ndf: int = 6):  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.new_project(ndm=ndm, ndf=ndf, dead_case=True, default_materials=True)
    return mw


def test_the_fields_describe_the_bridge(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = TrussBridgeWizard([])
    qtbot.addWidget(wizard)
    spec = wizard.spec()
    assert (spec.truss_type, spec.panels, spec.stringers) == ("pratt", 8, 4)
    assert wizard._page_geometry.isComplete()
    assert "members" in wizard._geometry_summary.text()
    wizard._roadway.setValue(12.0)
    assert not wizard._page_geometry.isComplete()
    wizard._roadway.setValue(7.4)
    wizard._type.setCurrentIndex(1)
    assert wizard.spec().truss_type == "warren"
    assert wizard._page_geometry.isComplete()
    loads = wizard.loads()
    assert loads.slab_thickness == pytest.approx(0.2)
    assert loads.wind is not None and loads.wind.exposure == "C"
    wizard._wind_on.setChecked(False)
    assert wizard.loads().wind is None
    assert not wizard._speed.isEnabled()


def test_the_menu_builds_the_bridge_in_one_undo_step(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: pytest.fail(str(a[2])))
    monkeypatch.setattr(TrussBridgeWizard, "exec", lambda self: int(QDialog.DialogCode.Accepted))
    project = mw._vm.project
    before = project.model_dump()
    index = mw._vm.undo_stack.index()
    mw._refresh_action_enablement()
    action = mw.action("define.truss_bridge_wizard")
    assert action.isEnabled() and action is mw._act_truss_bridge_wizard

    action.trigger()

    assert mw._vm.undo_stack.index() == index + 1
    assert mw._vm.undo_stack.undoText() == "Create truss bridge"
    assert project.meta.workspace == "bridge"
    assert any(p.name == "WS +Y" for p in project.load_patterns)
    assert any(c.name == "Strength I (DC, DW)" for c in project.combinations)
    assert any(c.type == "InfluenceLine" for c in project.analyses)
    mw._vm.undo_stack.undo()
    assert project.model_dump() == before
    mw._vm.undo_stack.redo()
    project.validate_references()


def test_a_2d_model_is_refused(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot, ndm=2, ndf=3)
    told: list[str] = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: told.append(a[2]))
    mw.generators.create_truss_bridge()
    assert told and "3D frame" in told[0]


def test_the_last_page_plans_the_bridge(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core import Project
    from opensees_studio.core.bridges.truss import plan_truss_bridge

    project = Project(ndm=3, ndf=6)

    def planner(spec, sections, loads):  # type: ignore[no-untyped-def]
        return plan_truss_bridge(project, spec, sections=sections, loads=loads)

    wizard = TrussBridgeWizard([], planner=planner)
    qtbot.addWidget(wizard)
    wizard.show()
    while wizard.currentPage() is not wizard._page_loads:
        wizard.next()
    text = wizard._loads_summary.text()
    assert "members" in text and "KZ" in text and "design lane" in text
    assert wizard._page_loads.isComplete()
    wizard._exposure.setCurrentIndex(0)
    assert wizard._page_loads.isComplete()
    wizard.close()
