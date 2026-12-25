"""Define → Create Concrete Tank: the fields, the plan on the last page, one undo step."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtWidgets import QDialog, QMessageBox

from opensees_studio.views.dialogs.concrete_tank_wizard import ConcreteTankWizard

pytestmark = pytest.mark.gui


def _window(qtbot, *, ndm: int = 3, ndf: int = 6):  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.new_project(ndm=ndm, ndf=ndf, dead_case=True, default_materials=True)
    return mw


def test_the_fields_describe_the_tank(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = ConcreteTankWizard()
    qtbot.addWidget(wizard)
    spec = wizard.spec()
    assert (spec.cells_x, spec.cells_y, spec.covered) == (1, 1, True)
    assert wizard._page_geometry.isComplete()
    assert "m³" in wizard._geometry_summary.text()
    assert not wizard._partition.isEnabled()
    wizard._cells_x.setValue(3)
    assert wizard._partition.isEnabled()
    wizard._depth.setValue(9.0)
    assert not wizard._page_geometry.isComplete()
    wizard._depth.setValue(3.0)
    assert wizard._page_geometry.isComplete()
    wizard._covered.setChecked(False)
    assert wizard.spec().roof_thickness == 0.0
    assert wizard.loads().roof_live == 0.0
    assert wizard._preview.line_count() > 0


def test_a_circular_tank(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core import Project
    from opensees_studio.core.tanks.circular import CircularTankSpec
    from opensees_studio.core.tanks.concrete import plan_concrete_tank

    project = Project(ndm=3, ndf=6)
    wizard = ConcreteTankWizard(planner=lambda s, ld: plan_concrete_tank(project, s, loads=ld))
    qtbot.addWidget(wizard)
    wizard.show()
    assert not wizard._diameter.isVisible() and wizard._length.isVisible()
    wizard._shape.setCurrentIndex(1)
    assert wizard._diameter.isVisible() and not wizard._cells_x.isVisible()
    wizard._diameter.setValue(10.0)
    spec = wizard.spec()
    assert isinstance(spec, CircularTankSpec) and spec.diameter == 10.0
    assert wizard._page_geometry.isComplete() and wizard._preview.line_count() > 0
    while wizard.currentPage() is not wizard._page_seismic:
        wizard.next()
    assert "shells" in wizard._loads_summary.text()
    wizard._seismic.setChecked(True)
    text = wizard._loads_summary.text()
    assert "EQ X, one cell" in text and "Ti = " in text
    assert wizard._page_seismic.isComplete()
    wizard.close()


def test_the_last_page_plans_the_tank(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core import Project
    from opensees_studio.core.tanks.concrete import plan_concrete_tank

    project = Project(ndm=3, ndf=6)
    wizard = ConcreteTankWizard(planner=lambda s, ld: plan_concrete_tank(project, s, loads=ld))
    qtbot.addWidget(wizard)
    wizard.show()
    while wizard.currentPage() is not wizard._page_seismic:
        wizard.next()
    text = wizard._loads_summary.text()
    assert "shells" in text and "Ec" in text
    assert wizard._page_seismic.isComplete()
    assert "EQ X" not in text and wizard.loads().seismic is None
    assert not wizard._sds.isEnabled()
    assert "Flotation" not in text
    assert not wizard._k0.isEnabled()
    wizard._backfill.setValue(3.0)
    wizard._groundwater.setValue(1.5)
    assert wizard._k0.isEnabled()
    wizard._k0.setValue(0.6)
    spec, loads = wizard.spec(), wizard.loads()
    assert (spec.backfill_height, spec.groundwater_height, loads.at_rest_coefficient) == (
        3.0,
        1.5,
        0.6,
    )
    assert "Flotation" in wizard._loads_summary.text()
    assert wizard._flotation.isEnabled()
    wizard._flotation.setValue(5.0)
    assert wizard.loads().flotation_safety_factor == 5.0
    assert "floats" in wizard._loads_summary.text()
    wizard._seismic.setChecked(True)
    assert wizard._sds.isEnabled()
    wizard._category.setCurrentIndex(3)
    wizard._structure.setCurrentIndex(2)
    seismic = wizard.loads().seismic
    assert seismic is not None
    assert (seismic.importance, seismic.structure) == (1.5, "unanchored")
    assert seismic.horizontal_subgrade_modulus is None
    text = wizard._loads_summary.text()
    assert "EQ X, one cell" in text and "EQ Y, one cell" in text and "Ri = " in text
    assert "Peq = " in text
    assert wizard._page_seismic.isComplete()
    # Backfill 3.0 of 3.5 m of liquid: partly buried; covered: no cantilever period.
    assert wizard._interpolate.isEnabled() and wizard._yielding.isEnabled()
    assert not wizard._flexible.isEnabled()
    wizard._interpolate.setChecked(True)
    wizard._yielding.setChecked(True)
    seismic = wizard.loads().seismic
    assert seismic is not None and seismic.interpolate_ri and seismic.yielding_walls
    assert not seismic.flexible_walls
    wizard._covered.setChecked(False)
    assert wizard._flexible.isEnabled()
    wizard._flexible.setChecked(True)
    assert "(R9.2.4)" in wizard._loads_summary.text()
    wizard.close()


def test_the_menu_builds_the_tank_in_one_undo_step(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: pytest.fail(str(a[2])))
    monkeypatch.setattr(ConcreteTankWizard, "exec", lambda self: int(QDialog.DialogCode.Accepted))
    monkeypatch.setattr(ConcreteTankWizard, "spec", lambda self: _small())
    project = mw._vm.project
    before = project.model_dump()
    index = mw._vm.undo_stack.index()
    mw._refresh_action_enablement()
    action = mw.action("define.concrete_tank_wizard")
    assert action.isEnabled() and action is mw._act_concrete_tank_wizard

    action.trigger()

    assert mw._vm.undo_stack.index() == index + 1
    assert mw._vm.undo_stack.undoText() == "Create concrete tank"
    assert project.meta.workspace == "tank"
    assert any(p.name == "WATER" for p in project.load_patterns)
    assert project.area_springs and project.joint_patterns
    assert any(c.name == "D + F (service)" for c in project.combinations)
    mw._vm.undo_stack.undo()
    assert project.model_dump() == before
    mw._vm.undo_stack.redo()
    project.validate_references()


def _small():  # type: ignore[no-untyped-def]
    from opensees_studio.core.tanks.concrete import ConcreteTankSpec

    return ConcreteTankSpec(length=4.0, width=3.0, wall_height=2.0, water_depth=1.5, mesh_size=1.0)


def test_a_2d_model_is_refused(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot, ndm=2, ndf=3)
    told: list[str] = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: told.append(a[2]))
    mw.generators.create_concrete_tank()
    assert told and "3D model" in told[0]


def test_buttresses_and_the_slab_projection(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = ConcreteTankWizard()
    qtbot.addWidget(wizard)
    assert not wizard._buttress_thickness.isEnabled()
    wizard._cells_x.setValue(2)
    wizard._buttresses.setChecked(True)
    assert wizard._buttress_thickness.isEnabled()
    assert (wizard._buttress_thickness.value(), wizard._buttress_projection.value()) == (0.3, 0.5)
    wizard._buttress_projection.setValue(0.6)
    wizard._toe.setValue(0.5)
    spec = wizard.spec()
    assert spec.buttresses and spec.buttress_projection == 0.6 and spec.slab_projection == 0.5
    assert wizard._page_geometry.isComplete()
    wizard._cells_x.setValue(1)
    assert not wizard._page_geometry.isComplete()
    wizard._buttress_spacing.setValue(3.0)
    assert wizard._page_geometry.isComplete()


def test_the_soil_support_fields(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = ConcreteTankWizard()
    qtbot.addWidget(wizard)
    assert wizard._ks.isEnabled() and not wizard._qa_fs.isEnabled()
    wizard._qa.setValue(150.0)
    assert not wizard._ks.isEnabled() and wizard._qa_fs.isEnabled()
    wizard._compression_only.setChecked(True)
    loads = wizard.loads()
    assert loads.vertical_modulus == 18_000.0 and loads.compression_only
    assert "18000" in wizard._modulus_lines()[0].replace(",", "")


def test_partitions_where_the_user_puts_them(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = ConcreteTankWizard()
    qtbot.addWidget(wizard)
    assert wizard._cells_x.isEnabled() and not wizard._partition.isEnabled()
    wizard._partitions_x.setText("3,5; 8")
    assert not wizard._cells_x.isEnabled() and wizard._cells_x.value() == 3
    assert wizard._partition.isEnabled()
    spec = wizard.spec()
    assert spec.partitions_x == (3.5, 8.0) and spec.cells_x == 3
    assert wizard._page_geometry.isComplete()
    wizard._partitions_x.setText("8 3,5")
    assert not wizard._page_geometry.isComplete()
    wizard._partitions_x.setText("")
    assert wizard._cells_x.isEnabled() and wizard.spec().partitions_x == ()


def test_roof_beams(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = ConcreteTankWizard()
    qtbot.addWidget(wizard)
    assert not wizard._roof_beam_spacing.isEnabled()
    wizard._roof_beams.setCurrentIndex(2)
    assert wizard._roof_beam_spacing.isEnabled()
    spec = wizard.spec()
    assert (spec.roof_beams, spec.roof_beam_width, spec.roof_beam_depth) == ("Y", 0.3, 0.6)
    assert spec.roof_beam_spacing == 3.0
    assert wizard._page_geometry.isComplete()
    wizard._roof_beam_depth.setValue(0.1)
    assert not wizard._page_geometry.isComplete()
    wizard._covered.setChecked(False)
    assert not wizard._roof_beams.isEnabled() and wizard.spec().roof_beams == ""
    assert wizard._page_geometry.isComplete()


def test_partial_partitions(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = ConcreteTankWizard()
    qtbot.addWidget(wizard)
    assert not wizard._partition.isEnabled()
    wizard._partial.setText("x=4: 0-5")
    assert wizard._partition.isEnabled()
    assert len(wizard.spec().partial_partitions) == 1
    assert wizard._page_geometry.isComplete()
    wizard._partial.setText("x=4 0-5")
    assert not wizard._page_geometry.isComplete()
