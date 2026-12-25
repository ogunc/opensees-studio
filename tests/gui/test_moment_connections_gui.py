"""Design → Moment Connections: add an end plate and a WUF-W, check them, keep them."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")


@pytest.mark.gui
def test_the_dialog_adds_checks_and_returns_connections(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.moment_connections import MomentConnectionsDialog
    from tests.unit.test_moment_connection_check import _portal

    project = _portal()
    dialog = MomentConnectionsDialog(project, {})
    qtbot.addWidget(dialog)
    # The 4E plate the dialog suggests for a W21X55: bp = bf + 1 in. to the half inch.
    assert dialog._bp.value() == pytest.approx(9.0)
    dialog._beam.setCurrentIndex(dialog._beam.findData(3))
    dialog._column.setCurrentIndex(dialog._column.findData(1))
    dialog._add()
    dialog._type.setCurrentIndex(dialog._type.findData("wuf_w"))
    dialog._column.setCurrentIndex(dialog._column.findData(2))
    dialog._add()
    connections = dialog.connections()
    assert [c.type for c in connections] == ["end_plate", "wuf_w"]
    assert connections[0].kind == "4E" and connections[0].tcp is None
    results = dialog.check()
    assert [r.label for r in results] == ["EP1", "WUF2"]
    assert dialog._summary.model().rowCount() == 2
    assert dialog._detail.model().rowCount() > 10
    dialog._table.selectRow(1)
    assert dialog._type.currentData() == "wuf_w"
    dialog._remove()
    assert len(dialog.connections()) == 1
