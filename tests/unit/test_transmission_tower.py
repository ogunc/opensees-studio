"""Transmission tower planner: body, cross-arms, wire loads and the wind on the steel."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core import Project
from opensees_studio.core.lattice_tower import Bracing, LatticeTowerSpec, Panel
from opensees_studio.core.loads import NodalLoad
from opensees_studio.core.towers import mop74
from opensees_studio.core.towers.check import group_role
from opensees_studio.core.towers.plan import TowerError
from opensees_studio.core.towers.transmission import (
    ASCE7_RIGID_G,
    ASCE7_TOWER_KD,
    ENVELOPE,
    CrossArm,
    LoadHypothesis,
    StructureWind,
    TransmissionLoads,
    WireLoad,
    plan_transmission_tower,
)
from opensees_studio.core.wind import asce7_kz, rnc07_design_speed
from opensees_studio.core.wind_open_asce import asce7_tower_cf

SPEC = LatticeTowerSpec(
    legs=4,
    base_width=4.0,
    top_width=1.5,
    taper_height=12.0,
    panels=tuple(Panel(h, Bracing.X) for h in (4.0, 4.0, 4.0, 3.0, 3.0)),
)
ARMS = (CrossArm(3, 3.0, panels=2), CrossArm(4, 1.5, panels=1, sides="+y", name="G"))


def _loads(**wind: object) -> TransmissionLoads:
    wires = (
        WireLoad("C1 +Y", vertical=12.0, transverse=6.0),
        WireLoad("C1 -Y", vertical=12.0, transverse=6.0, longitudinal=-4.0),
        WireLoad("G +Y", vertical=2.0),
    )
    return TransmissionLoads(
        hypotheses=(
            LoadHypothesis("H1", wires, wind_azimuth=0.0, dead_factor=1.2),
            LoadHypothesis("H2", wires[:1], wind_azimuth=90.0, wind_factor=0.6),
            LoadHypothesis("H3", (), wind_azimuth=None, dead_factor=0.9),
        ),
        wind=StructureWind(**wind) if wind else StructureWind(speed=40.0),  # type: ignore[arg-type]
    )


def test_arms_reach_out_along_y_from_the_face() -> None:
    project = Project()
    plan = plan_transmission_tower(project, SPEC, ARMS)
    assert set(plan.attachments) == {"C1 +Y", "C1 -Y", "G +Y"}
    coords = {n.id: n.coords for n in plan.model.nodes}
    levels = SPEC.levels()
    half = SPEC.width_at(levels[3]) / 2.0
    assert coords[plan.attachments["C1 +Y"]] == pytest.approx((0.0, half + 3.0, levels[3]))
    assert coords[plan.attachments["C1 -Y"]] == pytest.approx((0.0, -half - 3.0, levels[3]))
    assert coords[plan.attachments["G +Y"]][1] == pytest.approx(SPEC.top_width / 2 + 1.5)
    # Two panels: 4 chords of 2 members, a strut across the bottom and the top and a
    # vertical in each side face at the station, and 2 side and 1 bottom diagonal in the
    # inner panel (the one at the tip is a pyramid of chords). One panel: 4 chords.
    per_two_panel_arm = 8 + 2 + 2 + 3
    per_one_panel_arm = 4
    chords = len(plan.arm_members["arm_chords"])
    braces = len(plan.arm_members["arm_braces"])
    assert chords + braces == 2 * per_two_panel_arm + per_one_panel_arm
    assert chords == 2 * 8 + 4
    names = [g.name for g in plan.model.groups]
    assert any(n.startswith("Crossarm chords") for n in names)
    assert all(group_role(n) is not None for n in names)


def test_wire_loads_and_combinations() -> None:
    project = Project()
    plan = plan_transmission_tower(project, SPEC, ARMS, loads=_loads())
    cases = {c.name: c for c in plan.model.cases}
    assert {"DEAD", "WIND 0°", "WIND 90°", "WIRES H1", "WIRES H2", "WIRES H3"} <= set(cases)
    patterns = {p.name: p.id for p in plan.model.patterns}
    loads = {pid: items for pid, kind, items in plan.model.pattern_loads if kind == "nodal_loads"}
    wires = {load.node_id: load.forces for load in loads[patterns["WIRES H1"]]}
    assert wires[plan.attachments["C1 -Y"]][:3] == pytest.approx((-4.0e3, 6.0e3, -12.0e3))
    assert wires[plan.attachments["G +Y"]][:3] == pytest.approx((0.0, 0.0, -2.0e3))
    combos = {c.name: c for c in plan.model.combinations}
    assert set(combos) == {"H1", "H2", "H3", "ASCE 10 envelope"}
    h1 = {t.ref_id: t.factor for t in combos["H1"].terms}
    assert h1 == {cases["DEAD"].id: 1.2, cases["WIND 0°"].id: 1.0, cases["WIRES H1"].id: 1.0}
    h2 = {t.ref_id: t.factor for t in combos["H2"].terms}
    assert h2[cases["WIND 90°"].id] == 0.6
    h3 = {t.ref_id: t.factor for t in combos["H3"].terms}
    assert h3 == {cases["DEAD"].id: 0.9, cases["WIRES H3"].id: 1.0}
    # The wind of each direction blows along it, and its loads add up to its records.
    for name, (ux, uy) in (("WIND 0°", (0.0, 1.0)), ("WIND 90°", (1.0, 0.0))):
        items: list[NodalLoad] = loads[patterns[name]]
        fx = sum(i.forces[0] for i in items)
        fy = sum(i.forces[1] for i in items)
        total = sum(r.force for r in plan.wind[name])
        assert fx == pytest.approx(ux * total, rel=1e-9, abs=1e-6)
        assert fy == pytest.approx(uy * total, rel=1e-9, abs=1e-6)


def test_asce7_panel_wind_by_hand() -> None:
    project = Project()
    plan = plan_transmission_tower(project, SPEC, ARMS, loads=_loads())
    record = plan.wind["WIND 0°"][0]
    assert record.z == pytest.approx(2.0)
    assert record.pressure == pytest.approx(0.613 * asce7_kz(2.0, "C") * 40.0**2)
    cf = asce7_tower_cf(record.solidity, faces=4)
    assert record.coefficient == pytest.approx(ASCE7_TOWER_KD * ASCE7_RIGID_G * cf)
    gross = 4.0 * (4.0 + SPEC.width_at(4.0)) / 2.0
    assert record.solidity == pytest.approx(record.area / gross)
    assert record.force == pytest.approx(record.pressure * record.coefficient * record.area)
    arms = [r for r in plan.wind["WIND 0°"] if r.panel < 0]
    assert len(arms) == 3 and all(r.force > 0.0 for r in arms)


def test_a_diagonal_wind_takes_note_4() -> None:
    loads = TransmissionLoads(
        (LoadHypothesis("D", (), wind_azimuth=45.0),), StructureWind(speed=40)
    )
    plan = plan_transmission_tower(Project(), SPEC, (), loads=loads)
    record = plan.wind["WIND 45°"][0]
    cf = asce7_tower_cf(record.solidity, faces=4, diagonal=True)
    assert record.coefficient == pytest.approx(ASCE7_TOWER_KD * ASCE7_RIGID_G * cf)


def test_mop74_panel_wind_by_hand() -> None:
    plan = plan_transmission_tower(Project(), SPEC, ARMS, loads=_loads(code="MOP 74", speed=40.0))
    record = plan.wind["WIND 0°"][1]
    assert record.code == "MOP 74"
    assert record.pressure == pytest.approx(0.613 * mop74.kz(record.z, "C") * 40.0**2)
    gt = mop74.gust_structure(18.0, "C")
    assert record.coefficient == pytest.approx(gt * mop74.lattice_cf(record.solidity))
    diagonal = plan_transmission_tower(
        Project(),
        SPEC,
        (),
        loads=TransmissionLoads(
            (LoadHypothesis("D", (), wind_azimuth=45.0),), StructureWind("MOP 74", 40.0)
        ),
    ).wind["WIND 45°"][1]
    assert diagonal.coefficient == pytest.approx(1.2 * record.coefficient)


def test_the_envelope_takes_the_larger_code_per_panel() -> None:
    both = plan_transmission_tower(Project(), SPEC, ARMS, loads=_loads(code=ENVELOPE, speed=40.0))
    asce = plan_transmission_tower(Project(), SPEC, ARMS, loads=_loads(speed=40.0))
    mop = plan_transmission_tower(Project(), SPEC, ARMS, loads=_loads(code="MOP 74", speed=40.0))
    for name in both.wind:
        for e, a, m in zip(both.wind[name], asce.wind[name], mop.wind[name], strict=True):
            assert e.force == pytest.approx(max(a.force, m.force))
            assert e.code == (a.code if a.force > m.force else m.code)
    # Same V: MOP 74's Gt beats ASCE 7-22's Kd G on this tower.
    assert {r.code for r in both.wind["WIND 0°"]} == {"MOP 74"}


def test_rnc07_lattice_wind() -> None:
    plan = plan_transmission_tower(
        Project(), SPEC, ARMS, loads=_loads(code="RNC-07", speed=36.0, roughness="R2")
    )
    record = plan.wind["WIND 0°"][-1]
    vd = rnc07_design_speed(36.0, record.z, "R2", "T3")
    assert record.pressure == pytest.approx(0.0479 * vd**2 * 9.80665)
    shield = min(1.0, max(0.0, 1.0 - 1.7 * (record.solidity - 0.01)))
    assert record.coefficient == pytest.approx(2.0 * (1.0 + shield))


def test_refusals() -> None:
    project = Project()
    with pytest.raises(TowerError, match="attachment"):
        plan_transmission_tower(
            project,
            SPEC,
            ARMS,
            loads=TransmissionLoads((LoadHypothesis("X", (WireLoad("C9 +Y", 1.0),)),)),
        )
    with pytest.raises(TowerError, match="level"):
        plan_transmission_tower(project, SPEC, (CrossArm(5, 2.0),))
    with pytest.raises(TowerError, match="45"):
        plan_transmission_tower(
            project,
            SPEC,
            (),
            loads=TransmissionLoads((LoadHypothesis("X", (), 30.0),), StructureWind(speed=30)),
        )
    with pytest.raises(TowerError, match="name of its own"):
        plan_transmission_tower(
            project,
            SPEC,
            (),
            loads=TransmissionLoads((LoadHypothesis("X"), LoadHypothesis("X"))),
        )
    triangle = LatticeTowerSpec(3, 2.0, 2.0, 0.0, (Panel(3.0),))
    with pytest.raises(TowerError, match="square"):
        plan_transmission_tower(project, triangle, ())


def test_the_project_is_untouched_and_ids_follow_on() -> None:
    project = Project()
    plan = plan_transmission_tower(project, SPEC, ARMS, loads=_loads())
    assert not project.nodes and not project.elements and not project.analyses
    ids = [e.id for e in plan.model.elements]
    assert ids == list(range(1, len(ids) + 1))
    node_ids = [n.id for n in plan.model.nodes]
    assert len(set(node_ids)) == len(node_ids)
    assert math.isclose(max(node_ids), len(node_ids))
