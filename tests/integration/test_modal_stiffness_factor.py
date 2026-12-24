"""A modal case's stiffness factor scales the frames' stiffness, not the mass."""

from __future__ import annotations

import math

import pytest

pytest.importorskip("openseespy")

from opensees_studio.services.opensees_runner import OpenSeesRunner
from tests.integration._synthetic import grid_frame


def test_a_stiffness_factor_lengthens_every_period_by_its_root() -> None:
    project = grid_frame(2, 2, 2, n_modes=3)
    full = project.analyses[0]
    reduced = full.model_copy(update={"stiffness_factor": 0.8})
    t_full = OpenSeesRunner(project).run(full).periods
    t_reduced = OpenSeesRunner(project).run(reduced).periods
    assert list(t_reduced) == pytest.approx([t / math.sqrt(0.8) for t in t_full], rel=1e-6)
    # The project itself keeps its stiffness.
    assert list(OpenSeesRunner(project).run(full).periods) == pytest.approx(list(t_full))


def _preloaded(p_delta: bool) -> tuple[list[float], list[float]]:
    from opensees_studio.core import LinearTimeSeries, NodalLoad, PlainLoadPattern
    from opensees_studio.core.analysis import StaticCase

    project = grid_frame(1, 1, 3, n_modes=3)
    # Ten times the weight of the floor masses at every joint: a heavy gravity load.
    loads = [
        NodalLoad(node_id=n.id, forces=(0.0, 0.0, -10 * 2500.0 * 9.81, 0.0, 0.0, 0.0))
        for n in project.nodes
        if n.coords[2] > 0
    ]
    project.time_series = [LinearTimeSeries(id=1)]
    project.load_patterns = [
        PlainLoadPattern(id=1, name="Gravity", time_series_id=1, nodal_loads=loads)
    ]
    gravity = StaticCase(id=3, name="Gravity", pattern_ids=[1], p_delta=p_delta)
    plain = project.analyses[0]
    loaded = plain.model_copy(update={"id": 4, "preload_case_ids": [3]})
    project.analyses = [plain, gravity, loaded]
    return (
        list(OpenSeesRunner(project).run(plain).periods),
        list(OpenSeesRunner(project).run(loaded).periods),
    )


def test_a_p_delta_preload_softens_the_modes() -> None:
    plain, loaded = _preloaded(p_delta=True)
    # Compression takes stiffness away: every sway mode is longer.
    assert all(t_loaded > t * 1.01 for t, t_loaded in zip(plain, loaded, strict=True))


def test_a_first_order_preload_leaves_the_modes_alone() -> None:
    plain, loaded = _preloaded(p_delta=False)
    assert loaded == pytest.approx(plain, rel=1e-9)
