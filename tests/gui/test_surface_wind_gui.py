"""Define → Wind on Roof and Cladding: preview, write, refill, undo, and the generator's signs."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.core import PlainLoadPattern
from opensees_studio.core.surface_wind import CLADDING, WALLS_NONE
from opensees_studio.core.warehouse import WarehouseSpec, build_warehouse
from opensees_studio.viewmodels import ProjectViewModel
from opensees_studio.views.dialogs.load_combinations import LoadCombinationsDialog
from opensees_studio.views.dialogs.surface_wind import SurfaceWindDialog

pytestmark = pytest.mark.gui

SECTIONS = {"column": 1, "rafter": 2, "purlin": 3, "girt": 4, "brace": 5, "end_column": 6}


def _vm() -> tuple[ProjectViewModel, list[int]]:
    """The frames of a warehouse in an ordinary project, and its purlins."""
    vm = ProjectViewModel()
    vm.new_project(ndm=3, ndf=6, dead_case=True)
    project = vm.project
    assert project is not None
    spec = WarehouseSpec(span=20.0, eave_height=6.0, frame_spacing=6.0, n_frames=4, slope=0.1)
    warehouse = build_warehouse(spec, SECTIONS, first_node_id=1, first_element_id=1)
    project.nodes, project.elements = warehouse.nodes, warehouse.elements
    return vm, list(warehouse.purlin_station)


def test_the_preview_shows_every_direction_and_what_was_found(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm, purlins = _vm()
    dlg = SurfaceWindDialog(vm, purlins)
    qtbot.addWidget(dlg)
    names = [dlg.table.item(r, 0).text() for r in range(dlg.table.rowCount())]
    assert names == ["WIND +X", "WIND -X", "WIND +Y", "WIND -Y"]
    assert "Gable roof with the ridge along Y" in dlg.summary.text()
    assert not dlg.area.isEnabled()
    dlg.fields.code.setCurrentIndex(dlg.fields.code.findData("asce7_16"))
    assert dlg.table.rowCount() == 8


def test_components_and_cladding_ask_for_an_area_and_no_direction(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm, purlins = _vm()
    dlg = SurfaceWindDialog(vm, purlins)
    qtbot.addWidget(dlg)
    dlg.action.setCurrentIndex(dlg.action.findData(CLADDING))
    assert dlg.area.isEnabled() and not dlg.directions["+X"].isEnabled()
    assert dlg.table.rowCount() == 2 and "Tabla 16" in dlg.summary.text()
    before = dlg.table.item(0, 1).text()
    dlg.area.setValue(1.0)
    assert dlg.table.item(0, 1).text() != before


def test_a_choice_that_gives_no_load_is_explained(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm, purlins = _vm()
    dlg = SurfaceWindDialog(vm, purlins)
    qtbot.addWidget(dlg)
    for box in dlg.directions.values():
        box.setChecked(False)
    assert not dlg._ok.isEnabled() and dlg.table.rowCount() == 0
    dlg.directions["+X"].setChecked(True)
    assert dlg._ok.isEnabled() and dlg.table.rowCount() == 1


def test_ok_writes_in_one_undo_step_and_refills(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm, purlins = _vm()
    project = vm.project
    assert project is not None
    project.load_patterns.append(PlainLoadPattern(id=50, name="WIND +X", time_series_id=1))
    before = (len(project.load_patterns), len(project.analyses))
    dlg = SurfaceWindDialog(vm, purlins)
    qtbot.addWidget(dlg)
    dlg.walls.setCurrentIndex(dlg.walls.findData(WALLS_NONE))
    assert dlg.apply() == ["WIND +X", "WIND -X", "WIND +Y", "WIND -Y"]
    same = [p for p in project.load_patterns if p.name == "WIND +X"]
    assert [p.id for p in same] == [50] and same[0].element_loads
    assert {c.name for c in project.analyses} >= {"WIND -X", "WIND +Y", "WIND -Y"}
    vm.undo_stack.undo()
    assert (len(project.load_patterns), len(project.analyses)) == before
    assert not next(p for p in project.load_patterns if p.id == 50).element_loads


def test_the_generator_takes_each_of_these_winds_with_one_sign(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm, purlins = _vm()
    project = vm.project
    assert project is not None
    dlg = SurfaceWindDialog(vm, purlins)
    qtbot.addWidget(dlg)
    dlg.apply()
    wind = {c.id for c in project.analyses if c.name.startswith("WIND")}
    generator = LoadCombinationsDialog(vm)
    qtbot.addWidget(generator)
    assert generator.generate("asce7_lrfd", {"D": [project.analyses[0].id], "W": sorted(wind)})
    factors = [
        t.factor
        for c in project.combinations
        for t in c.terms
        if t.source == "case" and t.ref_id in wind
    ]
    assert factors and min(factors) > 0.0


def test_the_menu_action_opens_the_dialog(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.new_project()
    mw._refresh_action_enablement()
    seen = []
    monkeypatch.setattr(SurfaceWindDialog, "exec", lambda self: seen.append(self) or 0)
    mw._act_surface_wind.trigger()
    assert seen and isinstance(seen[0], SurfaceWindDialog)
