"""Define → Create Elevated Tank: the fields, the plan on the last page, one undo step."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtWidgets import QDialog, QMessageBox

from opensees_studio.views.dialogs.tank_wizard import ElevatedTankWizard

pytestmark = pytest.mark.gui


def _window(qtbot, *, ndm: int = 3, ndf: int = 6):  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.new_project(ndm=ndm, ndf=ndf, dead_case=True, default_materials=True)
    return mw


def test_the_fields_describe_the_tank(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = ElevatedTankWizard([])
    qtbot.addWidget(wizard)
    spec = wizard.spec()
    assert (spec.columns, spec.panels) == (4, 3)
    assert wizard._page_geometry.isComplete()
    assert "m³" in wizard._geometry_summary.text()
    wizard._top_radius.setValue(9.0)
    assert not wizard._page_geometry.isComplete()
    wizard._top_radius.setValue(3.0)
    assert wizard._page_geometry.isComplete()
    assert wizard.rod_diameter() == pytest.approx(0.0254)
    loads = wizard.loads()
    assert loads.wind is not None and loads.seismic is not None
    assert loads.seismic.period is None and loads.seismic.risk_category == 4
    wizard._wind_on.setChecked(False)
    wizard._period.setValue(1.5)
    loads = wizard.loads()
    assert loads.wind is None
    assert loads.seismic is not None and loads.seismic.period == 1.5


def test_the_menu_builds_the_tank_in_one_undo_step(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: pytest.fail(str(a[2])))
    monkeypatch.setattr(ElevatedTankWizard, "exec", lambda self: int(QDialog.DialogCode.Accepted))
    project = mw._vm.project
    before = project.model_dump()
    index = mw._vm.undo_stack.index()
    mw._refresh_action_enablement()
    action = mw.action("define.elevated_tank_wizard")
    assert action.isEnabled() and action is mw._act_elevated_tank_wizard

    action.trigger()

    assert mw._vm.undo_stack.index() == index + 1
    assert mw._vm.undo_stack.undoText() == "Create elevated tank"
    assert project.meta.workspace == "tank"
    assert any(p.name == "WATER" for p in project.load_patterns)
    assert any(c.name == "D + WATER" for c in project.combinations)
    assert all(c.algorithm == "Newton" for c in project.analyses if c.name.startswith("Comb: "))
    mw._vm.undo_stack.undo()
    assert project.model_dump() == before
    mw._vm.undo_stack.redo()
    project.validate_references()


def test_a_2d_model_is_refused(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot, ndm=2, ndf=3)
    told: list[str] = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: told.append(a[2]))
    mw.generators.create_elevated_tank()
    assert told and "3D frame" in told[0]


def test_the_last_page_plans_the_tank(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core import Project
    from opensees_studio.core.tanks.elevated import plan_elevated_tank

    project = Project(ndm=3, ndf=6)

    def planner(spec, sections, rod, loads):  # type: ignore[no-untyped-def]
        return plan_elevated_tank(project, spec, sections=sections, rod_diameter=rod, loads=loads)

    wizard = ElevatedTankWizard([], planner=planner)
    qtbot.addWidget(wizard)
    wizard.show()
    while wizard.currentPage() is not wizard._page_loads:
        wizard.next()
    text = wizard._loads_summary.text()
    assert "members" in text and "Ai" in text
    assert wizard._page_loads.isComplete()
    wizard._speed.setValue(1.0)
    wizard._ss.setValue(0.0)
    assert wizard._page_loads.isComplete()
    wizard.close()
