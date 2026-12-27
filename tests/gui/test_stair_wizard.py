"""Define → Create Stair: the wizard, the preview, one undo step.

The frame and the loads are pinned in ``tests/unit/test_stairs.py`` and
``tests/integration/test_stair_run.py``; here it is the wiring.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtWidgets import QDialog, QMessageBox

from opensees_studio.core.stairs import StairSpec, plan_stair
from opensees_studio.core.units import UnitSystem
from opensees_studio.views.dialogs.stair_wizard import StairWizard

pytestmark = pytest.mark.gui

KGF = 9.80665e-3  # kN


def _window(qtbot, *, ndm: int = 3, ndf: int = 6):  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.new_project(ndm=ndm, ndf=ndf, dead_case=True, default_materials=True)
    return mw


def test_the_fields_reach_the_spec_and_the_loads(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = StairWizard([])
    qtbot.addWidget(wizard)
    assert wizard.spec() == StairSpec(height=3.0, width=1.2, risers=18, going=0.28)
    assert wizard._preview.line_count() > 0
    assert "2 × riser + tread = <b>0.613 m</b>" in wizard._geometry_summary.text()
    assert wizard._section_combos["stringer"].itemText(0) == "Create C10X15_3"

    wizard._kind.setCurrentIndex(wizard._kind.findData("u"))
    wizard._landing_length.setValue(1.5)
    wizard._well.setValue(0.2)
    wizard._landing_support.setCurrentIndex(wizard._landing_support.findData("hung"))
    wizard._base.setCurrentIndex(wizard._base.findData("sliding"))
    spec = wizard.spec()
    assert (spec.kind, spec.landing_length, spec.well) == ("u", 1.5, 0.2)
    assert (spec.landing_support, spec.base) == ("hung", "sliding")

    loads = wizard.loads()
    assert (loads.code, loads.live, loads.finish) == ("asce7_lrfd", pytest.approx(4.79), 0.5)
    assert loads.damping == pytest.approx(0.01)
    wizard._damping.setValue(0.035)
    assert wizard.loads().damping == pytest.approx(0.035)
    wizard._dwelling.setChecked(True)
    assert wizard.loads().live == pytest.approx(1.92)
    wizard._code.setCurrentIndex(wizard._code.findData("rnc07"))
    assert wizard.loads().live == pytest.approx(500 * KGF)

    imperial = StairWizard([], units=UnitSystem.US_FT_KIP)
    qtbot.addWidget(imperial)
    assert imperial._height.value() == pytest.approx(3.0 / 0.3048)
    assert imperial.loads().live == pytest.approx(4.79)


def test_bad_numbers_block_next_and_say_why(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = StairWizard([])
    qtbot.addWidget(wizard)
    wizard._kind.setCurrentIndex(wizard._kind.findData("u"))
    wizard._risers.setValue(3)
    assert not wizard._page_geometry.isComplete()
    assert wizard._preview.line_count() == 0
    assert "at least 4 risers" in wizard._geometry_summary.text()
    wizard._risers.setValue(16)
    assert wizard._page_geometry.isComplete()
    wizard.grab()


def test_the_last_page_plans_the_stair(qtbot) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot)
    project = mw._vm.project
    calls: list[StairSpec] = []

    def planner(spec, sections, loads):  # type: ignore[no-untyped-def]
        calls.append(spec)
        return plan_stair(project, spec, sections=sections, loads=loads)

    wizard = StairWizard([], units=project.meta.units, planner=planner)
    qtbot.addWidget(wizard)
    before = project.model_dump()
    wizard.show()
    for _ in range(2):
        wizard.next()
    assert wizard.currentPage() is wizard._page_loads and len(calls) == 1
    assert "<b>1</b> new load cases" in wizard._loads_summary.text()
    assert wizard._page_loads.isComplete()
    assert project.model_dump() == before
    wizard.close()


def test_the_menu_builds_the_stair_in_one_undo_step(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: pytest.fail(str(a[2])))
    monkeypatch.setattr(StairWizard, "exec", lambda self: int(QDialog.DialogCode.Accepted))
    project = mw._vm.project
    before = project.model_dump()
    index = mw._vm.undo_stack.index()
    mw._refresh_action_enablement()
    action = mw.action("define.stair_wizard")
    assert action.isEnabled() and action is mw._act_stair_wizard

    action.trigger()

    assert mw._vm.undo_stack.index() == index + 1
    assert mw._vm.undo_stack.undoText() == "Create stair"
    assert project.meta.workspace == "stair"
    assert "ws_stair" in mw._ribbon.visible_tabs()
    assert [c.name for c in project.analyses] == ["DEAD", "STAIR LIVE"]
    assert project.combinations
    assert "1.33 kN" in mw._console.toPlainText()

    mw._vm.undo_stack.undo()
    assert project.model_dump() == before
    mw._vm.undo_stack.redo()
    project.validate_references()


def test_a_2d_project_is_refused(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot, ndm=2, ndf=3)
    said: list[str] = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: said.append(str(a[2])))
    monkeypatch.setattr(StairWizard, "exec", lambda self: pytest.fail("no wizard"))
    mw.generators.create_stair()
    assert said and "3D frame model" in said[0]
