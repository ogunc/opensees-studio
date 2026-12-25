"""Define → Create Sign: the wizard, the preview, one undo step.

The frame, the wind and the plan are pinned in ``tests/unit/test_signs.py`` and
``tests/integration/test_sign_run.py``; here it is the wiring: the fields reach
the core spec and loads, the last page plans the sign as the fields stand, and
the sign arrives as one undoable step in the Sign workspace.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtWidgets import QDialog, QMessageBox

from opensees_studio.core.signs import SignSpec, SignWind, plan_sign
from opensees_studio.core.units import UnitSystem
from opensees_studio.views.dialogs.sign_wizard import SignWizard

pytestmark = pytest.mark.gui


def _window(qtbot, *, ndm: int = 3, ndf: int = 6):  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.new_project(ndm=ndm, ndf=ndf, dead_case=True, default_materials=True)
    return mw


def _accept(monkeypatch, setup=lambda wizard: None) -> None:  # type: ignore[no-untyped-def]
    def _fake_exec(self: SignWizard) -> int:
        setup(self)
        return int(QDialog.DialogCode.Accepted)

    monkeypatch.setattr(SignWizard, "exec", _fake_exec)


def test_the_fields_reach_the_spec_and_the_loads(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = SignWizard([])
    qtbot.addWidget(wizard)
    assert wizard.spec() == SignSpec(
        panel_width=6.0, panel_height=3.0, clearance=4.0, posts=2, post_spacing=3.6
    )
    assert wizard._preview.line_count() > 0
    assert wizard.section_choice() == {"post": None, "rail": None, "stud": None}
    assert wizard._section_combos["post"].itemText(0) == "Create Pipe8STD"

    wizard._posts.setCurrentIndex(0)
    wizard._offset.setValue(1.5)
    wizard._rails.setValue(4)
    wizard._studs.setValue(2)
    spec = wizard.spec()
    assert (spec.posts, spec.post_spacing, spec.panel_offset) == (1, 0.0, 1.5)
    assert (spec.rails, spec.studs) == (4, 2)

    loads = wizard.loads()
    assert loads.code == "asce7_lrfd"
    assert loads.panel_dead == pytest.approx(0.25)  # kPa, whatever the units
    assert loads.wind == SignWind(method="asce7", speed=50.0, post_width=0.22)

    wizard._method.setCurrentIndex(wizard._method.findData("rnc07"))
    assert wizard._code.currentData() == "rnc07"
    wind = wizard.loads().wind
    assert wind is not None and (wind.method, wind.speed, wind.zone) == ("rnc07", 0.0, 1)
    wizard._wind_on.setChecked(False)
    assert wizard.loads().wind is None

    imperial = SignWizard([], units=UnitSystem.US_FT_KIP)
    qtbot.addWidget(imperial)
    assert imperial._width.value() == pytest.approx(6.0 / 0.3048)
    assert imperial.loads().panel_dead == pytest.approx(0.25)


def test_bad_numbers_block_next_and_say_why(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = SignWizard([])
    qtbot.addWidget(wizard)
    assert wizard._page_geometry.isComplete()
    wizard._spacing.setValue(8.0)  # wider than the panel
    assert not wizard._page_geometry.isComplete()
    assert wizard._preview.line_count() == 0
    assert "closer than its width" in wizard._geometry_summary.text()
    wizard._spacing.setValue(3.0)
    assert wizard._page_geometry.isComplete()
    wizard.grab()  # the preview paints


def test_the_last_page_plans_the_sign_as_the_fields_stand(qtbot) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot)
    project = mw._vm.project
    calls: list[SignSpec] = []

    def planner(spec, sections, loads):  # type: ignore[no-untyped-def]
        calls.append(spec)
        return plan_sign(project, spec, sections=sections, loads=loads)

    wizard = SignWizard([], units=project.meta.units, planner=planner)
    qtbot.addWidget(wizard)
    before = project.model_dump()
    assert calls == []

    wizard.show()
    for _ in range(2):
        wizard.next()
    assert wizard.currentPage() is wizard._page_wind
    assert len(calls) == 1
    summary = wizard._wind_summary.text()
    assert "Wind A +Y" in summary and "Wind C from left -Y" in summary  # B/s = 2
    assert wizard._page_wind.isComplete()
    assert project.model_dump() == before

    wizard._solidity.setValue(0.5)  # an open sign: not covered
    assert not wizard._page_wind.isComplete()
    assert "open sign" in wizard._wind_summary.text()
    wizard._solidity.setValue(1.0)
    assert wizard._page_wind.isComplete()
    wizard.close()


def test_the_menu_builds_the_sign_in_one_undo_step(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: pytest.fail(str(a[2])))
    _accept(monkeypatch)
    project = mw._vm.project
    before = project.model_dump()
    index = mw._vm.undo_stack.index()
    mw._refresh_action_enablement()
    action = mw.action("define.sign_wizard")
    assert action.isEnabled() and action is mw._act_sign_wizard

    action.trigger()

    assert mw._vm.undo_stack.index() == index + 1
    assert mw._vm.undo_stack.undoText() == "Create sign"
    assert project.meta.workspace == "sign"
    assert "ws_sign" in mw._ribbon.visible_tabs()
    assert {s.name for s in project.sections} >= {"Pipe8STD", "HSS3X3X3_16", "HSS2X2X1_8"}
    names = [c.name for c in project.analyses]
    assert names[0] == "DEAD" and len([n for n in names if n.startswith("Wind")]) == 6
    assert project.combinations
    assert "Sign:" in mw._console.toPlainText()

    mw._vm.undo_stack.undo()
    assert project.model_dump() == before
    assert "ws_sign" not in mw._ribbon.visible_tabs()
    mw._vm.undo_stack.redo()
    project.validate_references()


def test_a_2d_project_is_refused(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot, ndm=2, ndf=3)
    said: list[str] = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: said.append(str(a[2])))
    monkeypatch.setattr(SignWizard, "exec", lambda self: pytest.fail("no wizard"))
    mw.generators.create_sign()
    assert said and "3D frame model" in said[0]
