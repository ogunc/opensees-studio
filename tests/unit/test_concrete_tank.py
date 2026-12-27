"""The rectangular concrete tank planner (ACI 350-20, phase T1)."""

from __future__ import annotations

import pytest

from opensees_studio.core import Project
from opensees_studio.core.tanks.concrete import (
    ConcreteTankError,
    ConcreteTankLoads,
    ConcreteTankSpec,
    build_concrete_tank,
    concrete_modulus_mpa,
    fill_patterns,
    ground_pressures,
    partition_positions,
    plan_concrete_tank,
)

_SECTIONS = {"walls": 1, "partitions": 2, "bottom": 3, "roof": 4}


def _loads(model, name: str):  # type: ignore[no-untyped-def]
    pattern = next(p for p in model.patterns if p.name == name)
    return [
        load for pid, _kind, items in model.pattern_loads if pid == pattern.id for load in items
    ]


def test_the_mesh_takes_every_wall_and_the_water_line() -> None:
    spec = ConcreteTankSpec(length=9.0, width=6.0, wall_height=4.0, water_depth=3.3, cells_x=3)
    assert spec.wall_lines_x() == [0.0, 3.0, 6.0, 9.0]
    assert 3.3 in spec.mesh_z()
    assert max(b - a for a, b in zip(spec.mesh_x(), spec.mesh_x()[1:], strict=False)) <= 0.5
    tank = build_concrete_tank(spec, _SECTIONS)
    counts = {key: len(ids) for key, ids in tank.members.items()}
    nx, ny = 18, 12
    nz = len(spec.mesh_z()) - 1
    assert counts == {
        "walls": nz * (2 * ny + 2 * nx),
        "partitions": nz * 2 * ny,
        "bottom": nx * ny,
        "roof": nx * ny,
        "buttresses": 0,
        "roof_beams": 0,
    }
    # Shared joints: every corner node is used by more than one shell.
    assert len(tank.nodes) == len({n.coords for n in tank.nodes})
    held = [n.restraint for n in tank.nodes if any(n.restraint)]
    assert sorted(held) == [
        (False, True, False, False, False, False),
        (True, True, False, False, False, False),
    ]


def test_each_cell_pushes_its_own_walls_outwards() -> None:
    spec = ConcreteTankSpec(cells_x=2, cells_y=2, mesh_size=1.0)
    tank = build_concrete_tank(spec, _SECTIONS)
    coords = {n.id: n.coords for n in tank.nodes}
    shells = {e.id: e for e in tank.elements}
    for cell in range(4):
        x0, x1, y0, y1 = spec.cell_bounds(cell)
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        assert len(tank.cell_bottom[cell]) == 6 * 4
        for element_id, sign in tank.cell_walls[cell]:
            points = [coords[n] for n in shells[element_id].nodes]
            a, b, c = points[0], points[1], points[2]
            u = [b[k] - a[k] for k in range(3)]
            v = [c[k] - b[k] for k in range(3)]
            normal = (
                u[1] * v[2] - u[2] * v[1],
                u[2] * v[0] - u[0] * v[2],
                u[0] * v[1] - u[1] * v[0],
            )
            mid = [sum(p[k] for p in points) / 4.0 for k in range(3)]
            outwards = normal[0] * (mid[0] - cx) + normal[1] * (mid[1] - cy)
            assert outwards * sign > 0.0
    # A partition shell bounds two cells, with opposite signs.
    partition = tank.members["partitions"][0]
    signs = [s for walls in tank.cell_walls.values() for e, s in walls if e == partition]
    assert sorted(signs) == [-1, 1]


def test_the_plan_has_one_water_case_per_cell_and_service_combinations() -> None:
    project = Project(ndm=3, ndf=6)
    spec = ConcreteTankSpec(cells_x=2, mesh_size=1.0)
    plan = plan_concrete_tank(project, spec, loads=ConcreteTankLoads(roof_dead=1.5))
    model = plan.model
    assert [c.name for c in model.cases] == ["DEAD", "WATER C1", "WATER C2", "LIVE ROOF"]
    assert [c.name for c in model.combinations] == [
        "D + F (service)",
        "D (service)",
        "1.4(D + F)",
        "1.4D",
        "D + F + Lr (service)",
        "D + Lr (service)",
        "1.2(D + F) + 1.6Lr",
        "1.2D + 1.6Lr",
        "D + F[C1] (service)",
        "1.4(D + F[C1])",
        "D + F[C1] + Lr (service)",
        "1.2(D + F[C1]) + 1.6Lr",
        "D + F[C2] (service)",
        "1.4(D + F[C2])",
        "D + F[C2] + Lr (service)",
        "1.2(D + F[C2]) + 1.6Lr",
    ]
    factors = {c.name: sorted(t.factor for t in c.terms) for c in model.combinations}
    assert factors["1.4(D + F[C2])"] == [1.4, 1.4]
    assert factors["D + F (service)"] == [1.0, 1.0, 1.0]
    assert factors["1.4(D + F)"] == [1.4, 1.4, 1.4]
    assert factors["1.4D"] == [1.4]
    assert factors["1.2(D + F) + 1.6Lr"] == [1.2, 1.2, 1.2, 1.6]
    assert factors["1.2D + 1.6Lr"] == [1.2, 1.6]
    assert model.workspace == "tank"
    assert len(model.area_springs) == len(plan.tank.bottom)
    assert model.area_springs[0].stiffness == pytest.approx(20e6)
    (depth,) = model.joint_patterns
    assert max(depth.values.values()) == pytest.approx(3.5)
    water = _loads(model, "WATER C1")
    assert {load.joint_pattern_id for load in water} == {depth.id}
    assert {abs(load.value) for load in water} == {9810.0}
    dead = _loads(model, "DEAD")
    assert {load.value for load in dead} == {-1500.0}
    assert plan.summary.capacity == pytest.approx(12.0 * 8.0 * 3.5)
    assert plan.summary.ec == pytest.approx(concrete_modulus_mpa(28.0))
    names = [g.name for g in model.groups]
    assert names == ["Walls", "Partition walls", "Bottom slab", "Roof slab"]
    model.apply(project)
    project.validate_references()


def test_an_open_tank_has_no_roof_and_no_roof_live_load() -> None:
    plan = plan_concrete_tank(
        Project(ndm=3, ndf=6), ConcreteTankSpec(roof_thickness=0.0, mesh_size=1.0)
    )
    assert not plan.tank.members["roof"]
    assert [c.name for c in plan.model.cases] == ["DEAD", "WATER"]
    names = [c.name for c in plan.model.combinations]
    assert names == ["D + F (service)", "D (service)", "1.4(D + F)", "1.4D"]


@pytest.mark.parametrize(
    "spec",
    [
        ConcreteTankSpec(water_depth=5.0),
        ConcreteTankSpec(cells_x=0),
        ConcreteTankSpec(mesh_size=0.0),
        ConcreteTankSpec(length=0.5, cells_x=2),
        ConcreteTankSpec(length=200.0, width=200.0, mesh_size=0.2),
        ConcreteTankSpec(cells_x=3, partitions_x=(4.0,)),
        ConcreteTankSpec(cells_x=3, partitions_x=(6.0, 4.0)),
        ConcreteTankSpec(cells_x=2, partitions_x=(12.0,)),
        ConcreteTankSpec(cells_x=2, partitions_x=(0.2,)),
    ],
)
def test_the_spec_is_checked(spec: ConcreteTankSpec) -> None:
    with pytest.raises(ConcreteTankError):
        plan_concrete_tank(Project(ndm=3, ndf=6), spec)


def test_a_2d_model_is_refused() -> None:
    with pytest.raises(ConcreteTankError, match="3D"):
        plan_concrete_tank(Project(ndm=2, ndf=3), ConcreteTankSpec())


def test_concrete_modulus() -> None:
    assert concrete_modulus_mpa(25.0) == pytest.approx(23500.0)


def test_soil_and_ground_water_pressures_by_hand() -> None:
    spec = ConcreteTankSpec(backfill_height=3.0, groundwater_height=1.5)
    loads = ConcreteTankLoads(at_rest_coefficient=0.5, surcharge=10.0)
    # Above the water: K0 (γ (3 - z) + q).
    assert ground_pressures(spec, loads, 2.0) == pytest.approx((0.5 * (18.0 + 10.0), 0.0))
    # Below: K0 (γ 1.5 + (γsat - γw)(1.5 - z) + q) and γw (1.5 - z).
    soil, water = ground_pressures(spec, loads, 0.0)
    assert soil == pytest.approx(0.5 * (18.0 * 1.5 + (20.0 - 9.81) * 1.5 + 10.0))
    assert water == pytest.approx(9.81 * 1.5)
    # The surcharge acts down to the backfill line itself, nothing above it.
    assert ground_pressures(spec, loads, 3.0) == pytest.approx((0.5 * 10.0, 0.0))
    assert ground_pressures(spec, loads, 3.5) == (0.0, 0.0)


def test_a_buried_tank_gets_soil_ground_water_and_their_combinations() -> None:
    project = Project(ndm=3, ndf=6)
    spec = ConcreteTankSpec(mesh_size=1.0, backfill_height=3.0, groundwater_height=1.5)
    plan = plan_concrete_tank(project, spec, loads=ConcreteTankLoads(roof_live=0.0))
    model = plan.model
    assert spec.mesh_z() == [0.0, 0.75, 1.5, 2.25, 3.0, 3.5, 4.0]
    assert [c.name for c in model.cases] == ["DEAD", "WATER", "SOIL", "GROUND WATER"]
    names = [c.name for c in model.combinations]
    assert names[4:] == [
        "D + F + H (service)",
        "D + H (service)",
        "1.2(D + F) + 1.6H",
        "1.2(D + F) + 0.6H",
        "1.2D + 1.6H",
        "0.9D + 1.2F + 1.6H",
        "0.9D + 1.6H",
    ]
    factors = {c.name: sorted(t.factor for t in c.terms) for c in model.combinations}
    assert factors["0.9D + 1.2F + 1.6H"] == [0.9, 1.2, 1.6, 1.6]
    soil = _loads(model, "SOIL")
    # Only the wall shells below the backfill line: a pressure that stops at a
    # shared row of nodes would leak into the shell above through its pattern.
    walls = set(plan.tank.members["walls"])
    tops = {
        e.id: max(n.coords[2] for n in model.nodes if n.id in e.nodes)
        for e in model.elements
        if e.id in walls
    }
    wet = {e for e, top in tops.items() if top <= 3.0 + 1e-9}
    assert wet and wet != walls
    assert {load.element_id for load in soil} == wet
    water = _loads(model, "GROUND WATER")
    up = [load for load in water if load.direction == "Z"]
    assert len(up) == len(plan.tank.bottom)
    assert up[0].value == pytest.approx(9810.0 * (1.5 + 0.175))
    uplift = 9.81 * 1.675 * 12.3 * 8.3
    assert plan.summary.uplift == pytest.approx(uplift)
    assert plan.summary.flotation_ratio == pytest.approx(plan.summary.empty_weight / uplift)
    assert plan.summary.flotation_required == 1.25
    assert plan.summary.floats == (plan.summary.flotation_ratio < 1.25)
    assert "required 1.25" in model.notes[-1]
    strict = plan_concrete_tank(
        Project(ndm=3, ndf=6),
        spec,
        loads=ConcreteTankLoads(roof_live=0.0, flotation_safety_factor=5.0),
    )
    assert strict.summary.floats and "NOT ENOUGH" in strict.model.notes[-1]
    model.apply(project)
    project.validate_references()


@pytest.mark.parametrize(("backfill", "water"), [(5.0, 0.0), (2.0, 2.5), (-1.0, 0.0)])
def test_the_ground_must_fit_the_walls(backfill: float, water: float) -> None:
    spec = ConcreteTankSpec(backfill_height=backfill, groundwater_height=water)
    with pytest.raises(ConcreteTankError):
        spec.check()


def test_partial_fillings_of_the_cells() -> None:
    assert fill_patterns(ConcreteTankSpec()) == []
    assert [label for label, _ in fill_patterns(ConcreteTankSpec(cells_x=3))] == [
        "C1",
        "C2",
        "C3",
        "C2+C3",
        "C1+C3",
        "C1+C2",
    ]
    two_by_two = dict(fill_patterns(ConcreteTankSpec(cells_x=2, cells_y=2)))
    assert two_by_two["C1+C4"] == [0, 3] and two_by_two["C2+C3"] == [1, 2]
    assert len(two_by_two) == 10
    big = fill_patterns(ConcreteTankSpec(length=40.0, width=40.0, cells_x=4, cells_y=4))
    assert len(big) == 2


def test_the_earthquake_adds_its_cases_springs_and_combinations() -> None:
    from opensees_studio.core.tanks.concrete_seismic import SEISMIC_CASES, ConcreteTankSeismic

    project = Project(ndm=3, ndf=6)
    seismic = ConcreteTankSeismic(sds=1.0, sd1=0.6, importance=1.25)
    loads = ConcreteTankLoads(roof_live=0.0, seismic=seismic)
    plan = plan_concrete_tank(project, ConcreteTankSpec(mesh_size=1.0), loads=loads)
    model = plan.model
    assert [c.name for c in model.cases][-4:] == list(SEISMIC_CASES)
    # No held joint: the base shear goes into horizontal springs under the slab.
    assert all(not any(n.restraint) for n in model.nodes)
    directions = sorted({s.direction for s in model.area_springs})
    assert directions == ["X", "Y", "normal"] or directions == ["X", "Y", "Z"]
    combos = {c.name: c for c in model.combinations}
    assert combos["EQ X"].combination_type == "SRSS"
    assert [t.source for t in combos["EQ X"].terms][-1] == "combination"
    assert combos["EQ V"].terms[0].factor == pytest.approx(
        plan.summary.seismic.forces["X"].vertical_acceleration  # type: ignore[union-attr]
    )
    for name in ("1.2(D + F) + 1.0EX", "0.9D + 1.2F + 1.0EX", "1.2(D + F) + 1.0EY"):
        assert name in combos
    assert len({c.id for c in model.combinations}) == len(model.combinations)
    # Fixed or hinged base on grade: Ri 2.25, Rc 1.0 (Table 4.1.1b).
    assert (plan.summary.seismic.ri, plan.summary.seismic.rc) == (2.25, 1.0)  # type: ignore[union-attr]
    # The impulsive pressure loads only the walls across X, all below the water.
    impulsive = _loads(model, "EQ X IMPULSIVE")
    assert {load.direction for load in impulsive} == {"X"}
    model.apply(project)
    project.validate_references()


def test_backfill_adds_the_earth_of_chapter_8_side_by_side() -> None:
    from opensees_studio.core.tanks.concrete_seismic import (
        ConcreteTankSeismic,
        seismic_case_names,
    )

    project = Project(ndm=3, ndf=6)
    seismic = ConcreteTankSeismic(sds=1.0, sd1=0.6)
    spec = ConcreteTankSpec(mesh_size=1.0, backfill_height=2.0)
    plan = plan_concrete_tank(project, spec, loads=ConcreteTankLoads(seismic=seismic))
    model = plan.model
    names = seismic_case_names(True)
    assert [c.name for c in model.cases][-len(names) :] == names
    combos = {c.name: c for c in model.combinations}
    assert "EQ X" not in combos
    for name in ("EQ +X", "EQ -X (empty)", "1.2D + 1.0E-Y (empty) + 1.6H"):
        assert name in combos
    assert len(combos["EQ +X"].terms) == 4
    # The empty tank: no liquid in its combinations.
    water = {c.id for c in model.cases if c.name == "WATER"}
    assert not water & {t.ref_id for t in combos["0.9D + 1.0E+X (empty) + 1.6H"].terms}
    # +X: only the outer wall at the lower end of X, pushed along +X, below the ground.
    earth = _loads(model, "EQ +X EARTH")
    coords = {n.id: n.coords for n in model.nodes}
    elements = {e.id: e for e in model.elements}
    assert earth and {load.value for load in earth} == {1.0}
    for load in earth:
        nodes = elements[load.element_id].nodes
        assert {coords[n][0] for n in nodes} == {0.0}
        assert max(coords[n][2] for n in nodes) <= 2.0 + 1e-9
    model.apply(project)
    project.validate_references()


def test_partly_buried_ri_and_flexible_walls() -> None:
    from opensees_studio.core.tanks.concrete import ConcreteTankError
    from opensees_studio.core.tanks.concrete_seismic import ConcreteTankSeismic

    spec = ConcreteTankSpec(mesh_size=1.0, roof_thickness=0.0, backfill_height=1.75)
    seismic = ConcreteTankSeismic(interpolate_ri=True, flexible_walls=True)
    plan = plan_concrete_tank(Project(ndm=3, ndf=6), spec, loads=ConcreteTankLoads(seismic=seismic))
    summary = plan.summary.seismic
    assert summary is not None
    assert summary.ri == pytest.approx(2.25 + (3.25 - 2.25) * 1.75 / 3.5)
    assert summary.forces["X"].ti > 0.0
    with pytest.raises(ConcreteTankError, match="cantilever"):
        plan_concrete_tank(
            Project(ndm=3, ndf=6),
            ConcreteTankSpec(mesh_size=1.0),
            loads=ConcreteTankLoads(seismic=seismic),
        )


def test_without_an_earthquake_two_joints_are_held() -> None:
    plan = plan_concrete_tank(Project(ndm=3, ndf=6), ConcreteTankSpec(mesh_size=1.0))
    assert sum(1 for n in plan.model.nodes if any(n.restraint)) == 2


def test_buttresses_stand_at_the_partitions_and_the_spacing() -> None:
    spec = ConcreteTankSpec(
        length=12.0, width=8.0, cells_x=2, mesh_size=1.0, buttresses=True, slab_projection=0.5
    )
    assert spec.buttress_lines_x() == [6.0]
    assert spec.buttress_lines_y() == []
    spaced = ConcreteTankSpec(
        length=12.0, width=8.0, cells_x=2, mesh_size=1.0, buttresses=True, buttress_spacing=2.5
    )
    assert spaced.buttress_lines_x() == pytest.approx([2.0, 4.0, 6.0, 8.0, 10.0])
    assert spaced.buttress_lines_y() == pytest.approx([2.0, 4.0, 6.0])
    tank = build_concrete_tank(spec, {**_SECTIONS, "buttresses": 9})
    coords = {n.id: n.coords for n in tank.nodes}
    # Two buttresses (y = 0 and y = 8) at x = 6, 0.15 + 0.50 out, the walls' joints shared.
    fins = tank.members["buttresses"]
    assert len(fins) == 2 * 2 * (len(spec.mesh_z()) - 1)  # split at the outer face
    elements = {e.id: e for e in tank.elements}
    ys = {coords[n][1] for e in fins for n in elements[e].nodes}
    assert min(ys) == pytest.approx(-0.65) and max(ys) == pytest.approx(8.65)
    assert {coords[n][0] for e in fins for n in elements[e].nodes} == {6.0}
    wall_nodes = {n for e in tank.members["walls"] for n in elements[e].nodes}
    assert {n for e in fins for n in elements[e].nodes} & wall_nodes
    # The slab reaches 0.15 + 0.50 out on every side; the water stays inside.
    xs = [coords[n][0] for e in tank.bottom for n in elements[e].nodes]
    assert (min(xs), max(xs)) == pytest.approx((-0.65, 12.65))
    inside = {e for cell in tank.cell_bottom.values() for e in cell}
    assert len(inside) == 12 * 8
    with pytest.raises(ConcreteTankError, match="buttress spacing"):
        ConcreteTankSpec(buttresses=True).check()
    with pytest.raises(ConcreteTankError, match="thickness and a projection"):
        ConcreteTankSpec(cells_x=2, buttresses=True, buttress_projection=0.0).check()


def test_the_subgrade_modulus_from_qa() -> None:
    from opensees_studio.core.tanks.concrete import bowles_subgrade_modulus

    # Marcel's PTAR memoria: 40 x 3 x 147 kPa.
    assert bowles_subgrade_modulus(147.0) == pytest.approx(17_640.0)
    assert ConcreteTankLoads(allowable_bearing=100.0).vertical_modulus == 12_000.0
    assert ConcreteTankLoads(subgrade_modulus=9_000.0).vertical_modulus == 9_000.0
    plan = plan_concrete_tank(
        Project(ndm=3, ndf=6),
        ConcreteTankSpec(mesh_size=1.0),
        loads=ConcreteTankLoads(allowable_bearing=150.0, bearing_safety_factor=2.5),
    )
    assert {s.stiffness for s in plan.model.area_springs} == {15e6}  # N/m³
    assert "Bowles" in plan.model.notes[0]


def test_compression_only_springs_analyse_each_combination() -> None:
    from opensees_studio.core.tanks.concrete_seismic import ConcreteTankSeismic

    spec = ConcreteTankSpec(
        mesh_size=1.0, roof_thickness=0.0, backfill_height=4.0, groundwater_height=2.0
    )
    plan = plan_concrete_tank(
        Project(ndm=3, ndf=6), spec, loads=ConcreteTankLoads(compression_only=True)
    )
    model = plan.model
    assert {s.behaviour for s in model.area_springs} == {"compression"}
    names = {c.name for c in model.cases}
    assert "SOIL" not in names and "GROUND WATER" not in names
    assert {"DEAD", "WATER", "Comb: D + F (service)"} <= names
    cases = {c.id: c for c in model.cases}
    for combo in model.combinations:
        assert len(combo.terms) == 1 and cases[combo.terms[0].ref_id].algorithm == "Newton"
    # 0.9D + 1.6H: the factored uplift beats the factored weight; left out, named.
    assert "0.9D + 1.6H" not in {c.name for c in model.combinations}
    assert any("0.9D + 1.6H" in note for note in model.notes)
    with pytest.raises(ConcreteTankError, match="Compression-only"):
        plan_concrete_tank(
            Project(ndm=3, ndf=6),
            ConcreteTankSpec(mesh_size=1.0),
            loads=ConcreteTankLoads(compression_only=True, seismic=ConcreteTankSeismic()),
        )


def test_partitions_where_the_user_puts_them() -> None:
    assert partition_positions("3,1; 6.2  7,") == (3.1, 6.2, 7.0)
    assert partition_positions("  ") == ()
    with pytest.raises(ConcreteTankError, match="not a partition position"):
        partition_positions("3,1,2")
    spec = ConcreteTankSpec(
        length=9.3, width=6.25, cells_x=3, partitions_x=(2.3, 6.3), mesh_size=1.0
    )
    spec.check()
    assert spec.wall_lines_x() == [0.0, 2.3, 6.3, 9.3]
    assert {2.3, 6.3} <= set(spec.mesh_x())
    assert spec.cell_bounds(1) == (2.3, 6.3, 0.0, 6.25)
    tank = build_concrete_tank(spec, _SECTIONS)
    coords = {n.id: n.coords for n in tank.nodes}
    # The bottom of each cell lies between its own walls.
    for cell in range(3):
        x0, x1, _, _ = spec.cell_bounds(cell)
        for e in tank.cell_bottom[cell]:
            shell = next(s for s in tank.elements if s.id == e)
            assert all(x0 - 1e-9 <= coords[n][0] <= x1 + 1e-9 for n in shell.nodes)


def test_unequal_cells_take_the_pressure_of_their_own_length() -> None:
    from opensees_studio.core.tanks.concrete_seismic import ConcreteTankSeismic

    seismic = ConcreteTankSeismic(sds=1.0, sd1=0.6)
    loads = ConcreteTankLoads(roof_live=0.0, seismic=seismic)
    spec = ConcreteTankSpec(length=12.0, width=8.0, cells_x=2, partitions_x=(4.0,), mesh_size=1.0)
    plan = plan_concrete_tank(Project(ndm=3, ndf=6), spec, loads=loads)
    model = plan.model
    names = {p.name for p in model.joint_patterns}
    assert {"EQ X impulsive pressure", "EQ X impulsive pressure 2"} <= names
    # Along Y the cells are as long but not as wide: a pressure each as well.
    assert "EQ Y impulsive pressure 2" in names
    # The longer cell (8 m inside less the walls) is the one reported.
    forces = plan.summary.seismic.forces["X"]  # type: ignore[union-attr]
    inside = (8.0 - 0.275) * (8.0 - 0.30) * 3.5
    assert forces.liquid_weight == pytest.approx(loads.water_unit_weight * inside)
    # The partition at x = 4 takes the push of both cells, one pattern each.
    by_name = {p.id: p.name for p in model.joint_patterns}
    on_partition = [
        load
        for load in _loads(model, "EQ X IMPULSIVE")
        if load.joint_pattern_id is not None and load.element_id in plan_partitions(plan)
    ]
    assert {by_name[load.joint_pattern_id] for load in on_partition} == {
        "EQ X impulsive pressure",
        "EQ X impulsive pressure 2",
    }
    assert {load.value for load in on_partition} == {1.0}


def plan_partitions(plan):  # type: ignore[no-untyped-def]
    group = next(g for g in plan.model.groups if g.name == "Partition walls")
    return set(group.element_ids)


def test_roof_beams_within_each_cell() -> None:
    from opensees_studio.core.geometry.elements import ElasticBeamColumn
    from opensees_studio.core.tanks.roof_beams import roof_beam_lines

    spec = ConcreteTankSpec(
        length=12.0, width=8.0, cells_x=2, mesh_size=1.0, roof_beams="Y", roof_beam_spacing=2.5
    )
    # Two 6 m cells along X, each cut in three: beams at 2, 4, 8 and 10 m.
    assert roof_beam_lines(spec) == pytest.approx([2.0, 4.0, 8.0, 10.0])
    plan = plan_concrete_tank(Project(ndm=3, ndf=6), spec)
    beams = plan.tank.members["roof_beams"]
    assert len(beams) == 4 * 8
    elements = {e.id: e for e in plan.tank.elements}
    beam = elements[beams[0]]
    assert isinstance(beam, ElasticBeamColumn) and not beam.auto_mesh
    # The centroid 0.2 m below the slab's middle: (0.60 - 0.20) / 2.
    assert beam.insertion.offset_3 == pytest.approx(-0.2)
    section = next(s for s in plan.model.sections if s.id == beam.section_id)
    assert section.Iy == pytest.approx(0.3 * 0.6**3 / 12.0)
    # Weight of the stem only: γ (h - t) / h.
    assert section.unit_weight == pytest.approx(24_000.0 * 0.4 / 0.6, rel=1e-9)
    assert "Roof beams" in {g.name for g in plan.model.groups}
    assert plan.summary.shells == len(plan.tank.elements) - len(beams)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"roof_thickness": 0.0}, "roof slab"),
        ({"roof_beam_spacing": 0.0}, "width and a spacing"),
        ({"roof_beam_depth": 0.15}, "deeper than the roof slab"),
        ({"roof_beam_depth": 0.9}, "into the liquid"),
        ({"roof_beam_spacing": 20.0}, "spacing is wider"),
        ({"roof_beams": "Z"}, "along X or Y"),
    ],
)
def test_roof_beams_are_checked(changes: dict[str, object], message: str) -> None:
    base = {"roof_beams": "X", "roof_beam_spacing": 3.0, "mesh_size": 1.0}
    with pytest.raises(ConcreteTankError, match=message):
        ConcreteTankSpec(**{**base, **changes}).check()  # type: ignore[arg-type]


def test_roof_beams_take_their_own_inertia() -> None:
    from opensees_studio.core.loads import UniformElementLoad
    from opensees_studio.core.tanks.concrete_seismic import ConcreteTankSeismic

    seismic = ConcreteTankSeismic(sds=1.0, sd1=0.6)
    spec = ConcreteTankSpec(mesh_size=1.0, roof_beams="X", roof_beam_spacing=3.0)
    loads = ConcreteTankLoads(roof_live=0.0, seismic=seismic)
    plan = plan_concrete_tank(Project(ndm=3, ndf=6), spec, loads=loads)
    beams = set(plan.tank.members["roof_beams"])
    x = [
        load
        for load in _loads(plan.model, "EQ X IMPULSIVE")
        if isinstance(load, UniformElementLoad)
    ]
    y = [
        load
        for load in _loads(plan.model, "EQ Y IMPULSIVE")
        if isinstance(load, UniformElementLoad)
    ]
    assert {load.element_id for load in x} == beams == {load.element_id for load in y}
    # Ci = SDS = 1, Ri = 2.25: 24 kN/m³ x 0.3 x 0.4 m x I / 2.25 along the beam (X) ...
    w = 24_000.0 * 0.3 * 0.4 * seismic.importance / 2.25
    assert all(load.wx == pytest.approx(w) and load.wy == 0.0 for load in x)
    # ... and across it (local y is +Y for a beam along +X).
    assert all(load.wx == 0.0 and load.wy == pytest.approx(w) for load in y)


def test_partial_partitions_stand_in_the_liquid_of_their_cell() -> None:
    from opensees_studio.core.tanks.concrete_seismic import ConcreteTankSeismic
    from opensees_studio.core.tanks.partial_partitions import (
        PartialPartition,
        parse_partial_partitions,
    )

    parts = parse_partial_partitions("x=4: 0-5; y = 6,5 : 6-12;")
    assert parts == (PartialPartition("x", 4.0, 0.0, 5.0), PartialPartition("y", 6.5, 6.0, 12.0))
    spec = ConcreteTankSpec(length=12.0, width=8.0, mesh_size=1.0, partial_partitions=parts)
    assert spec.cells == 1 and {5.0, 6.5} <= set(spec.mesh_y())
    seismic = ConcreteTankSeismic(sds=1.0, sd1=0.6)
    loads = ConcreteTankLoads(roof_live=0.0, seismic=seismic)
    plan = plan_concrete_tank(Project(ndm=3, ndf=6), spec, loads=loads)
    partial = set(plan.tank.members["partitions"])
    nz = len(spec.mesh_z()) - 1
    assert len(partial) == (5 + 6) * nz
    assert "Partition walls" in {g.name for g in plan.model.groups}
    # No liquid on them: the water and the hydrodynamic pressure stay on the outer walls.
    assert not partial & {load.element_id for load in _loads(plan.model, "WATER")}
    impulsive = [
        load for load in _loads(plan.model, "EQ X IMPULSIVE") if load.element_id in partial
    ]
    # ... only their own inertia, uniform, along X.
    assert impulsive and all(getattr(load, "joint_pattern_id", None) is None for load in impulsive)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("x=4 0-5", "not a partial partition"),
        ("z=4: 0-5", "not a partial partition"),
        ("x=13: 0-5", "inside the tank"),
        ("x=4: 5-2", "smaller to a larger"),
        ("x=4: 0-9", "smaller to a larger"),
        ("x=6: 0-5", "full-length partition"),
        ("x=4: 0-5; x=4: 3-7", "overlap"),
    ],
)
def test_partial_partitions_are_checked(text: str, message: str) -> None:
    from opensees_studio.core.tanks.partial_partitions import parse_partial_partitions

    with pytest.raises(ConcreteTankError, match=message):
        ConcreteTankSpec(
            length=12.0,
            width=8.0,
            cells_x=2,
            mesh_size=1.0,
            partial_partitions=parse_partial_partitions(text),
        ).check()
