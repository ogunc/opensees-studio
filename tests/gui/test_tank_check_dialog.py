"""Design → Tank Members: the dialog over a planned tank's results."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.tanks.elevated import ElevatedTankSpec, TankLoads, plan_elevated_tank
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.views.dialogs.tank_check import TankCheckDialog

pytestmark = pytest.mark.gui


def test_the_dialog_lists_every_member(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = Project(ndm=3, ndf=6)
    project.materials.extend(default_materials(1, project.meta.units))
    plan = plan_elevated_tank(project, ElevatedTankSpec(), loads=TankLoads())
    plan.model.apply(project)
    case = next(c for c in project.analyses if c.name == "Comb: D + WATER")
    dialog = TankCheckDialog(project, {case.id: OpenSeesRunner(project).run(case)})
    qtbot.addWidget(dialog)
    assert dialog.table.rowCount() == 12 + 8 + 24
    assert "members checked" in dialog.summary.text()
    assert dialog.report().members


def test_without_results_the_dialog_says_so(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = Project(ndm=3, ndf=6)
    plan_elevated_tank(project, ElevatedTankSpec()).model.apply(project)
    dialog = TankCheckDialog(project, {})
    qtbot.addWidget(dialog)
    assert dialog.table.rowCount() == 0
    assert "run the analysis" in dialog.notes.text().lower()
