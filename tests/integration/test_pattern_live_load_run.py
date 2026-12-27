"""Pattern live load of a three-span beam against the tabulated continuous beam moments.

AISC Manual Table 3-22c (equal spans, uniform load, times ``w L²``): all spans loaded
0.080 in an end span and 0.100 over a support; the two end spans loaded, 0.101; the
middle one alone, 0.075; two adjacent spans, 0.117 over the support between them.
"""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    CombinationTerm,
    ElasticBeamColumn,
    ElasticSection,
    LinearTimeSeries,
    LoadCombination,
    Node,
    PlainLoadPattern,
    Project,
    StaticCase,
    UniformElementLoad,
)
from opensees_studio.core.design.live_load_model import PatternLiveLoad
from opensees_studio.core.pattern_live_load import plan_pattern_live_load
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.steel_design import expand, static_field

L, W, PER_SPAN = 6.0, 12.0e3, 4


def _beam() -> Project:
    count = 3 * PER_SPAN
    return Project(
        nodes=[
            Node(
                id=i + 1,
                coords=(i * L / PER_SPAN, 0.0, 0.0),
                restraint=(i == 0, True, i % PER_SPAN == 0, True, False, True),
            )
            for i in range(count + 1)
        ],
        sections=[ElasticSection(id=1, E=2e11, A=0.01, Iz=1e-4, Iy=1e-4, G=8e10, J=1e-5)],
        elements=[
            ElasticBeamColumn(id=i + 1, nodes=(i + 1, i + 2), section_id=1) for i in range(count)
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                name="LIVE",
                time_series_id=1,
                element_loads=[UniformElementLoad(element_id=i + 1, wz=-W) for i in range(count)],
            )
        ],
        analyses=[StaticCase(id=1, name="LIVE", pattern_ids=[1])],
        combinations=[
            LoadCombination(id=1, name="1.6L", terms=[CombinationTerm(ref_id=1, factor=1.6)])
        ],
    )


def test_the_envelope_gives_the_tabulated_moments() -> None:
    project = _beam()
    plan_pattern_live_load(project, PatternLiveLoad(case_ids=[1])).apply(project)
    runner = OpenSeesRunner(project)
    moments: dict[int, dict[int, np.ndarray]] = {}
    for case in project.analyses:
        field = static_field(project, runner.run(case))
        # The vertical load bends the beam about one axis: take the component that is not zero.
        component = max(("M2", "M3"), key=lambda c: max(np.abs(v).max() for v in field[c].values()))
        moments[case.id] = {e: v / (W * L**2) for e, v in field[component].items()}
    sums = []
    for alternative in expand(project, "combination", 1):
        ((case_id, factor),) = alternative.items()
        sums.append({e: factor / 1.6 * v for e, v in moments[case_id].items()})
    assert len(sums) == 5
    sign = np.sign(moments[1][2][0])  # sagging in the first span

    def largest(sets: list[dict[int, np.ndarray]], elements: range, way: float) -> float:
        return max(float((way * sign * s[e]).max()) for s in sets for e in elements)

    first, middle = range(1, PER_SPAN + 1), range(PER_SPAN + 1, 2 * PER_SPAN + 1)
    assert largest(sums[:1], first, 1.0) == pytest.approx(0.080, abs=5e-4)
    assert largest(sums[:1], first, -1.0) == pytest.approx(0.100, abs=5e-4)
    assert largest(sums, first, 1.0) == pytest.approx(0.1013, abs=5e-4)
    assert largest(sums, middle, 1.0) == pytest.approx(0.075, abs=5e-4)
    assert largest(sums, first, -1.0) == pytest.approx(0.1167, abs=5e-4)
