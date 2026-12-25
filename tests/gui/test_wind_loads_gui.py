"""Define → Wind Loads: preview, write, refill, undo, and the combinations read the cases."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.core import Node, PlainLoadPattern, Storey
from opensees_studio.core.code_combinations import generate_for_code
from opensees_studio.core.combinations import guess_load_role
from opensees_studio.viewmodels import ProjectViewModel
from opensees_studio.views.dialogs.wind_loads import WindLoadsDialog

pytestmark = pytest.mark.gui


def _vm(ndm: int = 3) -> ProjectViewModel:
    vm = ProjectViewModel()
    vm.new_project(ndm=ndm, ndf=6 if ndm == 3 else 3, dead_case=True)
    project = vm.project
    assert project is not None
    nid = 1
    for z in (0.0, 3.0, 6.0):
        for x, y in ((0.0, 0.0), (12.0, 0.0), (0.0, 10.0), (12.0, 10.0)):
            if ndm == 2 and y:
                continue
            project.nodes.append(Node(id=nid, coords=(x, y, z)))
            nid += 1
    project.storeys = [
        Storey(id=1, name="S1", elevation=3.0),
        Storey(id=2, name="S2", elevation=6.0),
    ]
    return vm


def test_the_preview_lists_every_storey_and_direction(qtbot) -> None:  # type: ignore[no-untyped-def]
    dlg = WindLoadsDialog(_vm())
    qtbot.addWidget(dlg)
    assert dlg.code_key() == "rnc07"
    assert dlg.chosen_axes() == ["X", "Y"]
    assert dlg.table.rowCount() == 4
    assert "base shear" in dlg.summary.text() and "VR = 30 m/s" in dlg.summary.text()
    assert not dlg.torsion.isChecked() and not dlg.speed.isEnabled()


def test_asce7_switches_the_inputs_and_turns_the_torsion_cases_on(qtbot) -> None:  # type: ignore[no-untyped-def]
    dlg = WindLoadsDialog(_vm())
    qtbot.addWidget(dlg)
    dlg.code.setCurrentIndex(dlg.code.findData("asce7_16"))
    assert dlg.speed.isEnabled() and not dlg.zone.isEnabled()
    assert dlg.torsion.isChecked()
    assert dlg.apply() == ["WIND X", "WIND X +e", "WIND X -e", "WIND Y", "WIND Y +e", "WIND Y -e"]


def test_a_2d_frame_asks_for_its_tributary_width(qtbot) -> None:  # type: ignore[no-untyped-def]
    dlg = WindLoadsDialog(_vm(ndm=2))
    qtbot.addWidget(dlg)
    assert dlg.chosen_axes() == ["X"] and not dlg.torsion.isEnabled()
    assert not dlg._ok.isEnabled()
    dlg.tributary.setValue(5.0)
    assert dlg._ok.isEnabled() and dlg.table.rowCount() == 2


def test_ok_writes_the_cases_in_one_undo_step_and_the_generator_takes_them(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm = _vm()
    project = vm.project
    assert project is not None
    before = (len(project.load_patterns), len(project.analyses))
    dlg = WindLoadsDialog(vm)
    qtbot.addWidget(dlg)
    assert dlg.apply() == ["WIND X", "WIND Y"]
    wind_x = next(p for p in project.load_patterns if p.name == "WIND X")
    assert sum(load.forces[0] for load in wind_x.nodal_loads) == pytest.approx(
        dlg.results()["X"].base_shear
    )
    cases = {c.name: c.id for c in project.analyses}
    roles: dict[str, list[int]] = {}
    for name, cid in cases.items():
        role = guess_load_role(name)
        if role:
            roles.setdefault(role, []).append(cid)
    assert roles["W"] == [cases["WIND X"], cases["WIND Y"]]
    combos = generate_for_code("asce7_lrfd", roles)
    used = {t.ref_id for c in combos for t in c.terms}
    assert {cases["WIND X"], cases["WIND Y"]} <= used
    vm.undo_stack.undo()
    assert (len(project.load_patterns), len(project.analyses)) == before


def test_an_existing_pattern_of_the_same_name_is_refilled(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm = _vm()
    project = vm.project
    assert project is not None
    project.load_patterns.append(PlainLoadPattern(id=50, name="WIND X", time_series_id=1))
    dlg = WindLoadsDialog(vm)
    qtbot.addWidget(dlg)
    dlg.directions["Y"].setChecked(False)
    dlg.apply()
    same = [p for p in project.load_patterns if p.name == "WIND X"]
    assert len(same) == 1 and same[0].id == 50 and same[0].nodal_loads


def test_the_menu_action_opens_the_dialog(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.new_project()
    mw._refresh_action_enablement()
    seen = []
    monkeypatch.setattr(WindLoadsDialog, "exec", lambda self: seen.append(self) or 0)
    mw._act_wind_loads.trigger()
    assert seen and isinstance(seen[0], WindLoadsDialog)
