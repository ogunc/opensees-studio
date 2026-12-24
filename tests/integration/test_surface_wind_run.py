"""Define → Wind on Roof and Cladding, solved by OpenSees: the reactions are the wind's force."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from examples.warehouse_wind import build_warehouse_project

from opensees_studio.core.storey_wind import WindLoadParameters
from opensees_studio.core.surface_wind import CLADDING, MAIN, SurfaceWindParameters, surface_wind
from opensees_studio.core.wind import KGF
from opensees_studio.services.opensees_runner import OpenSeesRunner

#: RNC-07 zone 2, Group B, R2, flat terrain: the pressure of Cp = 1.
Q = 0.0479 * 45.0**2 * KGF


@pytest.mark.parametrize("action", [MAIN, CLADDING])
def test_the_reactions_balance_the_wind_on_the_envelope(action: str) -> None:
    project = build_warehouse_project()
    wind = SurfaceWindParameters(wind=WindLoadParameters(code="rnc07", zone=2), action=action)
    loads = surface_wind(project, [e.id for e in project.elements], wind).cases[0]
    case = next(c for c in project.analyses if c.name == "WIND +X")
    pattern = next(p for p in project.load_patterns if p.id == case.pattern_ids[0])  # type: ignore[attr-defined]
    for name, values in loads.lists().items():
        setattr(pattern, name, values)
    results = OpenSeesRunner(project).run(case)
    reaction = np.sum(
        [np.asarray(r).reshape(-1, 6)[-1][:3] for r in results.node_reaction.values()], axis=0
    )
    assert -reaction == pytest.approx(loads.resultant, rel=1e-6, abs=1e-2)
    if action == MAIN:
        # By hand: the uplift of 24 x 36 m of roof, -0.8 windward and -0.7 leeward.
        assert loads.resultant[2] == pytest.approx((0.8 + 0.7) * Q * 12.0 * 36.0)
    else:
        assert loads.distributed_loads and loads.resultant[2] > 1.2 * Q * 24.0 * 36.0
