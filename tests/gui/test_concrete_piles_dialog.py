"""Design → Concrete Piles: piles from the selection, editing, settings, check."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    Node,
    Project,
    ProjectMeta,
    UnitSystem,
)
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.design.wall_model import PileDesign
from opensees_studio.views.dialogs.concrete_piles import ConcretePilesDialog

pytestmark = pytest.mark.gui

PILE = PileDesign(
    name="P16",
    element_ids=[1, 2],
    diameter=16.0,
    cover=3.0,
    bar="#6",
    bars=6,
    spiral="#3",
    pitch=4.0,
    fc=5.0,
    fy=60.0,
)


def _project(piles: list[PileDesign]) -> Project:
    return Project(
        meta=ProjectMeta(units=UnitSystem.US_IN_KIP),
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0)),
            Node(id=2, coords=(0.0, 0.0, -120.0)),
            Node(id=3, coords=(0.0, 0.0, -240.0), restraint=(True,) * 6),
        ],
        sections=[ElasticSection(id=1, E=4030.0, A=201.0, Iz=1663.0, G=1600.0, J=1.0)],
        elements=[
            ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1),
            ElasticBeamColumn(id=2, nodes=(2, 3), section_id=1),
        ],
        design=DesignSettings(concrete=ConcreteDesign(code="ACI 318-19", piles=piles))
        if piles
        else None,
    )


def test_the_projects_pile_round_trips_unchanged(qtbot) -> None:
    project = _project([PILE])
    dialog = ConcretePilesDialog(project, {})
    qtbot.addWidget(dialog)
    assert dialog.pile_list.count() == 1
    assert dialog.settings() == project.design
    report = dialog.report()
    assert report is not None and len(report.piles) == 1
    assert dialog.table.rowCount() == 1


def test_an_invalid_edit_is_not_kept(qtbot) -> None:
    dialog = ConcretePilesDialog(_project([PILE]), {})
    qtbot.addWidget(dialog)
    dialog.diameter.setValue(0.0)
    assert dialog.piles()[0].diameter == 16.0
    assert dialog.error.text()
    dialog.diameter.setValue(18.0)
    dialog.sdc.setCurrentIndex(dialog.sdc.findData("C"))
    pile = dialog.piles()[0]
    assert pile.diameter == 18.0 and pile.sdc == "C"
    assert dialog.error.text() == ""


def test_a_pile_is_added_from_the_selected_frames_and_removed(qtbot) -> None:
    project = _project([])
    dialog = ConcretePilesDialog(project, {}, selected_elements={1, 2, 99})
    qtbot.addWidget(dialog)
    assert dialog.pile_list.count() == 0
    assert not dialog.editor.isEnabled()
    dialog.add_button.click()
    piles = dialog.piles()
    assert [p.name for p in piles] == ["P1"]
    assert piles[0].element_ids == [1, 2]
    assert dialog.settings().concrete is not None
    dialog.remove_button.click()
    assert dialog.piles() == []
    assert dialog.settings().concrete is None
