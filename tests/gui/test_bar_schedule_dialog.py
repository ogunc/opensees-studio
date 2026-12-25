"""Design → Bar Bending Schedule: the tables, the commercial length it keeps and the export."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMainWindow

from opensees_studio.core.design.rc_detail_model import BarGroup, RcBeamDetail, RcColumnDetail
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.services import load_project
from opensees_studio.viewmodels import ProjectViewModel
from opensees_studio.views.controllers import Shell
from opensees_studio.views.controllers.design import DesignController
from opensees_studio.views.dialogs.bar_schedule import SHAPE_COLUMN, BarScheduleDialog

pytestmark = pytest.mark.gui

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


@pytest.fixture
def project() -> Any:
    """A concrete building with the same bars in every beam and in every column."""
    made = load_project(EXAMPLES / "rnc07_ejemplo_iii.osmodel")
    nodes = {n.id: n.coords for n in made.nodes}
    zones = tuple(BarGroup(n=3, bar="φ20") for _ in range(3))
    members: list[Any] = []
    for e in made.elements:
        a, b = nodes[e.nodes[0]], nodes[e.nodes[1]]
        if abs(b[2] - a[2]) > 0.1:
            members.append(
                RcColumnDetail(element_id=e.id, bar="φ25", n_top=3, n_side=1, cover=0.05, spacing=0.2)
            )  # fmt: skip
        else:
            members.append(
                RcBeamDetail(element_id=e.id, top=zones, bottom=zones, cover=0.05, spacing_end=0.1, spacing_middle=0.2, end_length=1.0)
            )  # fmt: skip
    settings = (made.design or DesignSettings()).model_copy(
        update={"concrete": ConcreteDesign(members=members)}
    )
    return made.model_copy(update={"design": settings})


def test_the_dialog_lists_the_bars_and_keeps_another_commercial_length(qtbot, project) -> None:  # type: ignore[no-untyped-def]
    dialog = BarScheduleDialog(project)
    qtbot.addWidget(dialog)
    model = dialog.bars_view.model()
    assert model.rowCount() == len(dialog.schedule.rows) > 5
    icon = model.index(0, SHAPE_COLUMN).data(Qt.ItemDataRole.DecorationRole)
    assert not icon.isNull()
    assert dialog.steel_view.model().rowCount() == len(dialog.schedule.sizes()) + 1
    assert not dialog.export_button.isEnabled()  # nothing to write it with
    assert dialog.settings() is project.design

    before = max(r.cut_length for r in dialog.schedule.rows)
    dialog.stock.setValue(6.0)
    assert max(r.cut_length for r in dialog.schedule.rows) <= 6000.0 < before
    kept = dialog.settings()
    assert kept.bar_stock_length == pytest.approx(6.0)
    again = BarScheduleDialog(project.model_copy(update={"design": kept}))
    qtbot.addWidget(again)
    assert again.stock.value() == pytest.approx(6.0)
    again.stock.setValue(12.0)
    assert again.settings().bar_stock_length is None


def test_without_designed_bars_it_says_what_to_run(qtbot) -> None:  # type: ignore[no-untyped-def]
    bare = load_project(EXAMPLES / "rnc07_ejemplo_iii.osmodel").model_copy(update={"design": None})
    dialog = BarScheduleDialog(bare, print)
    qtbot.addWidget(dialog)
    assert dialog.bars_view.model().rowCount() == 0
    assert "Concrete Reinforcement Design" in dialog.notes.text()
    assert not dialog.export_button.isEnabled()


def test_the_command_exports_and_stores_the_length(qtbot, project, monkeypatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    parent = QMainWindow()
    qtbot.addWidget(parent)
    vm = ProjectViewModel()
    vm.adopt(project)
    log: list[str] = []
    controller = DesignController(
        Shell(window=parent, vm=vm, canvas=lambda: None, log=log.append, refresh_actions=lambda: None),
        results=dict,
        show_ratios=lambda *a, **k: None,
    )  # fmt: skip
    target = tmp_path / "bars"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), "Excel workbook (*.xlsx)")
    )

    def accept(dialog: BarScheduleDialog) -> int:
        dialog.export_button.click()
        dialog.stock.setValue(9.0)
        return int(QDialog.DialogCode.Accepted)

    monkeypatch.setattr(BarScheduleDialog, "exec", accept)
    controller.bar_schedule()
    assert target.with_suffix(".xlsx").stat().st_size > 2000
    assert len(log) == 1
    assert vm.project.design.bar_stock_length == pytest.approx(9.0)
    vm.undo_stack.undo()
    assert vm.project.design.bar_stock_length is None


def test_the_window_is_in_spanish(qtbot, project) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.i18n import InterfaceTranslator

    translator = InterfaceTranslator(QApplication.instance(), "es")
    try:
        dialog = BarScheduleDialog(project, print)
        qtbot.addWidget(dialog)
        dialog.show()
        assert dialog.windowTitle() == "Planilla de doblado de barras"
        model = dialog.bars_view.model()
        heads = [
            model.headerData(k, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)
            for k in range(model.columnCount())
        ]
        assert any("Largo de corte" in h for h in heads) and any("Marca" in h for h in heads)
        words = " ".join(str(model.index(r, SHAPE_COLUMN).data()) for r in range(model.rowCount()))
        assert "Estribo cerrado" in words and "hook" not in words
    finally:
        translator.set_language("en")
