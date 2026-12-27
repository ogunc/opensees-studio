"""Span forces keep the loads of the preload cases, which ``loadConst`` holds.

A gravity preload stays on the member while the next phase runs, so the diagram of
that phase carries it: linear shear and parabolic moment, in equilibrium with the
element end forces of the step drawn. Static, pushover and transient cases.
"""

from __future__ import annotations

from pathlib import Path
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
    NodalLoad,
    Node,
    PathTimeSeries,
    PlainLoadPattern,
    Project,
    PushoverCase,
    StaticCase,
    TransientCase,
    UniformElementLoad,
)
from opensees_studio.services.element_diagrams import element_applied_loads
from opensees_studio.services.element_forces import ForceComponent, element_force_curve
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.steel_design import static_field

L = 6.0
W_DEAD, W_LIVE = 10.0, 4.0
W_FACTORED = 1.2 * W_DEAD + 1.6 * W_LIVE
DEAD, LIVE, LATERAL, SHAKE = 1, 2, 3, 4
GRAVITY, FINAL = 1, 9
FIXED = (True,) * 6


def _frame(*cases: Any, constant_live: bool = False) -> Project:
    """A portal with a beam (element 3) under gravity and a push at its left joint."""
    return Project(
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=FIXED),
            Node(id=2, coords=(L, 0.0, 0.0), restraint=FIXED),
            Node(id=3, coords=(0.0, 0.0, 3.0), mass=(5.0, 5.0, 5.0, 0.01, 0.01, 0.01)),
            Node(id=4, coords=(L, 0.0, 3.0), mass=(5.0, 5.0, 5.0, 0.01, 0.01, 0.01)),
        ],
        sections=[ElasticSection(id=1, E=3.0e7, A=0.1, Iz=1.0e-3, Iy=1.0e-3, G=1.2e7, J=1.0e-3)],
        elements=[
            ElasticBeamColumn(id=1, nodes=(1, 3), section_id=1),
            ElasticBeamColumn(id=2, nodes=(2, 4), section_id=1),
            ElasticBeamColumn(id=3, nodes=(3, 4), section_id=1),
        ],
        time_series=[
            LinearTimeSeries(id=1),
            ConstantTimeSeries(id=2),
            PathTimeSeries(id=3, dt=0.05, values=[0.0, 1.0, -1.0, 0.0]),
        ],
        load_patterns=[
            PlainLoadPattern(
                id=DEAD,
                time_series_id=1,
                element_loads=[UniformElementLoad(element_id=3, wz=-W_DEAD)],
            ),
            PlainLoadPattern(
                id=LIVE,
                time_series_id=2 if constant_live else 1,
                element_loads=[UniformElementLoad(element_id=3, wz=-W_LIVE)],
            ),
            PlainLoadPattern(
                id=LATERAL,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=3, forces=(20.0, 0.0, 0.0, 0.0, 0.0, 0.0))],
            ),
            PlainLoadPattern(
                id=SHAKE,
                time_series_id=3,
                nodal_loads=[NodalLoad(node_id=3, forces=(20.0, 0.0, 0.0, 0.0, 0.0, 0.0))],
            ),
        ],
        analyses=list(cases),
    )


def _gravity(case_id: int = GRAVITY, **fields: Any) -> StaticCase:
    data = {"pattern_ids": [DEAD, LIVE], "pattern_factors": [1.2, 1.6], **fields}
    return StaticCase(id=case_id, **data)


def _lateral(**fields: Any) -> StaticCase:
    data = {"pattern_ids": [LATERAL], "preload_case_ids": [GRAVITY], **fields}
    return StaticCase(id=FINAL, **data)


def _push(**fields: Any) -> PushoverCase:
    data = {
        "pattern_ids": [LATERAL],
        "control_node": 3,
        "control_dof": 1,
        "target_disp": 0.01,
        "step_size": 0.002,
        "base_nodes": [1, 2],
        **fields,
    }
    return PushoverCase(id=FINAL, **data)


def _shake(**fields: Any) -> TransientCase:
    data = {
        "pattern_ids": [SHAKE],
        "preload_case_ids": [GRAVITY],
        "dt": 0.01,
        "n_steps": 20,
        "rayleigh_alpha_m": 0.5,
        **fields,
    }
    return TransientCase(id=FINAL, **data)


def _run(project: Project, folder: Path | None = None) -> Any:
    case = next(c for c in project.analyses if c.id == FINAL)
    runner = OpenSeesRunner(project)
    return runner.run(case, results_dir=folder) if folder else runner.run(case)


def _assert_beam(project: Project, results: Any, w: float, row: Any, step: int = -1) -> None:
    """The beam's diagrams at ``step`` under ``w`` (down), tied to both end forces ``row``.

    The absolute tolerance is the six digits a transient recorder writes.
    """
    v_i, v_j, m_i, m_j = row[2], -row[8], row[4], -row[10]
    for component, start, end in ((ForceComponent.V3, v_i, v_j), (ForceComponent.M2, m_i, m_j)):
        curve = element_force_curve(project, results, 3, component, step=step)
        assert curve is not None
        s, values = curve
        assert len(s) > 2, "the span load gives stations between the ends"
        x = s * L
        expected = v_i - w * x if component is ForceComponent.V3 else m_i + v_i * x - w * x**2 / 2
        assert values == pytest.approx(expected, rel=1e-6, abs=1e-3)
        # End j is not an input of the line above: this is the member's equilibrium.
        assert (expected[0], expected[-1]) == pytest.approx((start, end), rel=1e-6, abs=1e-3)


def test_the_lateral_case_keeps_the_gravity_span_load() -> None:
    project = _frame(_gravity(), _lateral(n_steps=4, load_factor_increment=0.25))
    results = _run(project)
    for step in (0, -1):
        _assert_beam(project, results, W_FACTORED, results.element_forces[3][step], step)
    segments, _points, note = element_applied_loads(project, results, 3)
    assert note == ""
    assert [seg.w0[2] for seg in segments] == pytest.approx([-1.2 * W_DEAD, -1.6 * W_LIVE])


def test_the_steel_and_concrete_demands_keep_it_too() -> None:
    project = _frame(_gravity(), _lateral())
    results = _run(project)
    row = results.element_forces[3][-1]
    middle = row[4] + row[2] * L / 2 - W_FACTORED * L**2 / 8
    assert static_field(project, results)["M2"][3][12] == pytest.approx(middle, rel=1e-6)


def test_a_span_load_of_the_case_adds_to_the_preload() -> None:
    project = _frame(
        _gravity(pattern_ids=[DEAD], pattern_factors=[]),
        _lateral(pattern_ids=[LIVE], pattern_factors=[0.5], n_steps=2, load_factor_increment=0.5),
    )
    results = _run(project)
    for step, live in ((0, 0.25), (1, 0.5)):
        row = results.element_forces[3][step]
        _assert_beam(project, results, W_DEAD + live * W_LIVE, row, step)


@pytest.mark.parametrize("constant_live", [False, True], ids=["linear", "constant"])
def test_two_preloads_ramp_until_the_last_one_is_done(constant_live: bool) -> None:
    """Each preload is frozen before the next one runs, as the runner runs them.

    The first preload ends at pseudo-time 1 and is held there; the second one
    ramps its own pattern to 0.5 (a constant series is 1 at any time).
    """
    project = _frame(
        _gravity(pattern_ids=[DEAD], pattern_factors=[], n_steps=2, load_factor_increment=0.5),
        _gravity(2, pattern_ids=[LIVE], pattern_factors=[], n_steps=1, load_factor_increment=0.5),
        _lateral(preload_case_ids=[GRAVITY, 2]),
        constant_live=constant_live,
    )
    results = _run(project)
    w = W_DEAD + (1.0 if constant_live else 0.5) * W_LIVE
    _assert_beam(project, results, w, results.element_forces[3][-1])


def test_a_pushover_keeps_the_gravity_span_load() -> None:
    project = _frame(_gravity(), _push(preload_case_ids=[GRAVITY]))
    results = _run(project)
    for step in (0, 2, -1):
        _assert_beam(project, results, W_FACTORED, results.element_forces[3][step], step)


def test_a_legacy_pushover_holds_its_constant_pattern() -> None:
    project = _frame(_push(pattern_ids=[LIVE, LATERAL]), constant_live=True)
    results = _run(project)
    for step in (0, -1):
        _assert_beam(project, results, W_LIVE, results.element_forces[3][step], step)


def test_a_pushover_whose_reference_load_is_on_the_span_takes_its_load_factor() -> None:
    """The results carry the load factor of each step; the span load acts with it.

    Before 0.0.84 the factor was not stored and the diagram stayed straight.
    """
    project = _frame(_push(pattern_ids=[LIVE, LATERAL]))
    results = _run(project)
    for step in (1, 3, -1):
        lam = float(results.load_factor[step])
        _assert_beam(project, results, lam * W_LIVE, results.element_forces[3][step], step)
    assert element_applied_loads(project, results, 3)[2] == ""


def test_a_transient_keeps_the_gravity_span_load_at_the_step_drawn(tmp_path: Path) -> None:
    project = _frame(_gravity(), _shake())
    results = _run(project, tmp_path)
    history = results.element_force_history(3)
    # The default is the last recorded step; any other one is drawn with its own end forces.
    for step in (-1, 0, 7):
        _assert_beam(project, results, W_FACTORED, history[step], step)
    assert not np.allclose(history[7], history[-1])


def test_a_removed_preload_pattern_is_gone(tmp_path: Path) -> None:
    project = _frame(_gravity(), _shake(remove_patterns=[LIVE]))
    results = _run(project, tmp_path)
    _assert_beam(project, results, 1.2 * W_DEAD, results.element_force_history(3)[-1])


def test_the_rc_frame_lateral_case_carries_the_floor_load() -> None:
    project = rc_frame.build_rc_space_frame()
    case = next(c for c in project.analyses if c.id == rc_frame.ELF)
    results = OpenSeesRunner(project).run(case)
    row = results.element_forces[20101][-1]
    w = (row[2] + row[8]) / rc_frame.LX
    curve = element_force_curve(project, results, 20101, ForceComponent.M2)
    assert curve is not None
    s, moment = curve
    x = s * rc_frame.LX
    assert moment == pytest.approx(row[4] + row[2] * x - w * x**2 / 2, rel=1e-6, abs=1e-6)
    assert float(np.interp(0.5, s, moment)) == pytest.approx(42.95, abs=0.1)
