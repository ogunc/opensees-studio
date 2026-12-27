"""Design → Damped Structure: editing the structure, settings round trip, results."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.core import Project, ProjectMeta, UnitSystem
from opensees_studio.core.design.damper_model import DampedLevel, DampedStructure
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.views.dialogs.damped_structure import DampedStructureDialog

pytestmark = pytest.mark.gui

DESIGN = DampedStructure(
    levels=[DampedLevel(name=str(i + 2), weight=1230.0, height=144.0 * (i + 1)) for i in range(5)]
    + [DampedLevel(name="Roof", weight=614.0, height=864.0)],
    sds=1.0,
    sd1=0.6,
    sms=1.5,
    sm1=0.9,
    r=8.0,
    cd=5.5,
    omega0=3.0,
    period=3.122,
    beta_i=0.05,
    beta_v1=0.25,
    beta_vr=1.18,
    mu_d=1.5,
    elf_period=1.2,
)


def _project(design: DampedStructure | None) -> Project:
    return Project(
        meta=ProjectMeta(units=UnitSystem.US_IN_KIP),
        design=DesignSettings(damped=design) if design else None,
    )


def test_the_projects_structure_round_trips_and_is_checked(qtbot) -> None:
    project = _project(DESIGN)
    dialog = DampedStructureDialog(project)
    qtbot.addWidget(dialog)
    assert dialog.level_table.rowCount() == 6
    assert dialog.settings() == project.design
    report = dialog.report()
    assert report is not None
    assert report.v_design == pytest.approx(0.75 * 0.0625 * 6764.0, rel=1e-6)
    assert "D1D" in dialog.summary.text()
    assert "Vmin" in dialog.detail.toHtml()


def test_a_level_is_added_and_removed(qtbot) -> None:
    dialog = DampedStructureDialog(_project(None))
    qtbot.addWidget(dialog)
    assert dialog.report() is None
    assert dialog.settings() == DesignSettings()
    for _ in range(2):
        dialog.add_level.click()
    table = dialog.level_table
    for row, (w, h) in enumerate(((1000, 144), (500, 288))):
        table.item(row, 1).setText(str(w))
        table.item(row, 2).setText(str(h))
    dialog.check()
    assert dialog.report() is not None
    damped = dialog.settings().damped
    assert damped is not None and damped.levels[1].weight == 500.0
    table.item(1, 1).setText("heavy")
    dialog.check()
    assert dialog.error.text()
    dialog.remove_level.click()
    dialog.remove_level.click()
    assert dialog.settings().damped is None


def test_damping_comes_from_the_dampers_of_the_table(qtbot) -> None:
    design = DESIGN.model_copy(update={"beta_v1": None, "beta_vr": None})
    dialog = DampedStructureDialog(_project(design.model_copy(update={"beta_v1": 0.1})))
    qtbot.addWidget(dialog)
    dialog.beta_v1.setValue(0.0)
    table = dialog.level_table
    for row in range(table.rowCount()):
        table.item(row, 4).setText("4")
        table.item(row, 5).setText("15" if row < 3 else "8")
        table.item(row, 7).setText("22")
    dialog.check()
    report = dialog.report()
    assert report is not None
    assert report.beta_v1 == pytest.approx(0.25, abs=0.01)
    assert len(report.devices) == 6
    assert "CmFV" in dialog.detail.toHtml()
    damped = dialog.settings().damped
    assert damped is not None and damped.beta_v1 is None
    assert damped.levels[0].damper_count == 4
