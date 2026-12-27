"""SJI joists on a solved model: a 20 ft joist and a joist girder of the same span.

Dead 0.06 kip/ft and live 0.05 kip/ft: 1.2 D + 1.6 L = 152 plf on the joist and
50 plf of live load; the girder (4 spaces) sees P = w L / N = 0.76 kip.
"""

from __future__ import annotations

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    ElasticBeamColumn,
    LinearTimeSeries,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    StaticCase,
    UniformElementLoad,
    UnitSystem,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.combinations import CombinationTerm, LoadCombination
from opensees_studio.core.design.joist_model import JoistCatalogEntry, JoistMember, JoistSettings
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.services.joist_check import JOIST_NOTE, joist_check
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.steel_design import steel_frame_check

SPAN = 240.0
PIN = (True, True, True, True, False, False)
ROLLER = (False, True, True, False, False, False)


def _model() -> tuple[Project, dict[int, object]]:
    units = UnitSystem.US_IN_KIP
    section = shape_to_elastic_section(
        get_shape("W10X12"), elastic_modulus=29000.0, shear_modulus=11200.0, units=units, ndm=3
    ).model_copy(update={"id": 1, "name": "W10X12"})
    nodes = []
    elements = []
    for k, y in enumerate((0.0, 120.0)):
        nodes += [
            Node(id=2 * k + 1, coords=(0.0, y, 0.0), restraint=PIN),
            Node(id=2 * k + 2, coords=(SPAN, y, 0.0), restraint=ROLLER),
        ]
        elements.append(ElasticBeamColumn(id=k + 1, nodes=(2 * k + 1, 2 * k + 2), section_id=1))

    def pattern(pid: int, name: str, w: float) -> PlainLoadPattern:
        loads = [UniformElementLoad(element_id=e.id, wz=-w / 12.0) for e in elements]
        return PlainLoadPattern(id=pid, name=name, time_series_id=1, element_loads=loads)

    project = Project(
        meta=ProjectMeta(units=units),
        ndm=3,
        ndf=6,
        nodes=nodes,
        sections=[section],
        elements=elements,
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[pattern(1, "DEAD", 0.06), pattern(2, "LIVE", 0.05)],
        analyses=[
            StaticCase(id=1, name="DEAD", pattern_ids=[1]),
            StaticCase(id=2, name="LIVE", pattern_ids=[2]),
        ],
        combinations=[
            LoadCombination(
                id=1,
                name="1.2D+1.6L",
                terms=[
                    CombinationTerm(ref_id=1, factor=1.2),
                    CombinationTerm(ref_id=2, factor=1.6),
                ],
            )
        ],
    )
    results = {case.id: OpenSeesRunner(project).run(case) for case in project.analyses}
    return project, results


def _settings() -> DesignSettings:
    entry = JoistCatalogEntry(
        designation="10K1",
        method="LRFD",
        depth=10.0,
        weight=5.0,
        spans=[19.0, 21.0],
        total=[320.0, 276.0],
        red=[110.0, 84.0],
    )
    return DesignSettings(
        joists=JoistSettings(
            catalog=[entry],
            members=[
                JoistMember(element_id=1, designation="10K1"),
                JoistMember(element_id=2, designation="20G4N1F"),
            ],
        )
    )


def test_joist_and_girder_of_a_solved_model() -> None:
    project, results = _model()
    report = joist_check(project, results, _settings())
    joist, girder = report.rows
    assert joist.notes == []
    assert joist.span == pytest.approx(20.0)
    assert joist.result is not None
    total, live = joist.result.checks
    assert total.demand == pytest.approx(152.0, rel=1e-3)
    assert total.capacity == pytest.approx(298.0)
    assert live.demand == pytest.approx(50.0, rel=1e-3)
    assert live.capacity == pytest.approx(97.0)
    assert girder.result is not None
    panel = girder.result.checks[0]
    assert panel.demand == pytest.approx(0.76, rel=1e-3)
    assert girder.result.ok


def test_steel_check_leaves_joists_to_their_own_check() -> None:
    project, results = _model()
    report = steel_frame_check(project, results, _settings())
    assert report.joists is not None
    assert len(report.joists.rows) == 2
    notes = [n for r in report.members if r.element_id == 1 for n in r.notes]
    assert JOIST_NOTE in notes
