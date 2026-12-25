"""A planned transmission tower solved by OpenSees and checked to ASCE 10-15."""

from __future__ import annotations

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.lattice_tower import Bracing, LatticeTowerSpec, Panel
from opensees_studio.core.towers.transmission import (
    CrossArm,
    LoadHypothesis,
    StructureWind,
    TransmissionLoads,
    WireLoad,
    plan_transmission_tower,
)
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.tower_check import tower_check


def test_wire_loads_reach_the_supports_and_every_member_is_checked() -> None:
    spec = LatticeTowerSpec(
        legs=4,
        base_width=5.0,
        top_width=1.5,
        taper_height=16.0,
        panels=tuple(Panel(h, Bracing.X) for h in (4.0, 4.0, 4.0, 4.0, 3.0, 3.0)),
    )
    arms = (CrossArm(4, 3.0), CrossArm(5, 1.5, panels=1, name="G"))
    wires = tuple(
        WireLoad(f"{name} {side}", vertical=10.0, transverse=5.0, longitudinal=2.0)
        for name in ("C1", "G")
        for side in ("+Y", "-Y")
    )
    loads = TransmissionLoads(
        (LoadHypothesis("H1", wires, wind_azimuth=0.0), LoadHypothesis("H2", wires, None)),
        StructureWind(speed=40.0),
    )
    project = Project()
    plan = plan_transmission_tower(project, spec, arms, loads=loads)
    plan.model.apply(project)
    results = {case.id: OpenSeesRunner(project).run(case) for case in project.analyses}
    wires_case = next(c for c in project.analyses if c.name == "WIRES H2")
    reactions = results[wires_case.id].node_reaction
    total = [sum(float(r[-1][k]) for r in reactions.values()) for k in range(3)]
    assert total == pytest.approx([-4 * 2.0e3, -4 * 5.0e3, 4 * 10.0e3], rel=1e-6)

    report = tower_check(project, results, standard="ASCE 10-15")
    assert report.checked == len(project.elements)
    assert not report.notes
    roles = {m.role for m in report.members}
    assert roles == {"leg", "diagonal", "horizontal"}
