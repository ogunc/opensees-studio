"""Define → Crane Loads, solved by OpenSees: equilibrium, the textbook moment and the envelope."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    LoadCombination,
    Node,
    Project,
    make_load_cases,
)
from opensees_studio.core.combinations import CombinationTerm
from opensees_studio.core.crane_loads import CraneParameters, crane_loads
from opensees_studio.core.geometry.frame_options import EndRelease, FrameReleases
from opensees_studio.services.combination import combine_results
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.steel_design import expand, static_field

SECTION = ElasticSection(id=1, E=2e8, A=0.02, Iz=4e-4, Iy=4e-4, G=8e7, J=1e-4)
PINNED = EndRelease(released=("M2", "M3"))
CRANE = CraneParameters(
    capacity=100.0, trolley=20.0, bridge=60.0, approach=1.0, wheels=2, wheel_base=3.0
)


def _solved() -> tuple[Project, dict[str, object], dict[int, object]]:
    """Two rails of three simple 8 m spans on pinned-top supports."""
    nodes: list[Node] = []
    elements: list[ElasticBeamColumn] = []
    for y in (0.0, 20.0):
        for k in range(4):
            # Every support holds the joint; the beams are pinned to it.
            nodes.append(Node(id=len(nodes) + 1, coords=(8.0 * k, y, 6.0), restraint=(True,) * 6))
            if k:
                elements.append(
                    ElasticBeamColumn(
                        id=len(elements) + 1,
                        nodes=(len(nodes) - 1, len(nodes)),
                        section_id=1,
                        releases=FrameReleases(i=PINNED, j=PINNED),
                    )
                )
    project = Project(ndm=3, ndf=6, nodes=nodes, elements=elements, sections=[SECTION])
    result = crane_loads(project, [e.id for e in elements], CRANE)
    series, patterns, cases = make_load_cases(project, [c.name for c in result.cases])
    project.time_series.extend(series)
    project.load_patterns.extend(
        p.model_copy(update=c.lists()) for p, c in zip(patterns, result.cases, strict=True)
    )
    project.analyses.extend(cases)
    project.combinations.append(
        LoadCombination(
            id=1,
            name="CRANE",
            combination_type="Envelope",
            terms=[CombinationTerm(ref_id=c.id) for c in cases],
        )
    )
    solved = {c.id: OpenSeesRunner(project).run(c) for c in cases}
    return project, {c.name: c for c in result.cases}, solved


def test_the_runway_carries_the_crane() -> None:
    project, planned, solved = _solved()
    names = {c.id: c.name for c in project.analyses}
    for case_id, results in solved.items():
        reaction = np.sum(
            [np.asarray(r).reshape(-1, 6)[-1][:3] for r in results.node_reaction.values()],  # type: ignore[attr-defined]
            axis=0,
        )
        assert -reaction == pytest.approx(planned[names[case_id]].resultant, abs=1e-6)  # type: ignore[attr-defined]

    # The greatest reaction of an interior support: P (1 + 5/8), a thousandth of
    # the span off the support.
    combined = combine_results(project, 1, solved)
    up = np.asarray(combined.max.node_reaction[2]).reshape(-1, 6)[-1][2]
    assert up == pytest.approx(83.875 * (1.0 + 5.0 / 8.0), rel=2e-3)

    # The moment of a simple 8 m span with both wheels in it: P (L - d/2)² / 2L.
    case = next(c for c in project.analyses if c.name == "CRANE V2 A +T +L")
    field = static_field(project, solved[case.id])
    peak = max(float(np.abs(field[m][2]).max()) for m in ("M2", "M3"))
    assert peak == pytest.approx(83.875 * 6.5**2 / 16.0, rel=0.02)

    # 1.6 CRANE is checked with every case of the envelope, one at a time.
    project.combinations.append(
        LoadCombination(
            id=2,
            name="1.6CRANE",
            terms=[CombinationTerm(source="combination", ref_id=1, factor=1.6)],
        )
    )
    alternatives = expand(project, "combination", 2)
    assert len(alternatives) == len(planned)
    assert all(list(a.values()) == [1.6] for a in alternatives)
