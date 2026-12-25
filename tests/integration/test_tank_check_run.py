"""Design → Tank Members over a planned elevated tank solved by OpenSees."""

from __future__ import annotations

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
from opensees_studio.services.tank_check import lateral_load_sets, tank_check


def test_every_member_of_the_tower_is_checked() -> None:
    project = Project(ndm=3, ndf=6)
    project.materials.extend(default_materials(1, project.meta.units))
    loads = TankLoads(wind=TankWind(speed=45.0), seismic=TankSeismic(ss=0.3, s1=0.1))
    plan = plan_elevated_tank(project, ElevatedTankSpec(), loads=loads)
    plan.model.apply(project)
    results = {
        c.id: OpenSeesRunner(project).run(c)
        for c in project.analyses
        if c.name.startswith("Comb: ")
    }
    lateral = lateral_load_sets(project)
    assert "D + WIND 0°" in lateral and "D + WATER" not in lateral
    report = tank_check(project, results)
    members = plan.tank.members
    assert len(report.members) == sum(len(members[k]) for k in ("columns", "struts", "rods"))
    roles = {m.role for m in report.members}
    assert roles == {"column", "strut", "rod"}
    columns = [m for m in report.members if m.role == "column"]
    assert all(m.fa < 0.0 for m in columns)  # the water keeps every column in compression
    gravity = max(
        (m for m in columns if m.governing == "D + WATER"), key=lambda m: m.ratio, default=None
    )
    if gravity is not None:
        assert not gravity.lateral
    assert all(m.ratio > 0.0 for m in report.members)
