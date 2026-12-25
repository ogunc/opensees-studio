"""A planned tower with TIA-222-H ice solved by OpenSees: the ice case and its combination."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.lattice_tower import Bracing, LatticeTowerSpec, uniform_panels
from opensees_studio.core.towers import TowerIce, TowerLoads, TowerWind, plan_tower
from opensees_studio.services.opensees_runner import OpenSeesRunner


def test_the_ice_case_stands_on_the_base() -> None:
    project = Project(ndm=3, ndf=6)
    project.materials.extend(default_materials(1, project.meta.units))
    spec = LatticeTowerSpec(
        legs=3,
        base_width=4.5,
        top_width=1.5,
        taper_height=24.0,
        panels=uniform_panels(30.0, 10, Bracing.X),
    )
    loads = TowerLoads(wind=TowerWind(speed=45.0, service_speed=None), ice=TowerIce(0.025, 13.4, 2))
    plan = plan_tower(project, spec, loads=loads)
    plan.model.apply(project)
    project.validate_references()
    held = [n.id for n in project.nodes if any(n.restraint)]

    for name in ("ICE", "WIND ICE 0°"):
        case = next(c for c in project.analyses if c.name == name)
        results = OpenSeesRunner(project).run(case)
        pattern = next(p for p in project.load_patterns if p.id == case.pattern_ids[0])
        applied = sum(np.asarray(load.forces[:3]) for load in pattern.nodal_loads)
        reactions = sum(np.asarray(results.node_reaction[n])[-1][:3] for n in held)
        assert reactions == pytest.approx(-applied, rel=1e-6, abs=1e-6)
    assert applied[1] > 0.0  # the wind on ice blows along +Y
