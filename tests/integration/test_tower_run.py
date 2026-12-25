"""A planned telecom tower solved by OpenSees: the base carries the TIA-222-H wind."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.lattice_tower import Bracing, LatticeTowerSpec, uniform_panels
from opensees_studio.core.towers import Appurtenance, TowerLoads, TowerWind, plan_tower
from opensees_studio.services.opensees_runner import OpenSeesRunner


@pytest.mark.parametrize("legs", [3, 4])
def test_the_base_carries_the_wind(legs: int) -> None:
    spec = LatticeTowerSpec(
        legs=legs,
        base_width=3.0,
        top_width=1.5,
        taper_height=12.0,
        panels=uniform_panels(18.0, 6, Bracing.X),
    )
    loads = TowerLoads(
        wind=TowerWind(speed=45.0, service_speed=None),
        appurtenances=(Appurtenance("Dish", 17.0, 1.2, 0.6, 0.4, azimuth=30.0),),
    )
    project = Project()
    plan = plan_tower(project, spec, loads=loads)
    plan.model.apply(project)
    project.validate_references()
    case = next(c for c in project.analyses if c.name == "WIND 0°")
    applied = np.zeros(3)
    pattern_id = case.pattern_ids[0]
    pattern = next(p for p in project.load_patterns if p.id == pattern_id)
    for load in pattern.nodal_loads:
        applied += np.asarray(load.forces[:3])
    results = OpenSeesRunner(project).run(case)
    held = [n.id for n in project.nodes if any(n.restraint)]
    reactions = np.sum(
        [np.asarray(results.node_reaction[n]).reshape(-1, 6)[-1][:3] for n in held], axis=0
    )
    assert reactions == pytest.approx(-applied, rel=1e-6, abs=1e-6 * abs(applied[1]))
    assert applied[1] > 0.0
