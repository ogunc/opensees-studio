"""Copy takes every digit where the text of a cell is composed in ``core`` or a list line.

Object Information, the typical materials, the applied loads of the Properties
panel, the masonry conditions and joint reinforcement, the Check Model messages,
and the lists of the Fiber Section Editor, the Section Designer and the Constant
time series show a value with three decimals; Ctrl+C must put the whole value on
the clipboard (``core.number_format.with_copy_text``, ``fill``, ``shown_number``).
The influence line's axle field is read back on OK, so it must show every digit.
"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QGroupBox, QTableWidget

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
)
from tests.gui.full_copy import press_copy

pytestmark = pytest.mark.gui

VALUE = 1.23456789012345
"""Shown as 1.235; copied as every digit."""


def _project() -> Project:
    return Project(
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(VALUE, 0.0, 2.0 * VALUE)),
            Node(id=2, coords=(6.0, 0.0, 0.0)),
        ],
        sections=[ElasticSection(id=1, E=200e9, A=5.7e-3, Iz=1.21e-4)],
        elements=[ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1)],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="DEAD",
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=1, forces=(0.0, 0.0, -VALUE, 0.0, 0.0, 0.0))],
            )
        ],
    )


def _row(table: QTableWidget, column: int, contains: str) -> int:
    for row in range(table.rowCount()):
        item = table.item(row, column)
        if item is not None and contains in item.text():
            return row
    raise AssertionError(f"no row with {contains!r}")


def test_object_information_copies_every_digit(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    window._vm.adopt(_project())
    dialog = window._show_object_info("node", 1)
    assert dialog is not None
    qtbot.addWidget(dialog)
    table = dialog._tabs.widget(0)
    assert isinstance(table, QTableWidget)
    row = _row(table, 0, "Coordinates")
    assert "1.235" in table.item(row, 1).text()
    copied = press_copy(table, row, 1)
    assert repr(VALUE) in copied and repr(2 * VALUE) in copied
    loads = dialog._tabs.widget(2)
    assert isinstance(loads, QTableWidget)
    assert repr(VALUE) in press_copy(loads, 0, 1)
    window.close()


def test_the_applied_loads_of_the_properties_panel_copy_every_digit(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.docks.property_editor import PropertyEditorDock

    panel = PropertyEditorDock()
    qtbot.addWidget(panel)
    panel.set_project(_project())
    panel.update_for_selection(frozenset({1}), frozenset())
    (group,) = [g for g in panel.findChildren(QGroupBox) if "Applied loads" in g.title()]
    table = group.findChild(QTableWidget)
    assert table is not None
    assert "1.235" in table.item(0, 2).text()
    assert repr(VALUE) in press_copy(table, 0, 2)


def test_the_typical_materials_copy_every_digit(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.material_catalog import load_materials, preview_rows
    from opensees_studio.core.number_format import full_digits, with_copy_text
    from opensees_studio.core.units import UnitSystem
    from opensees_studio.views.dialogs.typical_materials import TypicalMaterialsDialog

    dialog = TypicalMaterialsDialog(units=UnitSystem.US_IN_KIP)
    qtbot.addWidget(dialog)
    checked = 0
    for row in range(min(dialog._list.rowCount(), 15)):
        dialog._list.setCurrentCell(row, 0)
        entry = dialog._selected_entry()
        assert entry is not None and entry.key in load_materials()
        rows = with_copy_text(lambda entry=entry: preview_rows(entry, UnitSystem.US_IN_KIP))
        for r, (_parameter, _published, converted) in enumerate(rows):
            full = getattr(converted, "full", None)
            if full is None:
                continue
            assert press_copy(dialog._preview, r, 2) == full
            assert full_digits(float(full.split()[0])) == full.split()[0]
            checked += 1
    assert checked, "no converted value was rounded: the test checks nothing"


def test_the_check_model_message_copies_the_gap_in_full(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core import ZeroLengthElement
    from opensees_studio.core.materials import ElasticUniaxial
    from opensees_studio.views.dialogs.model_check import ModelCheckDialog

    project = Project(
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
            Node(id=2, coords=(VALUE, 0.0, 0.0), restraint=(True,) * 6),
        ],
        materials=[ElasticUniaxial(id=1, E=1.0)],
        elements=[ZeroLengthElement(id=1, nodes=(1, 2), material_ids=(1,), dofs=(1,))],
    )
    dialog = ModelCheckDialog(project)
    qtbot.addWidget(dialog)
    row = _row(dialog._table, 1, "apart")
    assert "1.235 apart" in dialog._table.item(row, 1).text()
    assert f"{VALUE!r} apart" in press_copy(dialog._table, row, 1)


def test_the_masonry_conditions_copy_every_digit(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.masonry import MasonryWall
    from opensees_studio.viewmodels import ProjectViewModel
    from opensees_studio.views.dialogs.masonry_simplified import SimplifiedCheckDialog

    vm = ProjectViewModel()
    vm.new_project()
    assert vm.project is not None
    corners = [(0.0, 0.0), (8.0 + VALUE, 0.0), (8.0 + VALUE, 6.0), (0.0, 6.0)]
    vm.project.masonry_walls.extend(
        MasonryWall(
            id=i + 1, start=corners[i], end=corners[(i + 1) % 4], height=2.5, thickness=0.15
        )
        for i in range(4)
    )
    dialog = SimplifiedCheckDialog(vm.project)
    qtbot.addWidget(dialog)
    table = dialog.conditions
    copied = [press_copy(table, row, 2) for row in range(table.rowCount())]
    shown = [table.item(row, 2).text() for row in range(table.rowCount())]
    differs = [(s, c) for s, c in zip(shown, copied, strict=True) if s != c]
    assert differs, "no condition shows a rounded value: the test checks nothing"
    for text, full in differs:
        assert len(full) > len(text)


def test_the_joint_reinforcement_line_carries_every_digit() -> None:
    from opensees_studio.core.masonry.joint_reinforcement import JointLayout

    bar = JointLayout(
        thickness_mm=150.0,
        bars=2,
        diameter_mm=6.35,
        courses=2,
        spacing_mm=400.0 + VALUE,
        fyh_mpa=600.0,
    )
    text = bar.describe()
    assert "401.235 mm" in text
    assert f"{400.0 + VALUE!r} mm" in getattr(text, "full", "")


def test_the_fiber_section_editor_list_copies_every_digit(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.section_editor import FiberSectionEditor

    editor = FiberSectionEditor([1])
    qtbot.addWidget(editor)
    editor._patch_type.setCurrentIndex(0)
    editor._rect_yi.setValue(-VALUE)
    editor._rect_yj.setValue(VALUE)
    editor._rect_zi.setValue(-0.5)
    editor._rect_zj.setValue(0.5)
    editor._add_patch_btn.click()
    assert "(-1.235,-0.500)" in editor._item_list.item(0).text()
    copied = press_copy(editor._item_list, 0, 0)
    assert f"({-VALUE!r},-0.5)" in copied and repr(VALUE) in copied


def test_the_section_designer_list_copies_every_digit(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core import ProjectMeta
    from opensees_studio.views.dialogs.section_designer import SectionDesignerDialog

    dialog = SectionDesignerDialog(Project(meta=ProjectMeta(), ndm=3, ndf=6))
    qtbot.addWidget(dialog)
    assert dialog.run(f"circle {VALUE!r}")
    assert "D=1.235" in dialog._list.item(0).text()
    assert f"D={VALUE!r}" in press_copy(dialog._list, 0, 0)


def test_the_constant_series_list_copies_every_digit(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.viewmodels import ProjectViewModel
    from opensees_studio.views.dialogs.constant_time_series import ConstantTimeSeriesDialog

    vm = ProjectViewModel()
    vm.new_project(ndm=2, ndf=3)
    dialog = ConstantTimeSeriesDialog(vm)
    qtbot.addWidget(dialog)
    dialog._factor.setValue(VALUE)
    dialog._add()
    assert "factor 1.235" in dialog._list.item(0).text()
    assert f"factor {VALUE!r}" in press_copy(dialog._list, 0, 0)


def test_the_influence_line_axles_keep_every_digit(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.analysis import Axle, InfluenceLineCase
    from opensees_studio.views.dialogs.case_forms import InfluenceLineCaseForm

    axles = [Axle(load=123.456789012345, offset=0.0), Axle(load=145.0, offset=4.3 * VALUE)]
    case = InfluenceLineCase(id=1, name="IL", path=[1], axles=axles)
    form = InfluenceLineCaseForm([], [case])
    qtbot.addWidget(form)
    form.populate(case)
    read = form.read(1)
    assert isinstance(read, InfluenceLineCase)
    assert read.axles == axles
    form.populate(read)
    assert form.read(1) == read
