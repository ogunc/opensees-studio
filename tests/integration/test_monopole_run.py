"""A planned monopole solved by OpenSees: P-Delta combination cases converge and balance."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.towers import Appurtenance, TowerLoads, TowerWind
from opensees_studio.core.towers.monopole import MonopoleSpec, PoleSegment, plan_monopole
from opensees_studio.services.opensees_runner import OpenSeesRunner


def _project() -> Project:
    project = Project()
    project.materials.extend(default_materials(project.next_material_id(), project.meta.units))
    spec = MonopoleSpec(
        segments=(PoleSegment(12.0, 0.9, 0.7, 0.008), PoleSegment(10.0, 0.72, 0.5, 0.006, lap=1.0)),
        sides=12,
    )
    loads = TowerLoads(
        wind=TowerWind(speed=45.0, service_speed=None),
        appurtenances=(Appurtenance("Panels", 21.0, 0.85, 0.35, 0.25, 6, 0.0, 0.8),),
    )
    plan_monopole(project, spec, loads=loads).model.apply(project)
    project.validate_references()
    return project


def _base(project: Project, results) -> np.ndarray:  # type: ignore[no-untyped-def]
    base = next(n.id for n in project.nodes if any(n.restraint))
    return np.asarray(results.node_reaction[base]).reshape(-1, 6)[-1]


def test_the_wind_case_balances_and_p_delta_adds_moment() -> None:
    project = _project()
    wind = next(c for c in project.analyses if c.name == "WIND 0°")
    pattern = next(p for p in project.load_patterns if p.id == wind.pattern_ids[0])
    applied = sum(load.forces[1] for load in pattern.nodal_loads)
    linear = _base(project, OpenSeesRunner(project).run(wind))
    assert linear[1] == pytest.approx(-applied, rel=1e-6)

    combo = next(c for c in project.analyses if c.name == "Comb: 1.2D + 1.0 WIND 0°")
    result = OpenSeesRunner(project).run(combo)
    reaction = _base(project, result)
    assert reaction[1] == pytest.approx(-applied, rel=1e-6)
    # P-Delta: the base moment under 1.2D + W is larger than that of W alone.
    assert abs(reaction[3]) > abs(linear[3]) * 1.001
