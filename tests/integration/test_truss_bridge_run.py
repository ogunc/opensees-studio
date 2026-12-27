"""A planned through-truss bridge (AASHTO LRFD) solved by OpenSees."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.bridges.truss import (
    BridgeLoads,
    BridgeWind,
    TrussBridgeSpec,
    plan_truss_bridge,
)
from opensees_studio.core.default_materials import default_materials
from opensees_studio.services.opensees_runner import OpenSeesRunner


@pytest.mark.parametrize("truss_type", ["pratt", "warren"])
def test_the_bearings_take_the_deck_the_wind_and_a_unit_load(truss_type: str) -> None:
    project = Project(ndm=3, ndf=6)
    project.materials.extend(default_materials(1, project.meta.units))
    spec = TrussBridgeSpec(truss_type=truss_type, panels=7)
    loads = BridgeLoads(barrier_weight=5.0, wind=BridgeWind(speed=45.0))
    plan = plan_truss_bridge(project, spec, loads=loads)
    plan.model.apply(project)
    project.validate_references()
    cases = {c.name: c for c in project.analyses}
    bearings = [n.id for n in project.nodes if any(n.restraint)]

    def reactions(name: str) -> np.ndarray:
        results = OpenSeesRunner(project).run(cases[name])
        return sum(np.asarray(results.node_reaction[n])[-1][:3] for n in bearings)

    dw = plan.summary.dw * 1000.0 * spec.span
    assert reactions("DW") == pytest.approx([0.0, 0.0, dw], rel=1e-6, abs=1e-3)
    shear = plan.summary.wind_shear * 1000.0
    lift = plan.summary.wind_uplift * 1000.0
    assert reactions("WS +Y") == pytest.approx([0.0, -shear, -lift], rel=1e-6, abs=1e-3)

    results = OpenSeesRunner(project).run(cases["Influence stringer 2"])
    totals = sum(np.asarray(results.node_reaction[n])[:, 2] for n in bearings)
    assert totals == pytest.approx(np.ones(len(results.distances)), rel=1e-6)
    # The bottom chord of the middle panel is in tension under any position.
    chord = plan.bridge.members["bottom_chords"][3]
    axial = np.asarray(results.element_forces[chord])[:, 0]
    assert axial.max() <= 1e-9
    assert axial.min() < -0.5
