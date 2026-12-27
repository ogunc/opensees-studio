"""Auto select of double angles: the list's angles become pairs with the same gap."""

from __future__ import annotations

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    ElasticBeamColumn,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    StaticCase,
    UnitSystem,
)
from opensees_studio.core.auto_select import with_pairs
from opensees_studio.core.design.double_angle import analysis_section
from opensees_studio.core.design.double_angle_model import DoubleAngle
from opensees_studio.core.design.settings import (
    AutoSelectList,
    DesignSettings,
    SteelMemberDesign,
)
from opensees_studio.services.auto_select import auto_design, propose
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.steel_design import steel_frame_check

KIP_IN = UnitSystem.US_IN_KIP
E, G = 29000.0, 11200.0
PAIR = DoubleAngle(name="2L3X3X1/4 s=0.375", angle="L3X3X1_4", gap=0.375, connector_spacing=24.0)
ANGLES = ["L3X3X1/4", "L3X3X3/8", "L4X4X3/8", "L4X4X1/2", "L5X5X1/2", "W14X90"]


def _strut(axial: float = 80.0) -> tuple[Project, DesignSettings]:
    section = analysis_section(
        PAIR, KIP_IN, section_id=1, elastic_modulus=E, shear_modulus=G, ndm=2
    )
    project = Project(
        meta=ProjectMeta(units=KIP_IN),
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True, False, True, False, False, False)),
            Node(
                id=2, coords=(0.0, 0.0, 120.0), restraint=(True, False, False, False, False, False)
            ),
        ],
        sections=[section],
        elements=[ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1)],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(0.0, 0.0, -axial, 0.0, 0.0, 0.0))],
            )
        ],
        analyses=[StaticCase(id=1, name="P", pattern_ids=[1])],
    )
    settings = DesignSettings(
        double_angles=[PAIR],
        auto_select_lists=[AutoSelectList(name="Angles", shapes=ANGLES)],
        members=[SteelMemberDesign(element_id=1, auto_select="Angles")],
    )
    return project, settings


def _solve(project: Project) -> dict[int, object]:
    return {case.id: OpenSeesRunner(project).run(case) for case in project.analyses}


def test_an_overloaded_pair_takes_heavier_angles_with_its_gap() -> None:
    project, settings = _strut()
    results = _solve(project)
    assert steel_frame_check(project, results, settings).members[0].status == "NG"

    (change,) = propose(project, results, settings).changes
    assert change.changes and change.proposed_pair is not None
    pair = change.proposed_pair
    assert pair.angle != "L3X3X1_4" and pair.angle.startswith("L")
    assert (pair.gap, pair.connector_spacing) == (0.375, 24.0)
    assert change.proposed == pair.name and pair.name.endswith(" s=0.375")
    assert change.proposed_weight > change.current_weight


def test_auto_design_adds_the_pairs_it_uses_to_the_design_settings() -> None:
    project, settings = _strut()
    run = auto_design(project, _solve, settings)
    assert run.converged and run.results is not None
    design = run.project.design
    assert design is not None
    (section,) = [s for s in run.project.sections if s.id == run.project.elements[0].section_id]
    assert section.name.upper() in design.double_angles_by_name()
    report = steel_frame_check(run.project, run.results, with_pairs(settings, design.double_angles))
    assert report.members[0].status == "OK"
