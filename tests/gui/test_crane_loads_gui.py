"""Define → Crane Loads: preview, write, refill, undo, and the code combinations."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.core import Node
from opensees_studio.core.crane_loads import ENVELOPE_ID_BASE, crane_envelopes
from opensees_studio.core.geometry.elements import ElasticBeamColumn
from opensees_studio.viewmodels import ProjectViewModel
from opensees_studio.views.dialogs import load_combinations
from opensees_studio.views.dialogs.crane_loads import CraneLoadsDialog
from opensees_studio.views.dialogs.load_combinations import (
    CodeGeneratorDialog,
    LoadCombinationsDialog,
)

pytestmark = pytest.mark.gui


def _vm() -> tuple[ProjectViewModel, list[int]]:
    """Two rails of two 8 m spans on supports, 20 m apart."""
    vm = ProjectViewModel()
    vm.new_project(ndm=3, ndf=6, dead_case=True)
    project = vm.project
    assert project is not None
    for y in (0.0, 20.0):
        for k in range(3):
            nid = len(project.nodes) + 1
            project.nodes.append(Node(id=nid, coords=(8.0 * k, y, 6.0), restraint=(True,) * 6))
            if k:
                project.elements.append(
                    ElasticBeamColumn(
                        id=len(project.elements) + 1, nodes=(nid - 1, nid), section_id=1
                    )
                )
    return vm, [e.id for e in project.elements]


def _dialog(qtbot, vm: ProjectViewModel, ids: list[int]) -> CraneLoadsDialog:  # type: ignore[no-untyped-def]
    dlg = CraneLoadsDialog(vm, ids)
    qtbot.addWidget(dlg)
    dlg.capacity.setValue(100.0)
    dlg.trolley.setValue(20.0)
    dlg.bridge.setValue(60.0)
    dlg.approach.setValue(1.0)
    dlg.wheel_base.setValue(3.0)
    return dlg


def test_the_dialog_asks_for_the_data_and_then_previews(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm, ids = _vm()
    empty = CraneLoadsDialog(vm, ids)
    qtbot.addWidget(empty)
    assert not empty._ok.isEnabled() and "capacity" in empty.message.text()
    dlg = _dialog(qtbot, vm, ids)
    assert dlg._ok.isEnabled() and dlg.table.rowCount() == 5 * 8
    assert dlg.table.item(0, 0).text() == "CRANE S1 A +T +L"
    assert "83.875" in dlg.summary.text() and "3 supports" in dlg.summary.text()
    dlg.longitudinal.setChecked(False)
    assert dlg.table.rowCount() == 5 * 4


def test_without_a_selection_it_says_what_to_select(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm, _ids = _vm()
    dlg = _dialog(qtbot, vm, [])
    assert not dlg._ok.isEnabled() and "Select the runway beams" in dlg.message.text()


def test_ok_writes_refills_and_undoes_in_one_step(qtbot) -> None:  # type: ignore[no-untyped-def]
    vm, ids = _vm()
    project = vm.project
    assert project is not None
    before = (len(project.load_patterns), len(project.analyses), len(project.combinations))
    _dialog(qtbot, vm, ids).apply()
    (envelope,) = crane_envelopes(project)
    assert envelope.name == "CRANE" and len(envelope.terms) == 40

    # Fewer places: the same envelope, and the cases left out carry nothing.
    again = _dialog(qtbot, vm, ids)
    again.spans.setChecked(False)
    again.apply()
    (same,) = crane_envelopes(project)
    assert same.id == envelope.id and len(same.terms) == 24
    span = next(p for p in project.load_patterns if p.name == "CRANE V1 A +T +L")
    assert not span.point_loads and not span.nodal_loads
    vm.undo_stack.undo()
    assert len(crane_envelopes(project)[0].terms) == 40
    vm.undo_stack.undo()
    now = (len(project.load_patterns), len(project.analyses), len(project.combinations))
    assert now == before


def test_the_code_combinations_take_the_envelope_as_a_live_load(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    vm, ids = _vm()
    project = vm.project
    assert project is not None
    _dialog(qtbot, vm, ids).apply()
    (envelope,) = crane_envelopes(project)
    seen: list[CodeGeneratorDialog] = []

    def accept(self: CodeGeneratorDialog) -> int:
        seen.append(self)
        return int(load_combinations.QDialog.DialogCode.Accepted)

    monkeypatch.setattr(CodeGeneratorDialog, "exec", accept)
    dlg = LoadCombinationsDialog(vm)
    qtbot.addWidget(dlg)
    dlg._on_generate()
    roles = seen[0].roles()
    assert roles["L"] == [ENVELOPE_ID_BASE + envelope.id]
    assert len(seen[0]._boxes) == 2  # the dead load and the envelope, not its 40 cases
    factors = {
        t.factor
        for c in project.combinations
        for t in c.terms
        if t.source == "combination" and t.ref_id == envelope.id
    }
    assert 1.6 in factors


def test_the_menu_action_opens_the_dialog(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.new_project()
    mw._refresh_action_enablement()
    seen = []
    monkeypatch.setattr(CraneLoadsDialog, "exec", lambda self: seen.append(self) or 0)
    mw._act_crane_loads.trigger()
    assert seen and isinstance(seen[0], CraneLoadsDialog)
