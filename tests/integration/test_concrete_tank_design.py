"""Design → Concrete Tank Reinforcement (ACI 350-20) over a solved tank."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.design.aci350 import SectionData, durability_steel
from opensees_studio.core.design.wood_armer import orthogonal_demand, wood_armer
from opensees_studio.core.tanks.concrete import ConcreteTankSpec, plan_concrete_tank
from opensees_studio.services.combination import combine_results
from opensees_studio.services.concrete_tank_design import TankDesignSettings, tank_reinforcement
from opensees_studio.services.opensees_runner import OpenSeesRunner


def test_the_walls_and_slabs_of_a_solved_tank_get_their_steel() -> None:
    project = Project(ndm=3, ndf=6)
    spec = ConcreteTankSpec(length=12.0, width=8.0, cells_x=2, mesh_size=1.0)
    plan_concrete_tank(project, spec).model.apply(project)
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses}
    settings = TankDesignSettings(joint_spacing=12.0)
    report = tank_reinforcement(project, results, settings)

    rows = {(r.section, r.face, r.direction): r.worst for r in report.rows}
    assert {s for s, _f, _d in rows} == {
        "Walls 300 mm",
        "Partition walls 250 mm",
        "Bottom slab 350 mm",
        "Roof slab 200 mm",
    }
    assert {f for s, f, _d in rows if s == "Walls 300 mm"} == {"inner", "outer"}
    assert {f for s, f, _d in rows if s == "Partition walls 250 mm"} == {"+X face", "-X face"}
    # The water bends the walls: the vertical bars are sized by the cracking
    # limit of a service combination (fy / fs,max exceeds 1.4 / 0.9).
    worst = rows[("Walls 300 mm", "outer", "vertical")]
    assert worst.governs == "durability"
    assert worst.combination.endswith("(service)")
    # The same number by hand from that element's resultants.
    combo = next(c for c in project.combinations if c.name == worst.combination)
    row = combine_results(project, combo.id, results).max.element_stresses[worst.element_id][-1]
    moment = wood_armer(row).minus.along_2  # the -3 face is the outer one, local 2 vertical
    tension = orthogonal_demand(row[0], row[1], row[2]).along_2 / 2.0
    section = SectionData(thickness=0.3, fc=28e6, fy=420e6, two_way=False)
    assert worst.required == pytest.approx(durability_steel(section, moment, tension))
    # 12 m between movement joints (39 ft): maximum restraint (1 %, half per
    # face) for the horizontal bars of the first 6 ft of the walls.
    horizontal = rows[("Walls 300 mm", "inner", "horizontal")]
    assert horizontal.required >= 0.01 * 0.3 / 2 - 1e-12
    assert any("15.7.2" in note for note in report.notes)
    assert report.failing and np.isfinite(report.max_ratio)


def test_the_wall_of_a_circular_tank_has_an_inner_and_an_outer_face() -> None:
    from opensees_studio.core.tanks.circular import CircularTankSpec

    project = Project(ndm=3, ndf=6)
    spec = CircularTankSpec(diameter=30.0, mesh_size=1.5)
    plan_concrete_tank(project, spec).model.apply(project)
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses}
    report = tank_reinforcement(project, results)
    rows = {(r.section, r.face, r.direction): r.worst for r in report.rows}
    assert {(f, d) for s, f, d in rows if s == "Walls 300 mm"} == {
        (face, direction) for face in ("inner", "outer") for direction in ("horizontal", "vertical")
    }
    # 30 m across, the ring tension (about 9.81 x 3.5 x 15 kN/m low in the wall)
    # needs more than the shrinkage minimum, with the cracking limit of a
    # service combination.
    hoop = rows[("Walls 300 mm", "inner", "horizontal")]
    assert hoop.governs == "durability" and hoop.combination.endswith("(service)")


def test_buttresses_and_a_toe_keep_the_walls_inner_and_outer_faces() -> None:
    project = Project(ndm=3, ndf=6)
    spec = ConcreteTankSpec(
        length=8.0,
        width=6.0,
        mesh_size=1.0,
        buttresses=True,
        buttress_spacing=3.0,
        slab_projection=0.5,
    )
    plan_concrete_tank(project, spec).model.apply(project)
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses}
    report = tank_reinforcement(project, results, TankDesignSettings(joint_spacing=8.0))
    faces = {(r.section, r.face) for r in report.rows}
    assert {f for s, f in faces if s == "Walls 300 mm"} == {"inner", "outer"}
    assert {f for s, f in faces if s.startswith("Buttresses")} == {
        "+X face",
        "-X face",
        "+Y face",
        "-Y face",
    }


def test_the_ground_water_lifts_the_slab_of_an_empty_light_tank() -> None:
    from opensees_studio.core.tanks.concrete import ConcreteTankLoads
    from opensees_studio.services.tank_soil import soil_pressures

    project = Project(ndm=3, ndf=6)
    spec = ConcreteTankSpec(
        length=8.0,
        width=6.0,
        mesh_size=1.0,
        roof_thickness=0.0,
        bottom_thickness=0.25,
        backfill_height=4.0,
        groundwater_height=4.0,
    )
    loads = ConcreteTankLoads(allowable_bearing=100.0)
    plan = plan_concrete_tank(project, spec, loads=loads)
    assert loads.vertical_modulus == 12_000.0  # Bowles: 40 x 3 x 100
    assert plan.summary.floats
    plan.model.apply(project)
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses}
    report = soil_pressures(project, results, 100.0)
    rows = {r.combination: r for r in report.rows}
    full = rows["D + F (service)"]
    # At least the mean pressure of the concrete and the water over the slab.
    mean = (plan.summary.concrete_weight + plan.summary.water_weight) / 48.0
    assert full.lifted_area == 0.0 and full.max_pressure >= mean
    empty = rows["0.9D + 1.6H"]
    assert empty.lifted_area == pytest.approx(48.0) and empty.max_pressure == 0.0
    assert any("lifts off" in note for note in report.notes)


def test_compression_only_springs_let_the_slab_lift() -> None:
    from opensees_studio.core.tanks.concrete import ConcreteTankLoads
    from opensees_studio.services.tank_soil import soil_pressures

    project = Project(ndm=3, ndf=6)
    spec = ConcreteTankSpec(
        length=8.0,
        width=6.0,
        cells_x=2,
        mesh_size=1.0,
        roof_thickness=0.0,
        bottom_thickness=0.4,
        backfill_height=4.0,
        groundwater_height=2.0,
    )
    loads = ConcreteTankLoads(compression_only=True)
    plan_concrete_tank(project, spec, loads=loads).model.apply(project)
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses}
    rows = {r.combination: r for r in soil_pressures(project, results).rows}
    # One cell full on its springs, the other side of the slab rising off them.
    assert rows["D + F[C1] (service)"].max_pressure > rows["D (service)"].max_pressure
    springs = [r for r in rows.values() if r.lifted_area > 0.0]
    assert springs, "some combination lifts part of the slab"


def test_roof_beams_get_bars_and_stirrups() -> None:
    from opensees_studio.services.tank_beam_design import has_beams, tank_beam_design

    project = Project(ndm=3, ndf=6)
    spec = ConcreteTankSpec(
        length=12.0, width=8.0, mesh_size=1.0, roof_beams="Y", roof_beam_spacing=3.0
    )
    plan_concrete_tank(project, spec).model.apply(project)
    assert has_beams(project)
    results = {c.id: OpenSeesRunner(project).run(c) for c in project.analyses}
    report = tank_beam_design(project, results)
    assert [(r.axis, r.position) for r in report.rows] == [("Y", 3.0), ("Y", 6.0), ("Y", 9.0)]
    middle = report.rows[1]
    assert middle.ok and middle.width == 0.30 and middle.height == 0.60
    assert middle.bottom > 0.0 and middle.top > 0.0 and middle.shear > 0.0
    assert {middle.bottom_governs, middle.top_governs} <= {"strength", "durability", "minimum"}
    # The spacing is at most d/2 (11.4.5.1).
    assert 0.0 < middle.stirrup_spacing <= (0.60 - 0.0635 - 0.010) / 2.0 + 1e-9
    # The two outer lines carry the same as each other (symmetry).
    assert report.rows[0].bottom == pytest.approx(report.rows[2].bottom, rel=1e-6)
