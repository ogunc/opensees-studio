"""Define → Slab with Openings: a new slab, an opening cut in a meshed one, undo."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtWidgets import QDialog, QDialogButtonBox

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticMembranePlateSection,
    ElasticSection,
    Group,
    LinearTimeSeries,
    Node,
    PlainLoadPattern,
    Project,
)
from opensees_studio.core.constraints import RigidDiaphragm
from opensees_studio.core.loads import SurfaceLoad
from opensees_studio.core.slab_outline import SlabOutline, circle, rectangle
from opensees_studio.views.dialogs.slab_outline import SlabOutlineDialog, shape_of


def _project() -> Project:
    project = Project(ndm=3, ndf=6)
    project.sections += [
        ElasticMembranePlateSection(id=1, name="Slab", E=25e9, nu=0.2, h=0.2),
        ElasticSection(id=2, E=25e9, A=0.16, Iz=2e-3, Iy=2e-3, G=10e9, J=3e-3),
        ElasticMembranePlateSection(id=3, name="Drop", E=25e9, nu=0.2, h=0.4),
    ]
    for k, (x, y) in enumerate([(0, 0), (8, 0), (8, 6), (0, 6)]):
        project.nodes += [
            Node(id=2 * k + 1, coords=(x, y, 0.0), restraint=(True,) * 6),
            Node(id=2 * k + 2, coords=(x, y, 3.0)),
        ]
        project.elements.append(
            ElasticBeamColumn(id=k + 1, nodes=(2 * k + 1, 2 * k + 2), section_id=2)
        )
    return project


def _slab(**kwargs) -> SlabOutline:  # type: ignore[no-untyped-def]
    return SlabOutline(3.0, tuple(rectangle((4.0, 3.0), 8.0, 6.0)), 1, 1.0, **kwargs)


@pytest.fixture
def window(qtbot, monkeypatch):  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.adopt(_project())
    return mw


def _accept_with(monkeypatch, edit) -> None:  # type: ignore[no-untyped-def]
    def run(self):  # type: ignore[no-untyped-def]
        edit(self)
        self.refresh()
        return int(QDialog.DialogCode.Accepted)

    monkeypatch.setattr(SlabOutlineDialog, "exec", run)


@pytest.mark.gui
def test_the_dialog_reads_back_what_it_was_given(qtbot) -> None:  # type: ignore[no-untyped-def]
    slab = _slab(
        openings=(
            tuple(rectangle((2.0, 3.0), 1.0, 2.0)),
            tuple(circle((5.0, 3.0), 1.5, 1.0)),
            ((6.5, 4.0), (7.5, 4.0), (7.0, 5.0)),
        )
    )
    dialog = SlabOutlineDialog(_project(), slab)
    qtbot.addWidget(dialog)
    shapes = [dialog.parts.cellWidget(r, 1).currentData() for r in range(3)]
    assert shapes == ["rectangle", "circle", "polygon"]
    assert dialog.slab().area == pytest.approx(slab.area)
    plan = dialog.plan()
    assert plan is not None and plan.area == pytest.approx(slab.area)
    assert "Net area" in dialog.summary.text()


@pytest.mark.gui
def test_what_cannot_be_meshed_disables_ok(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = SlabOutlineDialog(_project(), _slab())
    qtbot.addWidget(dialog)
    ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
    dialog.add_opening.click()
    dialog.refresh()
    assert ok.isEnabled() and dialog.slab().area < 48.0
    dialog.parts.item(0, 2).setText("0")  # across the edge
    dialog.refresh()
    assert not ok.isEnabled() and "notch" in dialog.message.text()
    dialog.parts.item(0, 2).setText("abc")
    dialog.refresh()
    assert not ok.isEnabled() and "abc" in dialog.message.text()


@pytest.mark.gui
def test_a_new_slab_from_the_selected_joints_is_one_undo_step(window, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    project = window._vm.project
    window._canvas.selection.set_selection(nodes={2, 4, 6, 8}, elements=set())
    _accept_with(monkeypatch, lambda dialog: dialog.cell_size.setValue(1.0))
    window._act_slab_outline.trigger()
    shells = [e for e in project.elements if len(e.nodes) == 4]
    assert len(shells) == 48
    (group,) = project.groups
    assert group.name == "Slab z = 3" and len(group.element_ids) == 48
    window._vm.undo_stack.undo()
    assert len(project.elements) == 4 and len(project.nodes) == 8 and not project.groups


@pytest.mark.gui
def test_an_opening_cut_in_a_slab_keeps_its_loads_and_groups(window, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    project = window._vm.project
    window._canvas.selection.set_selection(nodes={2, 4, 6, 8}, elements=set())
    _accept_with(monkeypatch, lambda dialog: dialog.cell_size.setValue(1.0))
    window._act_slab_outline.trigger()
    shells = [e.id for e in project.elements if len(e.nodes) == 4]
    project.time_series.append(LinearTimeSeries(id=1))
    project.load_patterns.append(
        PlainLoadPattern(
            id=1,
            time_series_id=1,
            surface_loads=[SurfaceLoad(element_id=i, value=-5.0) for i in shells],
        )
    )
    project.groups.append(Group(id=9, name="Half", element_ids=shells[:24]))
    level = tuple(n.id for n in project.nodes if n.coords[2] == 3.0 and n.id != 2)
    project.diaphragms.append(RigidDiaphragm(id=1, retained_node=2, constrained_nodes=level))
    before = project.model_dump_json()

    def cut(dialog) -> None:  # type: ignore[no-untyped-def]
        assert dialog.cell_size.value() == pytest.approx(1.0)
        dialog.add_opening.click()
        for column, text in enumerate(("4", "3", "2.5", "2"), start=2):
            dialog.parts.item(0, column).setText(text)

    window._canvas.selection.set_selection(nodes=set(), elements=set(shells))
    _accept_with(monkeypatch, cut)
    window._act_slab_outline.trigger()
    new = {e.id for e in project.elements if len(e.nodes) == 4}
    assert new and not new & set(shells)
    (pattern,) = project.load_patterns
    assert {load.element_id for load in pattern.surface_loads} == new
    assert set(project.groups[0].element_ids) == new
    assert 0 < len(project.groups[1].element_ids) < len(new)
    # Every joint of the floor is in the diaphragm, and none is loose.
    joints = {n.id for n in project.nodes if n.coords[2] == 3.0}
    assert set(project.diaphragms[0].constrained_nodes) == joints - {2}
    assert {n for e in project.elements for n in e.nodes} == {n.id for n in project.nodes}
    project.validate_references()
    window._vm.undo_stack.undo()
    assert project.model_dump_json() == before


@pytest.mark.gui
def test_shapes_are_recognised() -> None:
    assert shape_of(rectangle((1.0, 2.0), 3.0, 4.0)) == ("rectangle", (1.0, 2.0, 3.0, 4.0))
    kind, numbers = shape_of(circle((1.0, 2.0), 3.0, 0.5))
    assert kind == "circle" and numbers == pytest.approx((1.0, 2.0, 3.0, 3.0))
