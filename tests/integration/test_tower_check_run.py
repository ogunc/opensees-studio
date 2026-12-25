"""Tower Members (TIA-222-H) on a planned tower solved by OpenSees."""

from __future__ import annotations

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.lattice_tower import Bracing, LatticeTowerSpec, uniform_panels
from opensees_studio.core.towers import TowerLoads, TowerWind, plan_tower
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.tower_check import (
    _axial_tension,
    _internal,
    crossing_joints,
    tower_check,
    tower_roles,
)


def test_the_check_reads_every_combination() -> None:
    spec = LatticeTowerSpec(
        legs=4,
        base_width=3.0,
        top_width=1.5,
        taper_height=12.0,
        panels=uniform_panels(18.0, 6, Bracing.X),
    )
    project = Project()
    plan = plan_tower(
        project, spec, loads=TowerLoads(wind=TowerWind(speed=45.0, service_speed=None))
    )
    plan.model.apply(project)
    results = {case.id: OpenSeesRunner(project).run(case) for case in project.analyses}
    report = tower_check(project, results)
    roles = tower_roles(project)
    assert {m.role for m in report.members} == {"leg", "diagonal", "horizontal"}
    assert len(report.members) == len(roles) == len(project.elements)
    assert not report.notes

    # Six panels of X on four faces: a crossing per face and panel.
    assert len(crossing_joints(project, roles)) == 6 * 4

    # The most compressed leg: its demand is the combination of the cases by hand.
    leg = max((m for m in report.members if m.role == "leg"), key=lambda m: m.compression)
    combo = next(c for c in project.combinations if c.name == leg.governing)
    total = [0.0, 0.0]
    for term in combo.terms:
        ends = _axial_tension(_internal(results[term.ref_id])[leg.element_id])
        total = [t + term.factor * v for t, v in zip(total, ends, strict=True)]
    assert leg.compression == pytest.approx(-min(total), rel=1e-9)
    assert leg.compression > 0.0 and leg.compression_strength > 0.0


def test_a_monopole_shaft_is_checked_by_4_8_2() -> None:
    from opensees_studio.core.towers.monopole import MonopoleSpec, PoleSegment, plan_monopole

    spec = MonopoleSpec(
        segments=(
            PoleSegment(12.0, 0.9, 0.7, 0.008, 0.0),
            PoleSegment(10.0, 0.72, 0.5, 0.006, 1.2),
        ),
        sides=12,
    )
    project = Project()
    plan = plan_monopole(
        project, spec, loads=TowerLoads(wind=TowerWind(speed=45.0, service_speed=None))
    )
    plan.model.apply(project)
    results = {case.id: OpenSeesRunner(project).run(case) for case in project.analyses}
    report = tower_check(project, results)
    assert not report.members and report.poles
    worst = max(report.poles, key=lambda p: p.ratio)
    # The base member governs, with a combination's own P-Delta case.
    assert worst.element_id == min(p.element_id for p in report.poles)
    f, s = worst.forces, worst.strength
    assert worst.ratio == pytest.approx(
        f.axial / s.axial + f.moment / s.flexure + (f.shear / s.shear + f.torque / s.torsion) ** 2
    )
