"""A pushover reaches its target when the target is a whole number of steps."""

from __future__ import annotations

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    ElasticUniaxial,
    LinearTimeSeries,
    NodalLoad,
    PlainLoadPattern,
    PushoverCase,
)
from opensees_studio.services.verification.base import run_case, spring_mass


# int(0.3 / 0.1) is 2 and int(0.88 / 0.002) is 439; 0.25 / 0.1 really has two whole steps.
@pytest.mark.parametrize(
    ("target", "step", "steps"),
    [(0.3, 0.1, 3), (-0.3, 0.1, 3), (0.88, 0.002, 440), (0.5, 0.1, 5), (0.25, 0.1, 2)],
)
def test_the_last_step_is_the_target(target: float, step: float, steps: int) -> None:
    project = spring_mass([ElasticUniaxial(id=1, name="k", E=1e3)])
    project.time_series.append(LinearTimeSeries(id=1, name="Ramp"))
    push = NodalLoad(node_id=2, forces=(1.0, 0.0, 0.0, 0.0, 0.0, 0.0))
    project.load_patterns.append(
        PlainLoadPattern(id=1, name="P", time_series_id=1, nodal_loads=[push])
    )
    case = PushoverCase(
        id=1,
        name="Push",
        pattern_ids=[1],
        control_node=2,
        control_dof=1,
        target_disp=target,
        step_size=step,
    )
    project.analyses.append(case)
    result = run_case(project, case)
    assert result.n_steps == steps
    reached = step * steps * (1 if target > 0 else -1)
    assert result.control_disp[-1] == pytest.approx(reached, rel=1e-9)
