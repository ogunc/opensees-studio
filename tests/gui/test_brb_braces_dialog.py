"""Design → BRB Braces: braces from the selection, their data, settings, check."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.core import (
    ElasticUniaxial,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    StaticCase,
    TrussElement,
    UnitSystem,
)
from opensees_studio.core.design.brbf_model import BrbBrace, BrbfSettings
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.services.results import StaticResults
from opensees_studio.views.dialogs.brb_braces import BrbBracesDialog


def _project() -> Project:
    return Project(
        meta=ProjectMeta(units=UnitSystem.US_IN_KIP),
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 3 + (False,) * 3),
            Node(id=2, coords=(180.0, 0.0, 144.0)),
            Node(id=3, coords=(360.0, 0.0, 0.0), restraint=(True,) * 3 + (False,) * 3),
        ],
        materials=[ElasticUniaxial(id=1, E=29_000.0)],
        elements=[
            TrussElement(id=1, nodes=(1, 2), area=7.15, material_id=1),
            TrussElement(id=2, nodes=(3, 2), area=7.15, material_id=1),
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(1.0, 0.0, 0.0, 0.0, 0.0, 0.0))],
            )
        ],
        analyses=[StaticCase(id=1, name="EQ X", pattern_ids=[1])],
    )


@pytest.mark.gui
def test_selected_elements_become_braces_with_the_last_rows_data(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = _project()
    first = BrbBrace(
        element_id=1, asc=5.0, fysc=38.0, fysc_max=46.0, keff=1.43, omega=1.54, beta=1.04
    )
    project.design = DesignSettings(brbf=BrbfSettings(braces=[first]))
    dialog = BrbBracesDialog(project, {}, {1, 2})
    qtbot.addWidget(dialog)
    dialog._on_add_selected()
    dialog._on_add_selected()  # a brace is listed once
    settings = dialog.settings()
    assert settings.brbf is not None
    second = settings.brbf.braces[1]
    assert [b.element_id for b in settings.brbf.braces] == [1, 2]
    assert second.asc == pytest.approx(5.0)  # the area 7.15 over Keff 1.43
    assert (second.omega, second.beta, second.fysc_max) == (1.54, 1.04, 46.0)


@pytest.mark.gui
def test_the_check_shows_one_row_per_brace(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = _project()
    brace = BrbBrace(element_id=1, asc=5.0, fysc=38.0, omega=1.54, beta=1.04, tested_strain=0.02)
    project.design = DesignSettings(brbf=BrbfSettings(braces=[brace]))
    results = {
        1: StaticResults(
            case_id=1,
            case_name="EQ X",
            n_steps=1,
            node_disp={
                1: np.zeros((1, 6)),
                2: np.array([[0.2, 0.0, 0.0, 0.0, 0.0, 0.0]]),
                3: np.zeros((1, 6)),
            },
            element_forces={1: np.array([[-100.0, 0, 0, 100.0, 0, 0]])},
        )
    }
    dialog = BrbBracesDialog(project, results)
    qtbot.addWidget(dialog)
    report = dialog.report()
    assert report is not None and len(report.rows) == 1
    assert dialog.table.rowCount() == 1
    assert report.rows[0].status == "OK"
    assert report.rows[0].deformation is not None


@pytest.mark.gui
def test_an_empty_dialog_leaves_no_brb_settings(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = BrbBracesDialog(_project(), {})
    qtbot.addWidget(dialog)
    assert dialog.settings().brbf is None
