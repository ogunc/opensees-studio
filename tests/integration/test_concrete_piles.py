"""The pile check over a solved pile: a 16 in, 48 ft pile on elastic lateral springs.

The pile and its bars are those of SEAOC 2012 SSDM Vol. 3 Design Example 5; the
manual's lateral analysis is LPILE on soil the report does not give, so the
springs here are an assumed 50 pci subgrade and the head is fixed against
rotation, loaded with the moderate design point of Table 5-6 (240 kips,
18.2 kips). What is checked is the chain: the forces along the pile, the depth
where Mu passes 0.4 Mcr, and every check of Table 18.13.5.7.1.
"""

from __future__ import annotations

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    ElasticUniaxial,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    ProjectMeta,
    StaticCase,
    UnitSystem,
    ZeroLengthElement,
)
from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
from opensees_studio.core.design.wall_model import PileDesign
from opensees_studio.services.concrete_piles import concrete_pile_check
from opensees_studio.services.opensees_runner import OpenSeesRunner

SEGMENTS = 48
PILE = PileDesign(
    name="P16",
    element_ids=list(range(1, SEGMENTS + 1)),
    diameter=16.0,
    cover=3.0,
    bar="#6",
    bars=6,
    spiral="#3",
    pitch=4.0,
    reinforced_length=288.0,
    fc=5.0,
    fy=60.0,
)


def _project() -> Project:
    nodes = [
        Node(
            id=k + 1,
            coords=(0.0, 0.0, -12.0 * k),
            restraint=(False, False, False, False, True, False) if k == 0 else None,
        )
        if k == 0
        else Node(id=k + 1, coords=(0.0, 0.0, -12.0 * k))
        for k in range(SEGMENTS + 1)
    ]
    ground = [
        Node(id=100 + k, coords=(0.0, 0.0, -12.0 * k), restraint=(True,) * 6)
        for k in range(1, SEGMENTS + 1)
    ]
    springs = [
        ZeroLengthElement(
            id=100 + k,
            nodes=(100 + k, k + 1),
            material_ids=(1, 2) if k == SEGMENTS else (1,),
            dofs=(1, 2) if k == SEGMENTS else (1,),
        )
        for k in range(1, SEGMENTS + 1)
    ]
    ei = 6.7e6  # kip-in², Part 6.1 at 240 kips
    ec = 4030.0
    return Project(
        meta=ProjectMeta(units=UnitSystem.US_IN_KIP),
        ndm=2,
        ndf=3,
        nodes=nodes + ground,
        materials=[
            ElasticUniaxial(id=1, E=0.05 * 16.0 * 12.0),  # 50 pci over 16 in x 12 in
            ElasticUniaxial(id=2, E=1e6),
        ],
        sections=[ElasticSection(id=1, E=ec, A=201.06, Iz=ei / ec, G=0.4 * ec, J=1.0)],
        elements=[
            ElasticBeamColumn(id=k + 1, nodes=(k + 1, k + 2), section_id=1) for k in range(SEGMENTS)
        ]
        + springs,
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="EQ",
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=1, forces=(18.2, 0.0, -240.0, 0.0, 0.0, 0.0))],
            )
        ],
        analyses=[StaticCase(id=1, name="EQ", pattern_ids=[1])],
        design=DesignSettings(concrete=ConcreteDesign(code="ACI 318-19", piles=[PILE])),
    )


@pytest.fixture(scope="module")
def pile():  # type: ignore[no-untyped-def]
    project = _project()
    runner = OpenSeesRunner(project)
    results = {case.id: runner.run(case) for case in project.analyses}
    report = concrete_pile_check(project, results, project.design)
    assert len(report.piles) == 1
    return report.piles[0]


def test_governing_point_is_the_fixed_head(pile) -> None:  # type: ignore[no-untyped-def]
    assert pile.pu == pytest.approx(240.0, rel=1e-6)
    assert pile.depth == pytest.approx(0.0)
    assert pile.mu > 0.4 * 212.3
    assert pile.vu == pytest.approx(18.2, rel=1e-6)


def test_flexural_length_is_short_and_half_the_pile_governs(pile) -> None:  # type: ignore[no-untyped-def]
    """The moment dies out within a few diameters: L/2 = 288 in governs."""
    assert 0.0 < pile.flexural_length < 288.0
    assert pile.required_length == pytest.approx(288.0)
    ratios = {c.name: c.ratio for c in pile.checks}
    assert ratios["Reinforced length"] == pytest.approx(1.0)


def test_every_check_of_the_manuals_pile_passes(pile) -> None:  # type: ignore[no-untyped-def]
    ratios = {c.name: c.ratio for c in pile.checks}
    assert ratios["Longitudinal ratio"] == pytest.approx(0.005 / (2.64 / 201.06), rel=1e-3)
    assert ratios["Spacing in the confinement zone"] == pytest.approx(1.0)
    assert ratios["Confinement ρs"] == pytest.approx(0.005 / 0.011, rel=1e-3)
    assert ratios["Shear"] < 0.5
    assert pile.status == "OK"
    assert not pile.spiral
