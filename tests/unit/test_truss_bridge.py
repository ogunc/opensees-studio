"""The through-truss bridge planner and the AASHTO LRFD 3.8 wind."""

from __future__ import annotations

import pytest

from opensees_studio.core import Project
from opensees_studio.core.analysis import InfluenceLineCase
from opensees_studio.core.bridges import aashto_lrfd as lrfd
from opensees_studio.core.bridges import aashto_wind as wind
from opensees_studio.core.bridges.truss import (
    BridgeError,
    BridgeLoads,
    BridgeWind,
    TrussBridgeSpec,
    plan_truss_bridge,
)
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.units import UnitSystem


def _project(units: UnitSystem = UnitSystem.SI_M_N) -> Project:
    project = Project(ndm=3, ndf=6)
    project.meta.units = units
    project.materials.extend(default_materials(1, units))
    return project


def _pattern_loads(model, name: str):  # type: ignore[no-untyped-def]
    pattern = next(p for p in model.patterns if p.name == name)
    return [
        load for pid, _kind, items in model.pattern_loads if pid == pattern.id for load in items
    ]


# ------------------------------------------------------------------ wind 3.8
@pytest.mark.parametrize(
    ("height_ft", "exposure", "kz"),
    [
        # Table C3.8.1.2.1-1, two decimals.
        (20.0, "B", 0.71),
        (33.0, "C", 1.00),
        (40.0, "B", 0.75),
        (100.0, "C", 1.27),
        (100.0, "D", 1.41),
        (300.0, "B", 1.30),
    ],
)
def test_exposure_coefficient_matches_table_c3_8_1_2_1_1(height_ft, exposure, kz):
    assert wind.exposure_coefficient(height_ft * lrfd.FOOT, exposure) == pytest.approx(
        kz, abs=0.005
    )


def test_design_pressure_of_the_fixed_speeds_matches_table_c3_8_1_2_1_2():
    # Strength V 0.0163 CD ksf, Service I 0.0125 CD ksf.
    strength_v = wind.design_pressure(wind.FIXED_SPEEDS["Strength V"]) / lrfd.KSF
    service_i = wind.design_pressure(wind.FIXED_SPEEDS["Service I"]) / lrfd.KSF
    assert strength_v == pytest.approx(0.0163, abs=1e-4)
    assert service_i == pytest.approx(0.0125, abs=1e-4)
    assert wind.design_pressure(45.0, 1.2, 1.0, 2.0) == pytest.approx(
        2.56e-6 * (45.0 / wind.MPH) ** 2 * 1.2 * 2.0 * lrfd.KSF
    )
    with pytest.raises(lrfd.AashtoError):
        wind.exposure_coefficient(10.0, "A")


# ------------------------------------------------------------------ geometry
@pytest.mark.parametrize(("truss_type", "panels"), [("pratt", 7), ("pratt", 8), ("warren", 5)])
def test_member_counts(truss_type, panels):
    spec = TrussBridgeSpec(truss_type=truss_type, panels=panels, stringers=3)
    plan = plan_truss_bridge(_project(), spec)
    members = plan.bridge.members
    n = panels
    tops = n if truss_type == "warren" else n - 1
    assert len(members["bottom_chords"]) == 2 * n
    assert len(members["top_chords"]) == 2 * (tops - 1)
    assert len(members["end_posts"]) == 4
    assert len(members["struts"]) == tops
    assert len(members["stringers"]) == 3 * n
    assert len(members["floor_beams"]) == (n + 1) * 4
    # Each X is two diagonals of two members, joined where they cross.
    assert len(members["bottom_bracing"]) == 4 * n
    assert len(members["top_bracing"]) == 4 * (tops - 1)
    if truss_type == "pratt":
        assert len(members["verticals"]) == 2 * (n - 1)
        # Both diagonals in the middle panel of an odd count.
        assert len(members["diagonals"]) == 2 * (n - 2 + (n % 2))
    else:
        assert not members["verticals"]
        assert len(members["diagonals"]) == 2 * (2 * n - 2)
    assert len(plan.model.groups) == sum(1 for v in members.values() if v)


def test_pratt_diagonals_slope_down_towards_mid_span():
    spec = TrussBridgeSpec(panels=8)
    plan = plan_truss_bridge(_project(), spec)
    coords = {n.id: n.coords for n in plan.bridge.nodes}
    elements = {e.id: e for e in plan.bridge.elements}
    for element_id in plan.bridge.members["diagonals"]:
        top, bottom = (coords[n] for n in elements[element_id].nodes)
        assert top[2] == pytest.approx(spec.depth) and bottom[2] == 0.0
        # The bottom end is nearer mid-span than the top end.
        assert abs(bottom[0] - spec.span / 2.0) < abs(top[0] - spec.span / 2.0)


def test_bearings_releases_and_portals():
    spec = TrussBridgeSpec(panels=6)
    plan = plan_truss_bridge(_project(), spec)
    bridge = plan.bridge
    restraints = {n.id: n.restraint for n in bridge.nodes if any(n.restraint)}
    assert sorted(restraints) == sorted(
        [bridge.bottom[0][0], bridge.bottom[1][0], bridge.bottom[0][-1], bridge.bottom[1][-1]]
    )
    assert restraints[bridge.bottom[0][0]][:3] == (True, True, True)
    assert restraints[bridge.bottom[0][-1]][:3] == (False, True, True)
    assert restraints[bridge.bottom[1][-1]][:3] == (False, False, True)
    elements = {e.id: e for e in bridge.elements}

    def pinned(element_id: int) -> bool:
        releases = elements[element_id].releases
        return bool(releases.i.released or releases.j.released)

    struts = bridge.members["struts"]
    assert not pinned(struts[0]) and not pinned(struts[-1])
    assert all(pinned(e) for e in struts[1:-1])
    for group in ("top_chords", "bottom_chords", "end_posts"):
        assert not any(pinned(e) for e in bridge.members[group])
    assert all(not e.auto_mesh for e in bridge.elements)


def test_stringers_are_equally_spaced_over_the_roadway():
    spec = TrussBridgeSpec(roadway=8.0, stringers=4)
    assert spec.stringer_offsets() == pytest.approx([-3.0, -1.0, 1.0, 3.0])


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"panels": 2}, "3 panels"),
        ({"roadway": 10.0}, "fit"),
        ({"stringers": 1}, "2 lines"),
        ({"truss_type": "howe"}, "Unknown"),
        ({"depth": 0.0}, "positive"),
    ],
)
def test_bad_geometry_is_refused(changes, message):
    with pytest.raises(BridgeError, match=message):
        plan_truss_bridge(_project(), TrussBridgeSpec(**changes))


def test_a_2d_project_is_refused():
    with pytest.raises(BridgeError, match="3D"):
        plan_truss_bridge(Project(ndm=2, ndf=3), TrussBridgeSpec())


def test_design_lanes_of_the_roadway():
    plan = plan_truss_bridge(_project(), TrussBridgeSpec(roadway=7.4))
    assert (plan.summary.lanes, plan.summary.multiple_presence) == (2, 1.0)
    plan = plan_truss_bridge(_project(), TrussBridgeSpec(width=12.0, roadway=11.0))
    assert (plan.summary.lanes, plan.summary.multiple_presence) == (3, 0.85)


# --------------------------------------------------------------------- loads
def test_deck_loads_on_the_stringers():
    spec = TrussBridgeSpec(width=9.0, roadway=7.4, stringers=4)
    loads = BridgeLoads(slab_thickness=0.2, wearing_thickness=0.05, barrier_weight=5.0)
    plan = plan_truss_bridge(_project(), spec, loads=loads)
    slab = 0.145 * lrfd.KIP / lrfd.FOOT**3 * 0.2 * 9.0  # N/m
    assert plan.summary.dc_deck == pytest.approx(slab / 1000.0 + 10.0)
    dead = _pattern_loads(plan.model, "DEAD")
    stringers = set(plan.bridge.members["stringers"])
    on_stringers = [load for load in dead if load.element_id in stringers]
    assert len(on_stringers) == len(stringers)
    # A stringer along X: local z is up, so the load is -wz.
    assert on_stringers[0].wz == pytest.approx(-slab / 4.0)
    assert on_stringers[0].wy == 0.0
    chords = [load for load in dead if load.element_id not in stringers]
    assert len(chords) == len(plan.bridge.members["bottom_chords"])
    assert chords[0].wz == pytest.approx(-5000.0)
    dw = _pattern_loads(plan.model, "DW")
    surfacing = 0.140 * lrfd.KIP / lrfd.FOOT**3 * 0.05 * 7.4
    assert sum(load.wz for load in dw) == pytest.approx(-surfacing / 4.0 * len(stringers))


def test_deck_loads_follow_the_project_units():
    si = plan_truss_bridge(_project(), TrussBridgeSpec(), loads=BridgeLoads())
    spec_mm = TrussBridgeSpec(
        span=60000.0, depth=7500.0, width=9000.0, roadway=7400.0, origin=(0.0, 0.0, 0.0)
    )
    mm = plan_truss_bridge(_project(UnitSystem.SI_MM_N), spec_mm, loads=BridgeLoads())
    w_si = _pattern_loads(si.model, "DW")[0].wz
    w_mm = _pattern_loads(mm.model, "DW")[0].wz
    assert w_mm == pytest.approx(w_si / 1000.0)


def test_wind_across_the_bridge():
    spec = TrussBridgeSpec(span=60.0, panels=6, depth=7.5, width=9.0)
    site = BridgeWind(speed=45.0, exposure="C", elevation=10.0)
    plan = plan_truss_bridge(_project(), spec, loads=BridgeLoads(wind=site))
    summary = plan.summary
    assert summary.kz == pytest.approx(wind.exposure_coefficient(17.5, "C"))
    assert summary.pressure == pytest.approx(wind.design_pressure(45.0, summary.kz))
    assert summary.wind_uplift == pytest.approx(0.020 * lrfd.KSF * 9.0 * 60.0 / 1000.0)
    plus = _pattern_loads(plan.model, "WS +Y")
    minus = _pattern_loads(plan.model, "WS -Y")
    assert sum(load.forces[1] for load in plus) == pytest.approx(summary.wind_shear * 1000.0)
    assert sum(load.forces[1] for load in minus) == pytest.approx(-summary.wind_shear * 1000.0)
    assert sum(load.forces[2] for load in plus) == pytest.approx(summary.wind_uplift * 1000.0)
    # The windward truss (y < 0 for +Y) takes 3/4 of the uplift.
    windward = set(plan.bridge.bottom[0])
    lift = sum(load.forces[2] for load in plus if load.node_id in windward)
    assert lift == pytest.approx(0.75 * summary.wind_uplift * 1000.0)
    # Windward members see CD 2.0, leeward 1.0: twice the force.
    truss_load = {
        t: sum(
            load.forces[1]
            for load in plus
            if load.node_id in {n.id for n in plan.bridge.nodes if (n.coords[1] < 0) == (t == 0)}
        )
        for t in (0, 1)
    }
    assert truss_load[0] > 2.0 * truss_load[1]


def test_cases_and_combinations():
    plan = plan_truss_bridge(
        _project(), TrussBridgeSpec(stringers=3), loads=BridgeLoads(wind=BridgeWind(speed=40.0))
    )
    names = [c.name for c in plan.model.cases]
    assert names[:4] == ["DEAD", "DW", "WS +Y", "WS -Y"]
    lines = [c for c in plan.model.cases if isinstance(c, InfluenceLineCase)]
    assert [c.name for c in lines] == [f"Influence stringer {i}" for i in (1, 2, 3)]
    assert lines[0].path == plan.bridge.stringer_lines[0]
    assert lines[0].load == -1.0
    combos = {c.name: c for c in plan.model.combinations}
    case_id = {c.name: c.id for c in plan.model.cases}
    strength_i = {t.ref_id: t.factor for t in combos["Strength I (DC, DW)"].terms}
    assert strength_i == {case_id["DEAD"]: 1.25, case_id["DW"]: 1.50}
    low = {t.ref_id: t.factor for t in combos["Strength III WS -Y min"].terms}
    assert low == {case_id["DEAD"]: 0.90, case_id["DW"]: 0.65, case_id["WS -Y"]: 1.0}
    service = {t.ref_id: t.factor for t in combos["Service I (DC, DW)"].terms}
    assert service == {case_id["DEAD"]: 1.0, case_id["DW"]: 1.0}
    envelope = combos["AASHTO strength envelope"]
    assert envelope.combination_type == "Envelope"
    assert len(envelope.terms) == 5


def test_plan_applies_cleanly():
    project = _project()
    plan = plan_truss_bridge(project, TrussBridgeSpec(), loads=BridgeLoads(wind=BridgeWind(45.0)))
    plan.model.apply(project)
    project.validate_references()
    assert project.meta.workspace == "bridge"


def test_geometry_advice_follows_aashto_and_the_handbook():
    from opensees_studio.core.bridges.truss import geometry_advice

    assert geometry_advice(TrussBridgeSpec()) == []  # 60 m, 7.5 m deep, 45°
    shallow = TrussBridgeSpec(span=80.0, panels=8, depth=5.0)
    texts = [template for template, _values in geometry_advice(shallow)]
    assert any("17.5 ft" in t for t in texts)  # 5 m < 5.334 m
    assert any("0.100 L" in t for t in texts)  # 5 m < 8 m
    assert any("40° to 60°" in t for t in texts)  # atan(5/10) = 26.6°
    plan = plan_truss_bridge(_project(), shallow)
    assert len(plan.summary.advice) == 3
    assert all(a in plan.model.notes for a in plan.summary.advice)
    # Warren diagonals rise over half a panel.
    assert geometry_advice(TrussBridgeSpec(truss_type="warren", panels=8, depth=7.5)) == [
        (
            "The diagonals slope {slope}°, outside the 40° to 60° the Steel Bridge "
            "Design Handbook recommends.",
            {"slope": "63.435"},
        )
    ]
