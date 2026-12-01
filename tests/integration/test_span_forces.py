"""Span forces carry every load that acts in the case, factored patterns first.

The internal forces between a member's ends are rebuilt from the end forces and
the span loads. Both must belong to the same state, so the loads are those of
the case as it was solved. Checked against closed forms and against equilibrium,
which a wrong load breaks at once.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

pytest.importorskip("openseespy")

from examples import rc_space_frame_3storey as rc_frame

from opensees_studio.core import (
    ConstantTimeSeries,
    ElasticBeamColumn,
    ElasticSection,
    LinearTimeSeries,
    Node,
    PlainLoadPattern,
    PointElementLoad,
    Project,
    ProjectMeta,
    StaticCase,
    UniformElementLoad,
    UnitSystem,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.design.settings import DesignSettings, SteelMemberDesign
from opensees_studio.services.element_diagrams import element_applied_loads
from opensees_studio.services.element_forces import (
    ForceComponent,
    element_force_curve,
    extract_diagram_data,
)
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.steel_design import steel_frame_check

L = 6.0
W_DEAD, W_LIVE = 10.0, 4.0
P_MID = 12.0
DEAD, LIVE = 1, 2
PIN = (True, True, True, True, False, False)
ROLLER = (False, True, True, False, False, False)


def _beam(*cases: Any, live_series: int = 1) -> Project:
    """A simply supported beam along X: dead and live uniform loads (local z is up)."""
    return Project(
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=PIN),
            Node(id=2, coords=(L, 0.0, 0.0), restraint=ROLLER),
        ],
        sections=[ElasticSection(id=1, E=2.0e8, A=0.02, Iz=2.0e-4, Iy=2.0e-4, G=8.0e7, J=3.0e-4)],
        elements=[ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1)],
        time_series=[LinearTimeSeries(id=1), ConstantTimeSeries(id=2)],
        load_patterns=[
            PlainLoadPattern(
                id=DEAD,
                time_series_id=1,
                element_loads=[UniformElementLoad(element_id=1, wz=-W_DEAD)],
            ),
            PlainLoadPattern(
                id=LIVE,
                time_series_id=live_series,
                element_loads=[UniformElementLoad(element_id=1, wz=-W_LIVE)],
            ),
        ],
        analyses=list(cases),
    )


def _run(project: Project, case_id: int) -> Any:
    return OpenSeesRunner(project).run(next(c for c in project.analyses if c.id == case_id))


def _assert_span(project: Project, results: Any, row: Any, w: float, step: int = -1) -> np.ndarray:
    """Linear shear and parabolic moment under ``w`` (down), tied to both end forces ``row``."""
    v_i, v_j, m_i, m_j = row[2], -row[8], row[4], -row[10]
    curve = element_force_curve(project, results, 1, ForceComponent.V3, step=step)
    assert curve is not None
    s, shear = curve
    assert len(s) > 2, "the span load gives stations between the ends"
    assert shear == pytest.approx(v_i - w * L * s, rel=1e-9, abs=1e-6)
    # End j is not an input of the line above: this is the member's equilibrium.
    assert v_i - w * L == pytest.approx(v_j, rel=1e-9, abs=1e-6)

    curve = element_force_curve(project, results, 1, ForceComponent.M2, step=step)
    assert curve is not None
    s, moment = curve
    x = s * L
    # M2 about local y grows with V3 and is sagging positive.
    expected = m_i + v_i * x - w * x**2 / 2.0
    assert moment == pytest.approx(expected, rel=1e-9, abs=1e-6)
    assert expected[-1] == pytest.approx(m_j, rel=1e-9, abs=1e-6)
    return np.asarray(moment)


def test_the_span_moment_takes_the_factor_of_the_case() -> None:
    project = _beam(StaticCase(id=1, pattern_ids=[DEAD], pattern_factors=[1.6]))
    results = _run(project, 1)
    moment = _assert_span(project, results, results.element_forces[1][-1], 1.6 * W_DEAD)
    assert np.max(np.abs(moment)) == pytest.approx(1.6 * W_DEAD * L**2 / 8.0, rel=1e-9)
    data = extract_diagram_data(project, results, ForceComponent.M2, stations=True)
    assert data.abs_max == pytest.approx(1.6 * W_DEAD * L**2 / 8.0, rel=1e-9)
    segments, _points, note = element_applied_loads(project, results, 1)
    assert note == ""
    assert segments[0].w0 == pytest.approx((0.0, 0.0, -1.6 * W_DEAD))


@pytest.mark.parametrize("live_series", [1, 2], ids=["linear", "constant"])
def test_two_patterns_take_their_own_factors(live_series: int) -> None:
    case = StaticCase(
        id=1,
        pattern_ids=[DEAD, LIVE],
        pattern_factors=[1.2, 1.6],
        n_steps=4,
        load_factor_increment=0.25,
    )
    project = _beam(case, live_series=live_series)
    results = _run(project, 1)
    total = 1.2 * W_DEAD + 1.6 * W_LIVE
    moment = _assert_span(project, results, results.element_forces[1][-1], total)
    assert np.max(np.abs(moment)) == pytest.approx(total * L**2 / 8.0, rel=1e-9)
    # Half way up the ramp.
    half = 1.2 * 0.5 * W_DEAD + 1.6 * (W_LIVE if live_series == 2 else 0.5 * W_LIVE)
    _assert_span(project, results, results.element_forces[1][1], half, step=1)


def test_a_factored_point_load() -> None:
    project = _beam(StaticCase(id=1, pattern_ids=[DEAD], pattern_factors=[1.6]))
    project.load_patterns[0].element_loads.clear()
    project.load_patterns[0].point_loads.append(PointElementLoad(element_id=1, x=0.5, pz=-P_MID))
    results = _run(project, 1)
    data = extract_diagram_data(project, results, ForceComponent.M2, stations=True)
    assert data.abs_max == pytest.approx(1.6 * P_MID * L / 4.0, rel=1e-9)
    curve = element_force_curve(project, results, 1, ForceComponent.V3)
    assert curve is not None
    s, shear = curve
    before, after = shear[np.flatnonzero(np.isclose(s, 0.5))]
    assert before - after == pytest.approx(1.6 * P_MID, rel=1e-9)


def test_the_rc_frame_beam_is_drawn_with_the_factored_floor_load() -> None:
    project = rc_frame.build_rc_space_frame()
    results = _run(project, rc_frame.GRAVITY)
    curve = element_force_curve(project, results, 20101, ForceComponent.M2)
    assert curve is not None
    assert float(np.interp(0.5, *curve)) == pytest.approx(42.95, abs=5e-3)


def _steel_beam(factors: list[float], w: float) -> Project:
    """W18X50, 20 ft simply supported in the X-Z plane, kip and in."""
    span = 240.0
    units = UnitSystem.US_IN_KIP
    return Project(
        meta=ProjectMeta(units=units),
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True, False, True, False, False, False)),
            Node(
                id=2, coords=(span, 0.0, 0.0), restraint=(False, False, True, False, False, False)
            ),
        ],
        sections=[
            shape_to_elastic_section(
                get_shape("W18X50"),
                elastic_modulus=29000.0,
                shear_modulus=11200.0,
                units=units,
                ndm=2,
            )
        ],
        elements=[ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1)],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                element_loads=[UniformElementLoad(element_id=1, wy=-w)],
            )
        ],
        analyses=[StaticCase(id=1, pattern_ids=[1], pattern_factors=factors)],
    )


def test_the_steel_check_uses_the_factored_span_moment() -> None:
    """The case 1.6 w and the pattern 1.6 w are the same beam, so the same utilisation.

    wu = 0.22 kip/in gives Mu = wu L^2 / 8 = 1584 kip in. With the factor left out of the
    span load the check took Mu = wu L^2 / 4 - (wu / 1.6) L^2 / 8, 37.5 % too much.
    """
    wu = 0.22
    settings = DesignSettings(members=[SteelMemberDesign(element_id=1)])

    def member(project: Project) -> Any:
        report = steel_frame_check(project, {1: _run(project, 1)}, settings)
        return report.members[0]

    factored = member(_steel_beam([1.6], wu / 1.6))
    written_out = member(_steel_beam([], wu))
    for name in ("Major flexure", "Major shear"):
        assert factored.ratios[name] == pytest.approx(written_out.ratios[name], rel=1e-9)
    assert factored.ratio == pytest.approx(written_out.ratio, rel=1e-9)
    assert factored.ratios["Major flexure"] == pytest.approx(0.6450, abs=5e-5)
