"""A planned tower with the TIA-222-H earthquake solved by OpenSees."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.lattice_tower import Bracing, LatticeTowerSpec, uniform_panels
from opensees_studio.core.towers import TowerLoads, plan_tower
from opensees_studio.core.towers.tia_seismic import TowerSeismic
from opensees_studio.services.opensees_runner import OpenSeesRunner


def test_the_base_takes_the_base_shear() -> None:
    project = Project(ndm=3, ndf=6)
    project.materials.extend(default_materials(1, project.meta.units))
    spec = LatticeTowerSpec(
        legs=4,
        base_width=4.0,
        top_width=1.5,
        taper_height=24.0,
        panels=uniform_panels(30.0, 10, Bracing.X),
    )
    plan = plan_tower(project, spec, loads=TowerLoads(seismic=TowerSeismic(ss=1.0, s1=0.4)))
    plan.model.apply(project)
    project.validate_references()
    assert plan.seismic is not None
    held = [n.id for n in project.nodes if any(n.restraint)]
    case = next(c for c in project.analyses if c.name == "EQ 45°")
    results = OpenSeesRunner(project).run(case)
    reactions = sum(np.asarray(results.node_reaction[n])[-1][:3] for n in held)
    shear = plan.seismic.base_shear
    s = np.sqrt(0.5)
    assert reactions == pytest.approx([-shear * s, -shear * s, 0.0], rel=1e-6, abs=1e-6)
