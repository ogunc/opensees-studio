"""A planned stair solved by OpenSees: the supports carry the live load on its plan."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.stairs import StairLoads, StairSpec, plan_stair
from opensees_studio.services.opensees_runner import OpenSeesRunner


@pytest.mark.parametrize(
    ("kind", "support"), [("straight", "posts"), ("u", "posts"), ("l", "hung")]
)
def test_the_supports_carry_the_live_load(kind: str, support: str) -> None:
    spec = StairSpec(
        height=3.0,
        width=1.2,
        risers=18,
        going=0.28,
        kind=kind,
        landing_length=1.3 if kind == "u" else 0.0,
        well=0.1 if kind == "u" else 0.0,
        landing_support=support,
    )
    project = Project()
    plan = plan_stair(project, spec, loads=StairLoads(finish=0.0))
    plan.model.apply(project)
    project.validate_references()
    case = next(c for c in project.analyses if c.name == "STAIR LIVE")
    results = OpenSeesRunner(project).run(case)
    held = [n.id for n in project.nodes if any(n.restraint)]
    reactions = np.sum(
        [np.asarray(results.node_reaction[n]).reshape(-1, 6)[-1] for n in held], axis=0
    )
    assert reactions[2] == pytest.approx(4790.0 * spec.plan_area(), rel=1e-6)
    assert reactions[0] == pytest.approx(0.0, abs=1e-6 * reactions[2])
    sag = min(np.asarray(results.node_disp[n.id]).reshape(-1, 6)[-1][2] for n in project.nodes)
    assert -0.05 < sag < 0.0
