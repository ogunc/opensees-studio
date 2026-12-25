"""Define → Create Telecom Tower: the wizard, the appurtenance table, one undo step.

The wind and the frame are pinned in ``tests/unit/test_towers.py``,
``tests/unit/test_tia222_wind.py`` and ``tests/integration/test_tower_run.py``;
here it is the wiring.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtWidgets import QDialog, QMessageBox, QTableWidgetItem

from opensees_studio.core.lattice_tower import Bracing
from opensees_studio.core.towers import Appurtenance, Exposure, plan_tower
from opensees_studio.core.units import UnitSystem
from opensees_studio.views.dialogs.tower_wizard import TowerWizard

pytestmark = pytest.mark.gui


def _window(qtbot, *, ndm: int = 3, ndf: int = 6):  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.new_project(ndm=ndm, ndf=ndf, dead_case=True, default_materials=True)
    return mw


def test_the_fields_reach_the_spec_and_the_loads(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = TowerWizard([])
    qtbot.addWidget(wizard)
    spec = wizard.spec()
    assert (spec.legs, spec.height, spec.base_width, spec.top_width) == (3, 30.0, 4.5, 1.5)
    assert len(spec.panels) == 10 and spec.panels[0].bracing is Bracing.X
    assert wizard._preview.line_count() > 0
    assert wizard._section_combos["legs"].itemText(0) == "Create L4X4X3_8"

    wizard._legs.setCurrentIndex(1)
    wizard._bracing.setCurrentIndex(wizard._bracing.findData(Bracing.SINGLE))
    wizard._panels.setValue(6)
    spec = wizard.spec()
    assert spec.legs == 4 and len(spec.panels) == 6 and spec.panels[0].bracing is Bracing.SINGLE

    loads = wizard.loads()
    assert loads.wind is not None and loads.wind.speed == 45.0
    assert loads.wind.exposure is Exposure.C and loads.wind.service_speed == pytest.approx(26.8224)
    (antenna,) = loads.appurtenances
    assert (antenna.count, antenna.elevation, antenna.ka) == (6, 29.5, 0.8)
    (line,) = loads.feed_lines
    assert (line.bottom, line.top, line.epa) == (0.0, 29.5, 0.15)
    wizard._wind.service.setChecked(False)
    assert wizard.loads().wind.service_speed is None

    wizard.add_appurtenance(Appurtenance("Dish", 25.0, 1.2, 0.5, 0.4, azimuth=30.0))
    assert len(wizard.loads().appurtenances) == 2
    wizard._items.table.setItem(1, 2, QTableWidgetItem("two"))
    assert not wizard._page_items.isComplete()
    assert "Row 2" in wizard._items.note.text()
    wizard._items.table.setItem(1, 2, QTableWidgetItem("2"))
    assert wizard._page_items.isComplete()

    imperial = TowerWizard([], units=UnitSystem.US_FT_KIP)
    qtbot.addWidget(imperial)
    assert imperial._height.value() == pytest.approx(30.0 / 0.3048)


def test_bad_geometry_blocks_next_and_says_why(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = TowerWizard([])
    qtbot.addWidget(wizard)
    wizard._taper.setValue(0.0)
    assert not wizard._page_geometry.isComplete()
    assert "straight" in wizard._geometry_summary.text()
    wizard._top_width.setValue(4.5)
    assert wizard._page_geometry.isComplete()


def test_the_last_page_plans_the_tower(qtbot) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot)
    project = mw._vm.project
    calls: list[object] = []

    def planner(spec, sections, loads):  # type: ignore[no-untyped-def]
        calls.append(spec)
        return plan_tower(project, spec, sections=sections, loads=loads)

    wizard = TowerWizard([], units=project.meta.units, planner=planner)
    qtbot.addWidget(wizard)
    before = project.model_dump()
    wizard.show()
    for _ in range(3):
        wizard.next()
    assert wizard.currentPage() is wizard._page_wind and len(calls) == 1
    assert "<b>6</b> new load cases" in wizard._wind_summary.text()
    assert "Wind normal to a face" in wizard._wind_summary.text()
    assert wizard._page_wind.isComplete()
    assert project.model_dump() == before
    wizard.close()


def test_the_menu_builds_the_tower_in_one_undo_step(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: pytest.fail(str(a[2])))
    monkeypatch.setattr(TowerWizard, "exec", lambda self: int(QDialog.DialogCode.Accepted))
    project = mw._vm.project
    before = project.model_dump()
    index = mw._vm.undo_stack.index()
    mw._refresh_action_enablement()
    action = mw.action("define.tower_wizard")
    assert action.isEnabled() and action is mw._act_tower_wizard

    action.trigger()

    assert mw._vm.undo_stack.index() == index + 1
    assert mw._vm.undo_stack.undoText() == "Create tower"
    assert project.meta.workspace == "tower"
    assert "ws_tower" in mw._ribbon.visible_tabs()
    assert "WIND 60°" in [c.name for c in project.analyses]
    assert "TIA-222-H wind" in mw._console.toPlainText()

    mw._vm.undo_stack.undo()
    assert project.model_dump() == before
    mw._vm.undo_stack.redo()
    project.validate_references()


def test_a_2d_project_is_refused(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot, ndm=2, ndf=3)
    said: list[str] = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: said.append(str(a[2])))
    monkeypatch.setattr(TowerWizard, "exec", lambda self: pytest.fail("no wizard"))
    mw.generators.create_tower()
    assert said and "3D frame model" in said[0]


def test_the_ice_reaches_the_loads(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = TowerWizard([])
    qtbot.addWidget(wizard)
    assert wizard.loads().ice is None
    assert not wizard._wind.ice_thickness.isEnabled()
    wizard._wind.ice.setChecked(True)
    assert wizard._wind.ice_thickness.isEnabled()
    wizard._wind.ice_thickness.setValue(30.0)
    wizard._wind.risk.setCurrentIndex(2)
    ice = wizard.loads().ice
    assert ice is not None
    assert (ice.thickness, ice.speed, ice.risk_category) == (pytest.approx(0.03), 13.4, 3)
    (antenna,) = wizard.loads().appurtenances
    assert (antenna.epa_front_ice, antenna.epa_side_ice, antenna.ice_weight) == (None, None, 0.0)
    table = wizard._items.table
    table.setItem(0, 8, QTableWidgetItem("1.1"))
    table.setItem(0, 10, QTableWidgetItem("0,2"))
    (antenna,) = wizard.loads().appurtenances
    assert (antenna.epa_front_ice, antenna.epa_side_ice, antenna.ice_weight) == (1.1, None, 0.2)
    table.setItem(0, 9, QTableWidgetItem("x"))
    assert wizard._items.error
    wizard._items.line_ice_weight.setValue(0.02)
    table.setItem(0, 9, QTableWidgetItem(""))
    (line,) = wizard.loads().feed_lines
    assert (line.epa_ice, line.ice_weight) == (0.15, 0.02)


def test_the_earthquake_reaches_the_loads(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = TowerWizard([])
    qtbot.addWidget(wizard)
    form = wizard._wind
    assert wizard.loads().seismic is None
    assert not form.ss.isEnabled()
    form.seismic.setChecked(True)
    assert form.ss.isEnabled() and form.default_site.isEnabled()
    form.ss.setValue(1.2)
    form.s1.setValue(0.5)
    form.risk.setCurrentIndex(3)
    seismic = wizard.loads().seismic
    assert seismic is not None
    assert (seismic.ss, seismic.s1, seismic.site_class, seismic.default_site) == (
        1.2,
        0.5,
        "D",
        True,
    )
    assert (seismic.risk_category, seismic.period) == (4, None)
    form.site_class.setCurrentIndex(2)
    assert not form.default_site.isEnabled()
    form.period.setValue(0.8)
    seismic = wizard.loads().seismic
    assert seismic is not None
    assert (seismic.site_class, seismic.default_site, seismic.period) == ("C", False, 0.8)


def test_the_pattern_loads_reach_the_wind(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = TowerWizard([])
    qtbot.addWidget(wizard)
    assert wizard.loads().wind.patterns is False
    wizard._wind.patterns.setChecked(True)
    assert wizard.loads().wind.patterns is True
