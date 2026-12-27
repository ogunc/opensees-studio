"""A planned rectangular concrete tank (ACI 350-20, phase T1) solved by OpenSees."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.tanks.concrete import ConcreteTankSpec, plan_concrete_tank
from opensees_studio.services.opensees_runner import OpenSeesRunner


def test_the_ground_takes_the_liquid_and_the_concrete() -> None:
    project = Project(ndm=3, ndf=6)
    spec = ConcreteTankSpec(length=12.0, width=8.0, cells_x=2, mesh_size=1.0)
    plan = plan_concrete_tank(project, spec)
    plan.model.apply(project)
    project.validate_references()
    cases = {c.name: c for c in project.analyses}
    coords = {n.id: n.coords for n in project.nodes}

    def run(name: str):  # type: ignore[no-untyped-def]
        return OpenSeesRunner(project).run(cases[name])

    def base(results) -> np.ndarray:  # type: ignore[no-untyped-def]
        return sum(np.asarray(r)[-1][:3] for r in results.node_reaction.values())

    def at(x: float, y: float, z: float) -> int:
        return next(i for i, c in coords.items() if np.allclose(c, (x, y, z)))

    half = plan.summary.water_weight / 2.0 * 1000.0
    full = run("WATER C1")
    assert base(full) == pytest.approx([0.0, 0.0, half], rel=1e-6, abs=1e-3)
    assert base(run("DEAD"))[2] == pytest.approx(plan.summary.concrete_weight * 1000.0, rel=1e-6)
    # The water pushes the end wall of its cell out (-X) and the partition into
    # the empty cell (+X), each against the tilt of the whole tank.
    z = spec.mesh_z()[2]
    end, partition, far = (
        np.asarray(full.node_disp[at(x, 4.0, z)])[-1][0] for x in (0.0, 6.0, 12.0)
    )
    assert end < far < partition


def test_soil_balances_itself_and_the_ground_water_lifts_the_slab() -> None:
    project = Project(ndm=3, ndf=6)
    spec = ConcreteTankSpec(
        length=8.0, width=6.0, mesh_size=1.0, backfill_height=3.0, groundwater_height=1.5
    )
    plan_concrete_tank(project, spec).model.apply(project)
    cases = {c.name: c for c in project.analyses}

    def base(name: str) -> np.ndarray:
        results = OpenSeesRunner(project).run(cases[name])
        return sum(np.asarray(r)[-1][:3] for r in results.node_reaction.values())

    # Earth pressure from all four sides: no resultant.
    assert base("SOIL") == pytest.approx([0.0, 0.0, 0.0], abs=1e-3)
    # The water on the walls balances too; the uplift on the modelled slab
    # (between the walls' centre lines) goes into the springs, downwards.
    uplift = 9810.0 * (1.5 + 0.175) * 8.0 * 6.0
    assert base("GROUND WATER") == pytest.approx([0.0, 0.0, -uplift], rel=1e-6, abs=1e-3)


def test_the_earthquake_cases_carry_the_aci_350_3_forces() -> None:
    from opensees_studio.core.tanks.concrete import ConcreteTankLoads
    from opensees_studio.core.tanks.concrete_seismic import ConcreteTankSeismic

    project = Project(ndm=3, ndf=6)
    spec = ConcreteTankSpec(length=12.0, width=8.0, cells_x=2, mesh_size=1.0)
    loads = ConcreteTankLoads(roof_dead=1.0, seismic=ConcreteTankSeismic(sds=0.9, sd1=0.5))
    plan = plan_concrete_tank(project, spec, loads=loads)
    plan.model.apply(project)
    cases = {c.name: c for c in project.analyses}
    f = plan.summary.seismic.forces["X"]  # type: ignore[union-attr]
    k = f.ci * 1.25 / 2.25

    def base(name: str) -> np.ndarray:
        results = OpenSeesRunner(project).run(cases[name])
        return sum(np.asarray(r)[-1][:3] for r in results.node_reaction.values())

    walls = (2 * (12.0 + 8.0) * 4.0 * 0.30 + 8.0 * 4.0 * 0.25) * 24.0 * f.epsilon * k
    roof = 12.0 * 8.0 * (0.20 * 24.0 + 1.0) * k
    impulsive = 2 * f.pi + walls + roof
    # The springs under the slab take the base shear (reactions oppose the load).
    assert -base("EQ X IMPULSIVE")[0] * 1e-3 == pytest.approx(impulsive, rel=1e-6)
    assert -base("EQ X CONVECTIVE")[0] * 1e-3 == pytest.approx(2 * f.pc, rel=1e-6)
    assert base("EQ X CONVECTIVE")[1] == pytest.approx(0.0, abs=1e-3)


def test_a_circular_tank_rings_the_water_with_hoop_tension() -> None:
    from opensees_studio.core.tanks.circular import CircularTankSpec

    project = Project(ndm=3, ndf=6)
    # Open, tall enough that the base's bending dies out well below the top:
    # beta = 1.285 / sqrt(R t) is about 1.05 / m.
    spec = CircularTankSpec(
        diameter=10.0, wall_height=8.0, water_depth=7.5, roof_thickness=0.0, mesh_size=1.0
    )
    plan = plan_concrete_tank(project, spec)
    plan.model.apply(project)
    project.validate_references()
    cases = {c.name: c for c in project.analyses}
    results = OpenSeesRunner(project).run(cases["WATER"])
    reactions = sum(np.asarray(r)[-1][:3] for r in results.node_reaction.values())
    n = spec.around()
    polygon = n / 2.0 * 25.0 * np.sin(2.0 * np.pi / n)
    # The liquid on the modelled slab (the polygon of the wall's joints).
    assert reactions == pytest.approx([0.0, 0.0, 9810.0 * 7.5 * polygon], rel=1e-6, abs=1e-2)
    coords = {nd.id: np.asarray(nd.coords) for nd in project.nodes}
    middle = {
        e.id: float(np.mean([coords[i][2] for i in e.nodes]))
        for e in project.elements
        if e.id in set(plan.tank.members["walls"])
    }
    z = min(set(middle.values()), key=lambda v: abs(v - 4.5))
    ring = [e for e, v in middle.items() if v == z]
    assert len(ring) == n
    for element_id in ring:
        hoop = np.asarray(results.element_stresses[element_id])[-1][0]
        # Membrane theory: N = gamma_w (HL - z) R, within the polygon's error.
        assert hoop == pytest.approx(9810.0 * (7.5 - z) * 5.0, rel=0.02)


def test_the_earthquake_of_a_circular_tank() -> None:
    from opensees_studio.core.tanks.circular import CircularTankSpec
    from opensees_studio.core.tanks.concrete import ConcreteTankLoads
    from opensees_studio.core.tanks.concrete_seismic import ConcreteTankSeismic

    project = Project(ndm=3, ndf=6)
    spec = CircularTankSpec(diameter=12.0, mesh_size=1.0)
    loads = ConcreteTankLoads(roof_dead=1.0, seismic=ConcreteTankSeismic(sds=0.9, sd1=0.5))
    plan = plan_concrete_tank(project, spec, loads=loads)
    plan.model.apply(project)
    cases = {c.name: c for c in project.analyses}
    f = plan.summary.seismic.forces["X"]  # type: ignore[union-attr]
    k = f.ci * 1.25 / 2.25
    coords = {n.id: np.asarray(n.coords) for n in project.nodes}

    def area(group: str) -> float:
        total = 0.0
        for e in plan.tank.members[group]:
            x1, x2, x3, x4 = (
                coords[i] for i in next(x for x in project.elements if x.id == e).nodes
            )
            total += 0.5 * float(np.linalg.norm(np.cross(x3 - x1, x4 - x2)))
        return total

    def base(name: str) -> np.ndarray:
        results = OpenSeesRunner(project).run(cases[name])
        return sum(np.asarray(r)[-1][:3] for r in results.node_reaction.values())

    walls = area("walls") * 0.30 * 24.0 * f.epsilon * k
    roof = area("roof") * (0.20 * 24.0 + 1.0) * k
    # The cos(theta) pressure on the polygon of shells gives Pi within its error.
    shear = -base("EQ X IMPULSIVE") * 1e-3
    assert shear[0] == pytest.approx(f.pi + walls + roof, rel=0.01)
    assert shear[1] == pytest.approx(0.0, abs=1e-6 * shear[0])
    convective = -base("EQ Y CONVECTIVE") * 1e-3
    assert convective[1] == pytest.approx(f.pc, rel=0.01)
    assert convective[0] == pytest.approx(0.0, abs=1e-6 * convective[1])


def test_the_earth_of_chapter_8_pushes_one_wall_at_a_time() -> None:
    from opensees_studio.core.tanks.concrete import ConcreteTankLoads
    from opensees_studio.core.tanks.concrete_seismic import ConcreteTankSeismic

    project = Project(ndm=3, ndf=6)
    spec = ConcreteTankSpec(
        length=8.0,
        width=6.0,
        roof_thickness=0.0,
        mesh_size=1.0,
        backfill_height=3.0,
        groundwater_height=1.5,
    )
    seismic = ConcreteTankSeismic(sds=1.0, sd1=0.4, importance=1.0, interpolate_ri=True)
    plan = plan_concrete_tank(project, spec, loads=ConcreteTankLoads(seismic=seismic))
    plan.model.apply(project)
    cases = {c.name: c for c in project.analyses}
    summary = plan.summary.seismic
    assert summary is not None
    f = summary.forces["X"]

    def base(name: str) -> np.ndarray:
        results = OpenSeesRunner(project).run(cases[name])
        return sum(np.asarray(r)[-1][:3] for r in results.node_reaction.values())

    # R8.1b by hand: buried 3.0 of the 3.5 m of liquid, Ri 2.25 + (3.25 - 2.25) 3/3.5.
    ri = 2.25 + 1.0 * 3.0 / 3.5
    gamma = (18.0 * 1.5 + (20.0 - 9.81) * 1.5) / 3.0
    peq = 1.0 / 2.5 * (gamma * 3.0**2 + 9.81 * 1.5**2) / ri
    assert summary.ri == pytest.approx(ri)
    assert summary.earth == pytest.approx(peq)
    # The whole width of the wall at either end (between centre lines), pushed in.
    assert -base("EQ +X EARTH") * 1e-3 == pytest.approx([peq * 6.0, 0, 0], rel=1e-6, abs=1e-6)
    assert -base("EQ -Y EARTH") * 1e-3 == pytest.approx([0, -peq * 8.0, 0], rel=1e-6, abs=1e-6)
    walls = 2 * (8.0 + 6.0) * 4.0 * 0.30 * 24.0 * f.epsilon * f.ci / ri
    assert -base("EQ X INERTIA")[0] * 1e-3 == pytest.approx(walls, rel=1e-6)


def test_the_earth_of_a_circular_tank_adds_up_over_its_diameter() -> None:
    from opensees_studio.core.tanks.circular import CircularTankSpec
    from opensees_studio.core.tanks.concrete import ConcreteTankLoads
    from opensees_studio.core.tanks.concrete_seismic import ConcreteTankSeismic

    project = Project(ndm=3, ndf=6)
    spec = CircularTankSpec(diameter=12.0, mesh_size=1.0, backfill_height=2.0)
    seismic = ConcreteTankSeismic(sds=1.0, sd1=0.4, yielding_walls=True)
    plan = plan_concrete_tank(project, spec, loads=ConcreteTankLoads(seismic=seismic))
    plan.model.apply(project)
    cases = {c.name: c for c in project.analyses}
    summary = plan.summary.seismic
    assert summary is not None
    # R8.1a, on grade (Ri 2.25), I 1.25.
    assert summary.earth == pytest.approx(3 / 8 * 1.0 / 2.5 * 18.0 * 2.0**2 * 1.25 / 2.25)
    results = OpenSeesRunner(project).run(cases["EQ -X EARTH"])
    shear = -sum(np.asarray(r)[-1][:3] for r in results.node_reaction.values()) * 1e-3
    assert shear[0] == pytest.approx(-summary.earth * 12.0, rel=0.01)
    assert shear[1] == pytest.approx(0.0, abs=1e-6 * abs(shear[0]))


def test_buttresses_and_the_soil_on_the_toe_weigh_on_the_springs() -> None:
    project = Project(ndm=3, ndf=6)
    spec = ConcreteTankSpec(
        length=8.0,
        width=6.0,
        mesh_size=0.5,
        buttresses=True,
        buttress_spacing=3.0,
        slab_projection=0.5,
        backfill_height=2.0,
    )
    plan = plan_concrete_tank(project, spec)
    plan.model.apply(project)
    project.validate_references()
    cases = {c.name: c for c in project.analyses}
    results = OpenSeesRunner(project).run(cases["DEAD"])
    base = sum(np.asarray(r)[-1][:3] for r in results.node_reaction.values())
    # 0.30 x 0.50 buttresses, 4 m high, reaching 0.15 + 0.50 from the walls' centre line.
    assert spec.buttress_count() == 2 * (2 + 1)
    fins = 6 * 0.65 * 4.0 * 0.30 * 24.0
    toe = ((8.0 + 1.3) * (6.0 + 1.3) - 8.3 * 6.3) * 18.0 * (2.0 - 0.175)
    assert plan.summary.toe_soil_weight == pytest.approx(toe)
    total = plan.summary.concrete_weight + plan.summary.toe_soil_weight
    assert base == pytest.approx([0.0, 0.0, total * 1000.0], rel=1e-6, abs=1e-3)
    assert plan.summary.concrete_weight == pytest.approx(
        (2 * 14.0 * 4.0 * 0.30 + 9.3 * 7.3 * 0.35 + 8.0 * 6.0 * 0.20) * 24.0 + fins
    )


def test_roof_beams_carry_the_roof_and_weigh_once() -> None:
    def solve(beams: str):  # type: ignore[no-untyped-def]
        project = Project(ndm=3, ndf=6)
        spec = ConcreteTankSpec(
            length=12.0, width=8.0, mesh_size=1.0, roof_beams=beams, roof_beam_spacing=3.0
        )
        plan = plan_concrete_tank(project, spec)
        plan.model.apply(project)
        project.validate_references()
        cases = {c.name: c for c in project.analyses}
        dead = OpenSeesRunner(project).run(cases["DEAD"])
        live = OpenSeesRunner(project).run(cases["LIVE ROOF"])
        weight = sum(np.asarray(r)[-1][2] for r in dead.node_reaction.values())
        assert weight == pytest.approx(plan.summary.concrete_weight * 1000.0, rel=1e-6)
        top = max(n.coords[2] for n in project.nodes)
        roof = [n.id for n in project.nodes if abs(n.coords[2] - top) < 1e-9]
        return min(np.asarray(live.node_disp[n])[-1][2] for n in roof), plan

    plain, _ = solve("")
    stiff, plan = solve("Y")
    # Three beams across the 12 m length (every 3 m) take most of the roof's sag.
    assert len(plan.tank.members["roof_beams"]) == 3 * 8
    assert stiff < 0.0 and abs(stiff) < 0.6 * abs(plain)
    # The stems below the 200 mm slab: 3 beams 8 m long, 0.30 x 0.40 m.
    stems = 3 * 8.0 * 0.30 * 0.40 * 24.0
    plain_weight = solve("")[1].summary.concrete_weight
    assert plan.summary.concrete_weight - plain_weight == pytest.approx(stems)


def test_partial_partitions_weigh_and_balance() -> None:
    from opensees_studio.core.tanks.partial_partitions import parse_partial_partitions

    project = Project(ndm=3, ndf=6)
    spec = ConcreteTankSpec(
        length=12.0,
        width=8.0,
        mesh_size=1.0,
        partial_partitions=parse_partial_partitions("x=4: 0-5; y=6.5: 6-12"),
    )
    plan = plan_concrete_tank(project, spec)
    plan.model.apply(project)
    cases = {c.name: c for c in project.analyses}

    def base(name: str) -> np.ndarray:
        results = OpenSeesRunner(project).run(cases[name])
        return sum(np.asarray(r)[-1][:3] for r in results.node_reaction.values())

    # 11 m of 250 mm partition, 4 m high, in the concrete weight; the water still all there.
    assert plan.summary.concrete_weight == pytest.approx(
        plan_concrete_tank(
            Project(ndm=3, ndf=6), ConcreteTankSpec(length=12.0, width=8.0)
        ).summary.concrete_weight
        + 11.0 * 4.0 * 0.25 * 24.0
    )
    assert base("DEAD")[2] == pytest.approx(plan.summary.concrete_weight * 1000.0, rel=1e-6)
    water = plan.summary.water_weight * 1000.0
    assert base("WATER") == pytest.approx([0.0, 0.0, water], rel=1e-6, abs=1e-3)
