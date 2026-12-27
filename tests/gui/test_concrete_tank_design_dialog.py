"""Design → Concrete Tank Reinforcement: the dialog over one slab's resultants."""

from __future__ import annotations

import math

import numpy as np
import pytest

pytest.importorskip("PySide6")

from opensees_studio.core import (
    CombinationTerm,
    ElasticMembranePlateSection,
    LoadCombination,
    Node,
    Project,
    ProjectMeta,
    ShellMITC4Element,
    StaticCase,
    UnitSystem,
)
from opensees_studio.services.results import StaticResults
from opensees_studio.views.dialogs.concrete_tank_design import ConcreteTankDesignDialog

pytestmark = pytest.mark.gui


def _project() -> Project:
    return Project(
        meta=ProjectMeta(name="slab", units=UnitSystem.SI_M_N),
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0)),
            Node(id=2, coords=(4.0, 0.0, 0.0)),
            Node(id=3, coords=(4.0, 4.0, 0.0)),
            Node(id=4, coords=(0.0, 4.0, 0.0)),
        ],
        sections=[
            ElasticMembranePlateSection(
                id=1, name="Slab", E=4700.0 * math.sqrt(30.0) * 1e6, nu=0.2, h=0.3
            )
        ],
        elements=[ShellMITC4Element(id=10, nodes=(1, 2, 3, 4), section_id=1)],
        analyses=[StaticCase(id=1, name="DEAD", pattern_ids=[1])],
        combinations=[
            LoadCombination(id=1, name="D (service)", terms=[CombinationTerm(ref_id=1)]),
        ],
    )


def test_the_dialog_designs_and_follows_its_fields(qtbot) -> None:  # type: ignore[no-untyped-def]
    results = StaticResults(
        case_id=1,
        case_name="DEAD",
        n_steps=1,
        element_stresses={10: np.array([[0.0, 0.0, 0.0, 60e3, 0.0, 0.0, 0.0, 0.0]])},
    )
    dialog = ConcreteTankDesignDialog(_project(), {1: results})
    qtbot.addWidget(dialog)
    assert dialog.fc.value() == pytest.approx(30.0)
    assert dialog.joints.value() == pytest.approx(4.0)
    assert dialog.table.rowCount() == 4
    assert dialog.failing_elements() == {10}
    assert dialog.select_failing.isEnabled()
    dialog.spacing.setValue(75.0)
    assert dialog.failing_elements() == set()
    assert not dialog.select_failing.isEnabled()
    dialog.select_failing.setEnabled(True)
    dialog.select_failing.click()
    assert dialog.select_failing_requested


def test_without_results_the_dialog_says_so(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = ConcreteTankDesignDialog(_project(), {})
    qtbot.addWidget(dialog)
    assert dialog.table.rowCount() == 0
    assert "run the analysis" in dialog.notes.text().lower()


def test_the_soil_tab_reads_the_settlement_of_the_springs(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.support_springs import AreaSpring

    project = _project()
    project.area_springs = [AreaSpring(element_id=10, stiffness=20e6, direction="Z")]
    # 5 mm down at three corners, 1 mm up at the fourth: 100 kPa at most.
    disp = {n: np.array([[0.0, 0.0, -0.005, 0.0, 0.0, 0.0]]) for n in (1, 2, 3)}
    disp[4] = np.array([[0.0, 0.0, 0.001, 0.0, 0.0, 0.0]])
    results = StaticResults(case_id=1, case_name="DEAD", n_steps=1, node_disp=disp)
    dialog = ConcreteTankDesignDialog(project, {1: results})
    qtbot.addWidget(dialog)
    assert dialog.soil_table.rowCount() == 1
    row = dialog.soil_report().rows[0]
    assert row.max_pressure == pytest.approx(100.0)
    assert row.service and row.lifted_area == 0.0
    dialog.qa.setValue(80.0)
    assert dialog.soil_report().exceeds(dialog.soil_report().rows[0])
    assert "above qa" in dialog.notes.text()


def test_the_roof_beams_tab(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core import ElasticBeamColumn, ElasticSection
    from opensees_studio.core.sections import RectShape

    project = _project()
    assert ConcreteTankDesignDialog(project, {}).beams is None
    project.sections.append(
        ElasticSection(
            id=2,
            name="Beam",
            E=25e9,
            A=0.18,
            Iz=1.35e-3,
            Iy=5.4e-3,
            G=10e9,
            J=3e-3,
            shape=RectShape(d=0.6, b=0.3),
        )
    )
    project.elements.append(ElasticBeamColumn(id=20, nodes=(1, 2), section_id=2))
    project.combinations.append(
        LoadCombination(id=2, name="1.4D", terms=[CombinationTerm(ref_id=1, factor=1.4)])
    )
    # Local end forces (N, Vy, Vz, T, My, Mz) at i, then j: 100 kN shear, 100 kN·m sagging
    # at the middle-span end.
    forces = np.array([[0.0, 0.0, 100e3, 0.0, 0.0, 0.0, 0.0, 0.0, -100e3, 0.0, 100e3 * 4, 0.0]])
    results = StaticResults(case_id=1, case_name="DEAD", n_steps=1, element_forces={20: forces})
    dialog = ConcreteTankDesignDialog(project, {1: results})
    qtbot.addWidget(dialog)
    assert dialog.beams is not None
    assert dialog.tabs.count() == 3
    assert dialog.beams.table.rowCount() == 1
    row = dialog.beams.report().rows[0]
    assert row.shear == pytest.approx(140e3)
    assert row.stirrup_spacing > 0.0
    assert row.bottom > 0.0 or row.top > 0.0
    before = row.stirrup_spacing
    dialog.beams.legs.setValue(4)
    assert dialog.beams.report().rows[0].stirrup_spacing >= before
