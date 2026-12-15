"""Design → Isolation System: editing the system, settings round trip, results."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.core import Project, ProjectMeta, UnitSystem
from opensees_studio.core.design.isolation_model import (
    IsolationDesign,
    IsolationStorey,
    IsolatorType,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.views.dialogs.isolation_system import IsolationSystemDialog

pytestmark = pytest.mark.gui

DESIGN = IsolationDesign(
    isolators=[
        IsolatorType(name="LRB", count=8, qd=81.1, k2=3.5, dy=1.03, lambda_qd_max=1.05),
        IsolatorType(name="NR", count=24, qd=0.0, k2=3.9),
    ],
    weight=11_770.0,
    weight_above=8000.0,
    storeys=[IsolationStorey(name="L2", weight=4000.0, height=162.0)],
    sms=1.5,
    sm1=0.9,
    r=6.0,
    period_fixed=0.53,
    plan_short=1800.0,
    plan_long=1800.0,
)


def _project(design: IsolationDesign | None) -> Project:
    return Project(
        meta=ProjectMeta(units=UnitSystem.US_IN_KIP),
        design=DesignSettings(isolation=design) if design else None,
    )


def test_the_projects_system_round_trips_and_is_checked(qtbot) -> None:
    project = _project(DESIGN)
    dialog = IsolationSystemDialog(project)
    qtbot.addWidget(dialog)
    assert dialog.isolator_table.rowCount() == 2
    assert dialog.settings() == project.design
    report = dialog.report()
    assert report is not None
    assert 15.0 < report.governing("dm") < 25.0
    assert "DM" in dialog.summary.text()


def test_an_isolator_is_added_and_removed(qtbot) -> None:
    dialog = IsolationSystemDialog(_project(None))
    qtbot.addWidget(dialog)
    assert dialog.report() is None
    assert dialog.settings() == DesignSettings()
    dialog.add_isolator.click()
    table = dialog.isolator_table
    table.item(0, 2).setText("50")
    table.item(0, 3).setText("10")
    dialog.check()
    assert dialog.report() is not None
    isolation = dialog.settings().isolation
    assert isolation is not None and isolation.isolators[0].qd == 50.0
    table.item(0, 3).setText("ten")
    dialog.check()
    assert dialog.error.text()
    dialog.remove_isolator.click()
    assert dialog.settings().isolation is None


def test_isolators_are_read_from_the_models_bearings(qtbot) -> None:
    from pathlib import Path

    from opensees_studio.services import load_project

    example = Path(__file__).resolve().parents[2] / "examples" / "seaoc_v5_e1_lrb.osmodel"
    dialog = IsolationSystemDialog(load_project(example))
    qtbot.addWidget(dialog)
    dialog.from_model.click()
    assert sorted(i.count for i in dialog.isolators()) == [8, 24]
    dialog.check()
    assert dialog.report() is not None


def test_dynamic_procedure_shows_the_minimums(qtbot) -> None:
    dialog = IsolationSystemDialog(_project(DESIGN))
    qtbot.addWidget(dialog)
    dialog.procedure.setCurrentIndex(dialog.procedure.findData("RHA"))
    dialog.dynamic_vb.setValue(1000.0)
    dialog.check()
    report = dialog.report()
    assert report is not None and len(report.dynamic) == 2
    assert "17.6.4" in dialog.detail.toHtml()
    isolation = dialog.settings().isolation
    assert isolation is not None and isolation.procedure == "RHA"
