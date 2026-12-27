"""Design → Bridge Live Load: the dialog over a planned truss bridge's results."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.analysis import InfluenceLineCase
from opensees_studio.core.bridges.truss import BridgeLoads, TrussBridgeSpec, plan_truss_bridge
from opensees_studio.core.default_materials import default_materials
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.views.dialogs.bridge_live_load import BridgeLiveLoadDialog

pytestmark = pytest.mark.gui


def _bridge() -> Project:
    project = Project(ndm=3, ndf=6)
    project.materials.extend(default_materials(1, project.meta.units))
    plan_truss_bridge(project, TrussBridgeSpec(panels=5), loads=BridgeLoads()).model.apply(project)
    return project


def test_the_dialog_lists_every_member(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = _bridge()
    results = {
        c.id: OpenSeesRunner(project).run(c)
        for c in project.analyses
        if c.name in ("DEAD", "DW") or isinstance(c, InfluenceLineCase)
    }
    dialog = BridgeLiveLoadDialog(project, results)
    qtbot.addWidget(dialog)
    assert dialog.table.rowCount() == len(project.elements)
    assert "design lanes" in dialog.summary.text()
    assert dialog.dc_case.currentText() == "DEAD"
    first = dialog.report()
    assert first is not None
    dialog.im.setValue(0.0)
    dialog.run()
    second = dialog.report()
    assert second is not None
    assert max(m.ll_max for m in second.members) < max(m.ll_max for m in first.members)
    # The H10 maintenance truck instead: no IM, Service I without it.
    dialog.live_load.setCurrentIndex(2)
    assert not dialog.im.isEnabled()
    dialog.run()
    truck = dialog.report()
    assert truck is not None and truck.vehicle == "H10"
    assert "H10" in dialog.summary.text()
    assert all(m.service_max == pytest.approx(m.dc + m.dw) for m in truck.members)


def test_without_results_the_dialog_says_so(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = BridgeLiveLoadDialog(_bridge(), {})
    qtbot.addWidget(dialog)
    assert dialog.table.rowCount() == 0
    assert "Influence stringer" in dialog.summary.text()
