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
