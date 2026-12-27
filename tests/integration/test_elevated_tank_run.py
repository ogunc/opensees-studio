"""A planned elevated tank (AWWA D100-21) solved by OpenSees."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.tanks.elevated import (
    ElevatedTankSpec,
    TankLoads,
    TankSeismic,
    TankWind,
    plan_elevated_tank,
)
from opensees_studio.services.opensees_runner import OpenSeesRunner


def test_the_base_takes_the_water_the_wind_and_the_earthquake() -> None:
    project = Project(ndm=3, ndf=6)
    project.materials.extend(default_materials(1, project.meta.units))
    loads = TankLoads(wind=TankWind(speed=45.0), seismic=TankSeismic(ss=1.0, s1=0.4))
    plan = plan_elevated_tank(project, ElevatedTankSpec(), loads=loads)
    plan.model.apply(project)
    project.validate_references()
    feet = plan.tank.column_feet
    cases = {c.name: c for c in project.analyses}

    def base(name: str) -> np.ndarray:
        results = OpenSeesRunner(project).run(cases[name])
        return sum(np.asarray(results.node_reaction[n])[-1][:3] for n in feet)

    water = plan.summary.water_weight * 1000.0
    assert base("WATER") == pytest.approx([0.0, 0.0, water], rel=1e-6, abs=1e-3)
    shear = plan.summary.ai * plan.summary.seismic_weight * 1000.0
    assert base("EQ 0°") == pytest.approx([-shear, 0.0, 0.0], rel=1e-6, abs=1e-3)
    wind = plan.summary.wind_base_shear["WIND 45°"] * 1000.0
    s = np.sqrt(0.5)
    combined = base("Comb: D + WATER + WIND 45°")
    assert combined[:2] == pytest.approx([-wind * s, -wind * s], rel=1e-6)
    assert combined[2] > water
    # Only one rod of each crossing works: the other one is slack.
    results = OpenSeesRunner(project).run(cases["Comb: D + WIND 0°"])
    forces = [np.asarray(results.element_forces[e])[-1] for e in plan.tank.members["rods"]]
    assert any(abs(f).max() < 1.0 for f in forces)
    assert any(abs(f).max() > 1000.0 for f in forces)
