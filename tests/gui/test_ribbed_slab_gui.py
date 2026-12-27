"""Define → Ribbed Slab Wizard and the solid heads of Define → Slab with Openings."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtWidgets import QDialog, QDialogButtonBox

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticMembranePlateSection,
    ElasticSection,
    Node,
    Project,
    ProjectMeta,
)
from opensees_studio.core.ribbed_slab import ribbed_of
from opensees_studio.core.slab_outline import SlabOutline, rectangle
from opensees_studio.core.units import UnitSystem
from opensees_studio.views.dialogs.ribbed_slab import RibbedSlabDialog
from opensees_studio.views.dialogs.slab_outline import SlabOutlineDialog
from opensees_studio.views.main_window import MainWindow


def _project(units: UnitSystem = UnitSystem.SI_M_N) -> Project:
    return Project(meta=ProjectMeta(units=units), ndm=3, ndf=6)


@pytest.mark.gui
def test_each_kind_starts_within_the_limits(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = RibbedSlabDialog(_project(UnitSystem.SI_MM_N))
    qtbot.addWidget(dialog)
    dialog.show()  # no field may hide a method of the dialog, such as width()
    for index, kind in enumerate(("one_way", "waffle", "joist_block")):
        dialog.kind.setCurrentIndex(index)
        assert dialog.ribs().kind == kind and dialog.built() is not None
        assert "Within the limits" in dialog.message.text()
        assert dialog.spacing_2.isEnabled() == (kind == "waffle")
    assert dialog.topping.value() == pytest.approx(50.0)
    assert dialog.filler.value() == pytest.approx(8e-6)  # 8 kN/m³ in N/mm³
    dialog.topping.setValue(30.0)
    assert "9.8.3.1" in dialog.message.text()
    dialog.rib_width.setValue(900.0)
    ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert dialog.built() is None and not ok.isEnabled()


@pytest.mark.gui
def test_the_wizard_adds_everything_in_one_step(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    window = MainWindow()
    qtbot.addWidget(window)
    window._vm.adopt(_project())
    monkeypatch.setattr(RibbedSlabDialog, "exec", lambda _self: QDialog.DialogCode.Accepted)
    window.library.ribbed_slab()
    project = window._vm.project
    assert len(project.materials) == 4
    assert [s.type for s in project.sections] == ["LayeredShell", "ElasticMembranePlateSection"]
    ribs = ribbed_of(project, project.sections[0].id)
    assert ribs is not None and project.sections[1].h == pytest.approx(ribs.depth)
    window._vm.undo_stack.undo()
    assert not project.materials and not project.sections
    assert ribbed_of(project, 1) is None


@pytest.mark.gui
def test_solid_heads_and_the_direction_of_the_ribs(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = _project()
    project.sections += [
        ElasticMembranePlateSection(id=1, name="ribbed", E=25e9, nu=0.2, h=0.2),
        ElasticMembranePlateSection(id=2, name="solid", E=25e9, nu=0.2, h=0.3),
        ElasticSection(id=3, E=25e9, A=0.1, Iz=1e-3, Iy=1e-3, G=1e10, J=1e-3),
    ]
    for k, (x, y) in enumerate(((0, 0), (6, 0), (6, 6), (0, 6))):
        project.nodes += [
            Node(id=2 * k + 1, coords=(x, y, 0.0)),
            Node(id=2 * k + 2, coords=(x, y, 3.0)),
        ]
        project.elements.append(
            ElasticBeamColumn(id=k + 1, nodes=(2 * k + 1, 2 * k + 2), section_id=3)
        )
    slab = SlabOutline(3.0, tuple(rectangle((3.0, 3.0), 6.0, 6.0)), 1, 0.5)
    dialog = SlabOutlineDialog(project, slab)
    qtbot.addWidget(dialog)
    dialog.add_heads()  # no side yet
    assert "positive" in dialog.message.text() and dialog.parts.rowCount() == 0
    dialog.head_side.setValue(2.0)
    dialog.head_section.setCurrentIndex(dialog.head_section.findData(2))
    dialog.axis_angle.setValue(90.0)
    dialog.add_heads()
    dialog.refresh()
    assert dialog.parts.rowCount() == 4
    plan = dialog.plan()
    assert plan is not None and {e.section_id for e in plan.mesh.new_elements} == {1, 2}
    assert dialog.slab().axis_angle == 90.0
