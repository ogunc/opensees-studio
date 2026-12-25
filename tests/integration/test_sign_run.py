"""A planned sign solved by OpenSees: the base carries the wind and the weight on the panel."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.signs import SignLoads, SignSpec, SignWind, plan_sign
from opensees_studio.core.wind import asce7_velocity_pressure
from opensees_studio.core.wind_open_asce import asce7_solid_sign_cf
from opensees_studio.services.opensees_runner import OpenSeesRunner


@pytest.mark.parametrize("posts", [1, 2])
def test_the_base_carries_case_a(posts: int) -> None:
    spec = SignSpec(
        panel_width=6.0,
        panel_height=3.0,
        clearance=4.0,
        posts=posts,
        post_spacing=3.0 if posts == 2 else 0.0,
        rails=4,
        studs=1,
    )
    project = Project()
    plan = plan_sign(project, spec, loads=SignLoads(panel_dead=0.0, wind=SignWind(speed=50.0)))
    plan.model.apply(project)
    project.validate_references()
    case = next(c for c in project.analyses if c.name == "Wind A +Y")
    results = OpenSeesRunner(project).run(case)
    reactions = np.sum(
        [np.asarray(results.node_reaction[n]).reshape(-1, 6)[-1] for n in plan.sign.base_nodes],
        axis=0,
    )
    qh = asce7_velocity_pressure(7.0, 50.0, "C", kd=1.0)
    force = qh * 0.85 * 0.85 * asce7_solid_sign_cf(6.0, 3.0, 7.0) * 18.0
    assert reactions[1] == pytest.approx(-force, rel=1e-6)
    # overturning about the base: the resultant at mid-height of the panel
    assert abs(reactions[3]) == pytest.approx(force * 5.5, rel=1e-6)
    top = max(plan.sign.nodes, key=lambda n: n.coords[2])
    sway = np.asarray(results.node_disp[top.id]).reshape(-1, 6)[-1][1]
    assert 0.0 < sway < 0.5
