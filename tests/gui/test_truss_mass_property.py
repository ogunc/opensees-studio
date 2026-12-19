"""The Properties dock shows a truss's mass per length and edits its consistent mass."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QCheckBox

from opensees_studio.core import CorotTrussElement, ElasticUniaxial, Node, Project
from opensees_studio.viewmodels.project_vm import ProjectViewModel
from opensees_studio.views.docks.property_editor import PropertyEditorDock
from opensees_studio.views.float_field import FloatField

pytestmark = pytest.mark.gui


def test_the_consistent_mass_tick_is_one_undo_step(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = Project(ndm=3, ndf=3)
    project.nodes.extend(Node(id=i, coords=(float(i), 0, 0)) for i in (1, 2))
    project.materials.append(ElasticUniaxial(id=1, E=2e8))
    project.elements.append(
        CorotTrussElement(id=1, nodes=(1, 2), area=1e-3, material_id=1, rho=7.85e-3)
    )
    vm = ProjectViewModel()
    vm.adopt(project)

    def change(element_id: int, fields: dict) -> None:  # type: ignore[type-arg]
        from opensees_studio.commands import UpdateElementFieldsCommand

        vm.apply_command(UpdateElementFieldsCommand(vm, element_id, fields))

    dock = PropertyEditorDock()
    qtbot.addWidget(dock)
    dock.on_change_element_fields = change
    dock.set_project(vm.project)
    dock.update_for_selection(frozenset(), frozenset({1}))

    fields = [w for w in dock.findChildren(FloatField) if w.value() == pytest.approx(7.85e-3)]
    assert fields, "the mass per length is shown"
    (tick,) = dock.findChildren(QCheckBox)
    assert not tick.isChecked()
    tick.setChecked(True)
    assert vm.project.element(1).consistent_mass is True  # type: ignore[union-attr]
    assert vm.undo_stack.count() == 1
    vm.undo_stack.undo()
    assert vm.project.element(1).consistent_mass is False  # type: ignore[union-attr]
