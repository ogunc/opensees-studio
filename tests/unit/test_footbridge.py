"""The pedestrian pony truss planner (core.bridges.footbridge), against the Guide's example."""

from __future__ import annotations

import pytest

from opensees_studio.core import Project
from opensees_studio.core.bridges import pedestrian as ped
from opensees_studio.core.bridges.aashto_lrfd import FOOT, KIP
from opensees_studio.core.bridges.footbridge import (
    FootbridgeLoads,
    FootbridgeWind,
    footbridge_spec,
    plan_footbridge,
)
from opensees_studio.core.bridges.truss import BridgeError, TrussBridgeSpec
from opensees_studio.core.default_materials import default_materials

PLF = KIP / 1000.0 / FOOT


def _project() -> Project:
    project = Project(ndm=3, ndf=6)
    project.materials.extend(default_materials(1, project.meta.units))
    return project


def test_the_pony_truss_of_the_example() -> None:
    spec = footbridge_spec()
    assert spec.span == pytest.approx(72.0 * FOOT)
    assert spec.depth == pytest.approx(5.0 * FOOT)
    plan = plan_footbridge(_project(), spec)
    members = plan.bridge.members
    assert not members["top_bracing"] and not members["struts"]
    # Per truss: 12 + 12 chords, 2 vertical end posts, 11 verticals, 12 diagonals.
    left = set(plan.bridge.truss_members[0])
    count = {g: len(left & set(m)) for g, m in members.items()}
    assert count["top_chords"] == 12 and count["bottom_chords"] == 12
    assert count["end_posts"] == 2 and count["verticals"] == 11 and count["diagonals"] == 12
    elements = {e.id: e for e in plan.bridge.elements}
    # U-frames: verticals and floor beams are not released.
    for kind in ("verticals", "floor_beams"):
        assert all(not elements[e].releases.i.released for e in members[kind])
    assert plan.summary.vehicle == "H5"
    names = [g.name for g in plan.model.groups]
    assert any(n.startswith("Verticals") for n in names)
    assert any(n.startswith("Floor beams") for n in names)


def test_loads_cases_and_the_wind_of_the_example() -> None:
    project = _project()
    wind = FootbridgeWind(speed=100.0 * ped.MPH, importance=1.0)
    plan = plan_footbridge(project, footbridge_spec(), loads=FootbridgeLoads(wind=wind))
    names = [c.name for c in plan.model.cases]
    assert names[:4] == ["DEAD", "PL", "WS +Y", "WS -Y"]
    assert sum(n.startswith("Influence stringer") for n in names) == 3
    summary = plan.summary
    assert summary.pressure / ped.PSF == pytest.approx(58.4, abs=0.05)
    # 90 psf on a 10 ft deck: 900 plf for the bridge.
    assert summary.pl * 1000.0 / PLF == pytest.approx(900.0)
    # 0.020 ksf x 10 ft = 200 plf of uplift.
    length = 72.0 * FOOT
    assert summary.wind_uplift * 1000.0 / length / PLF == pytest.approx(200.0)
    # About the example's 169 plf across (its verticals are 4.75 ft clear, ours 5 ft).
    assert summary.wind_shear * 1000.0 / length / PLF == pytest.approx(169.0, rel=0.03)
    # The uplift goes 147.6 plf to the windward truss, 52.4 to the leeward one.
    ws = next(c for c in plan.model.cases if c.name == "WS +Y")
    loads = next(items for pid, kind, items in plan.model.pattern_loads if pid == ws.pattern_ids[0])
    by_node = {load.node_id: load.forces[2] for load in loads}
    windward = sum(by_node[n] for n in plan.bridge.bottom[0])
    leeward = sum(by_node[n] for n in plan.bridge.bottom[1])
    assert windward / length / PLF == pytest.approx(147.6, abs=0.1)
    assert leeward / length / PLF == pytest.approx(52.4, abs=0.1)
    combos = {c.name: c for c in plan.model.combinations}
    factors = {t.factor for t in combos["Strength III WS +Y max"].terms}
    assert factors == {1.25, 1.40}
    assert {t.factor for t in combos["Service I WS -Y"].terms} == {1.0, 0.30}
    assert {t.factor for t in combos["Strength I"].terms} == {1.25, 1.75}


def test_only_a_half_through_pratt_with_vertical_ends() -> None:
    with pytest.raises(BridgeError):
        plan_footbridge(_project(), TrussBridgeSpec())
    with pytest.raises(BridgeError):
        TrussBridgeSpec(truss_type="warren", half_through=True).check()


def test_the_tubes_turn_across_as_in_the_example() -> None:
    # The Guide's example: the wider side of every truss tube across the bridge.
    plan = plan_footbridge(_project(), footbridge_spec())
    truss = set(plan.bridge.truss_members[0]) | set(plan.bridge.truss_members[1])
    elements = {e.id: e for e in plan.bridge.elements}
    assert all(elements[e].local_axis_angle == 90.0 for e in truss)
    floor = plan.bridge.members["floor_beams"]
    assert all(not elements[e].local_axis_angle for e in floor)
    flat = plan_footbridge(_project(), footbridge_spec(tubes="in_plane"))
    assert all(not e.local_axis_angle for e in flat.bridge.elements)
    with pytest.raises(BridgeError):
        footbridge_spec(tubes="sideways").check()


def test_the_wind_sees_the_face_in_the_truss_plane() -> None:
    # HSS6x3 chords: 3 in across, 6 in when their depth stands in the truss plane.
    wind = FootbridgeLoads(wind=FootbridgeWind(speed=100.0 * ped.MPH))
    across = plan_footbridge(_project(), footbridge_spec(), loads=wind).summary
    flat = plan_footbridge(_project(), footbridge_spec(tubes="in_plane"), loads=wind).summary
    assert flat.wind_shear > 1.5 * across.wind_shear
