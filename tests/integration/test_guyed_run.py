"""A planned guyed mast solved by OpenSees: initial tension, slack leeward guys, equilibrium."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.lattice_tower import Bracing, LatticeTowerSpec, uniform_panels
from opensees_studio.core.towers import TowerLoads, TowerWind
from opensees_studio.core.towers.guyed import GuyLevel, plan_guyed
from opensees_studio.services.opensees_runner import OpenSeesRunner


def _tension(results, project, element_id: int) -> float:  # type: ignore[no-untyped-def]
    """A guy's tension: a corotational truss stores ``[-N, 0, 0, N, 0, 0]``
    (``services.truss_forces``)."""
    return float(np.asarray(results.element_forces[element_id])[-1][project.ndm])


def test_the_guys_hold_the_mast() -> None:
    spec = LatticeTowerSpec(
        legs=3,
        base_width=1.0,
        top_width=1.0,
        taper_height=0.0,
        panels=uniform_panels(30.0, 20, Bracing.X),
    )
    project = Project()
    plan = plan_guyed(
        project,
        spec,
        (GuyLevel(15.0, 18.0, "EHS 3/8"), GuyLevel(30.0, 18.0, "EHS 1/2")),
        loads=TowerLoads(wind=TowerWind(speed=45.0, service_speed=None)),
    )
    plan.model.apply(project)
    project.validate_references()
    dead = OpenSeesRunner(project).run(next(c for c in project.analyses if c.name == "DEAD"))
    for guy in plan.guys:
        # The mast shortens a little under the pull of the guys: a few percent lost.
        assert _tension(dead, project, guy) == pytest.approx(plan.tensions[guy], rel=0.06)

    case = next(c for c in project.analyses if c.name == "WIND 0°")
    wind = OpenSeesRunner(project).run(case)
    tensions = [_tension(wind, project, g) for g in plan.guys]
    assert max(tensions) > max(plan.tensions.values())
    assert min(tensions) < 0.5 * min(plan.tensions.values())  # a leeward guy unloads
    assert min(tensions) >= -1e-6  # never in compression

    pattern = next(p for p in project.load_patterns if p.id == case.pattern_ids[0])
    applied = sum(np.asarray(load.forces[:3]) for load in pattern.nodal_loads)
    held = [n.id for n in project.nodes if any(n.restraint)]
    reactions = sum(np.asarray(wind.node_reaction[n])[-1][:3] for n in held)
    # The anchors and the base carry the wind on the mast and the mast half of the guys';
    # the anchor halves of the guys' wind are not applied loads.
    assert reactions[1] == pytest.approx(-applied[1], rel=1e-6)
    assert reactions[2] == pytest.approx(-applied[2], abs=1e-3 * abs(applied[1]))
