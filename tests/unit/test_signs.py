"""Signs: the frame, the wind cases and the loads the plan puts on the rails and posts."""

from __future__ import annotations

import math

import numpy as np
import pytest

from opensees_studio.core import Project
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.signs import (
    SignError,
    SignLoads,
    SignSpec,
    SignWind,
    build_sign,
    plan_sign,
    sign_wind_cases,
)
from opensees_studio.core.units import UnitSystem
from opensees_studio.core.wind import asce7_velocity_pressure, rnc07_design_speed, rnc07_pressure
from opensees_studio.core.wind_open import rnc07_sign_normal_cp
from opensees_studio.core.wind_open_asce import asce7_solid_sign_cf

SECTIONS = {"post": 1, "rail": 2, "stud": 3}


def test_a_two_post_sign() -> None:
    spec = SignSpec(
        panel_width=6.0,
        panel_height=3.0,
        clearance=4.0,
        posts=2,
        post_spacing=3.0,
        rails=4,
        studs=1,
    )
    sign = build_sign(spec, SECTIONS)
    assert len(sign.base_nodes) == 2
    assert all(n.restraint == (True,) * 6 for n in sign.nodes if n.id in sign.base_nodes)
    # posts: base to each rail
    assert len(sign.members["post"]) == 2 * 4
    # rail stations: edges -3, 3, posts -1.5, 1.5, stud 0 -> 4 segments per rail
    assert len(sign.members["rail"]) == 4 * 4
    # studs at both edges and the middle, 3 segments each
    assert len(sign.members["stud"]) == 3 * 3
    tops = [n.coords[2] for n in sign.nodes]
    assert max(tops) == pytest.approx(7.0)


def test_a_flag_sign_reaches_its_post() -> None:
    spec = SignSpec(panel_width=2.0, panel_height=1.0, clearance=3.0, panel_offset=2.0, rails=2)
    sign = build_sign(spec, SECTIONS)
    xs = sorted({n.coords[0] for n in sign.nodes})
    assert xs == pytest.approx([0.0, 1.0, 3.0])


@pytest.mark.parametrize(
    "kwargs",
    [
        {"panel_width": 0.0, "panel_height": 1.0, "clearance": 1.0},
        {"panel_width": 2.0, "panel_height": 1.0, "clearance": -1.0},
        {"panel_width": 2.0, "panel_height": 1.0, "clearance": 1.0, "posts": 3},
        {
            "panel_width": 2.0,
            "panel_height": 1.0,
            "clearance": 1.0,
            "posts": 2,
            "post_spacing": 3.0,
        },
        {"panel_width": 2.0, "panel_height": 1.0, "clearance": 1.0, "rails": 1},
    ],
)
def test_bad_signs_are_refused(kwargs: dict) -> None:
    with pytest.raises(SignError):
        SignSpec(**kwargs)


def _resultant(plan, pattern_name: str) -> tuple[np.ndarray, float]:  # type: ignore[no-untyped-def]
    """Global force of one pattern's loads, and its moment about the vertical axis at x = 0."""
    model = plan.model
    nodes = {n.id: n for n in model.nodes}
    elements = {e.id: e for e in model.elements}
    pattern = next(p for p in model.patterns if p.name == pattern_name)
    force = np.zeros(3)
    torsion = 0.0
    for pattern_id, _list, items in model.pattern_loads:
        if pattern_id != pattern.id:
            continue
        for load in items:
            ci, cj = (np.asarray(nodes[n].coords) for n in elements[load.element_id].nodes)
            axes = frame_local_axes(3, ci, cj)
            if hasattr(load, "x_start"):
                a, b, start, end = load.x_start, load.x_end, load.start(), load.end()
            else:
                a, b = 0.0, 1.0
                start = end = (load.wx, load.wy, load.wz)
            wa = sum(c * ax for c, ax in zip(start, axes, strict=True))
            wb = sum(c * ax for c, ax in zip(end, axes, strict=True))
            xa, xb = ci + (cj - ci) * a, ci + (cj - ci) * b
            length = float(np.linalg.norm(xb - xa))
            force += (wa + wb) / 2.0 * length
            # ∫ w_y x ds for w and x linear along the piece
            torsion += length * (wa[1] * (2 * xa[0] + xb[0]) + wb[1] * (xa[0] + 2 * xb[0])) / 6.0
    return force, torsion


def test_asce_case_a_and_the_panel_weight() -> None:
    spec = SignSpec(
        panel_width=6.0,
        panel_height=3.0,
        clearance=4.0,
        posts=2,
        post_spacing=3.0,
        rails=4,
        studs=1,
    )
    wind = SignWind(speed=50.0)
    plan = plan_sign(Project(), spec, loads=SignLoads(panel_dead=0.25, wind=wind))
    qh = asce7_velocity_pressure(7.0, 50.0, "C", kd=1.0)
    cf = asce7_solid_sign_cf(6.0, 3.0, 7.0)
    expected = qh * 0.85 * 0.85 * cf * 18.0
    force, torsion = _resultant(plan, "Wind A +Y")
    assert force == pytest.approx([0.0, expected, 0.0], abs=1e-6 * expected)
    assert torsion == pytest.approx(0.0, abs=1e-6 * expected)
    minus, _ = _resultant(plan, "Wind A -Y")
    assert minus[1] == pytest.approx(-expected)
    dead, _ = _resultant(plan, "DEAD")
    assert dead == pytest.approx([0.0, 0.0, -250.0 * 18.0])


def test_asce_case_b_moves_the_force_0_2b() -> None:
    spec = SignSpec(panel_width=3.0, panel_height=2.0, clearance=3.0, rails=3)
    plan = plan_sign(Project(), spec, loads=SignLoads(panel_dead=0.0, wind=SignWind(speed=45.0)))
    force, torsion = _resultant(plan, "Wind B left +Y")
    a_force, _ = _resultant(plan, "Wind A +Y")
    assert force[1] == pytest.approx(a_force[1])
    # the resultant sits 0.2 B toward the left (windward) edge
    assert torsion / force[1] == pytest.approx(-0.2 * 3.0)
    _, right = _resultant(plan, "Wind B right +Y")
    assert right / force[1] == pytest.approx(0.2 * 3.0)
    assert not any(c.name.startswith("Wind C") for c in plan.model.cases)


def test_asce_case_c_regions() -> None:
    spec = SignSpec(
        panel_width=10.0, panel_height=2.0, clearance=4.0, posts=2, post_spacing=6.0, rails=3
    )
    cases = sign_wind_cases(spec, SignWind(speed=50.0), UnitSystem.SI_M_N)
    names = [c.name for c in cases]
    assert "Wind C from left +Y" in names and "Wind B left +Y" not in names
    left = next(c for c in cases if c.name == "Wind C from left +Y")
    right = next(c for c in cases if c.name == "Wind C from right +Y")
    assert left.pressure.at(0.5) > left.pressure.at(9.5)
    assert right.pressure.at(9.5) == pytest.approx(left.pressure.at(0.5))
    plan = plan_sign(Project(), spec, loads=SignLoads(wind=SignWind(speed=50.0)))
    force, torsion = _resultant(plan, "Wind C from left +Y")
    assert torsion < 0.0  # toward the windward (left) edge
    expected = sum(left.pressure.mean(a, a + 1.0) for a in range(10)) * 2.0
    assert force[1] == pytest.approx(expected, rel=1e-9)


def test_rnc07_normal_and_oblique() -> None:
    spec = SignSpec(panel_width=4.0, panel_height=2.0, clearance=6.0, rails=3)
    wind = SignWind(method="rnc07", zone=2, group="B")
    plan = plan_sign(Project(), spec, loads=SignLoads(code="rnc07", wind=wind))
    vd = rnc07_design_speed(45.0, 8.0, "R2", "T3")
    expected = rnc07_pressure(rnc07_sign_normal_cp(4.0, 2.0, 8.0), vd) * 8.0
    force, _ = _resultant(plan, "Wind normal +Y")
    assert force[1] == pytest.approx(expected)
    oblique, torsion = _resultant(plan, "Wind 45° from left +Y")
    # 4 m long, he = 2 m: the first zone (0 to 2 he) covers it all, so the
    # d/10 eccentricity of Caso II is what moves the resultant.
    assert torsion / oblique[1] == pytest.approx(-0.4)
    assert plan.model.combinations


def test_posts_take_wind_below_the_panel() -> None:
    spec = SignSpec(panel_width=3.0, panel_height=1.5, clearance=5.0, rails=2)
    plan = plan_sign(Project(), spec, loads=SignLoads(wind=SignWind(speed=50.0, post_width=0.22)))
    post_ids = set(plan.sign.post_elements)
    pattern = next(p for p in plan.model.patterns if p.name == "Wind A +Y")
    on_posts = [
        load
        for pid, _l, items in plan.model.pattern_loads
        if pid == pattern.id
        for load in items
        if load.element_id in post_ids
    ]
    assert len(on_posts) == 1  # the one post member below the panel
    assert math.hypot(on_posts[0].wy, on_posts[0].wz) > 0.0


def test_the_plan_needs_a_3d_frame_and_known_sections() -> None:
    spec = SignSpec(panel_width=3.0, panel_height=1.5, clearance=5.0)
    with pytest.raises(SignError):
        plan_sign(Project(ndm=2, ndf=3), spec)
    with pytest.raises(SignError):
        plan_sign(Project(), spec, sections={"post": 99})
    plan = plan_sign(Project(), spec)
    assert {s.name for s in plan.model.sections} == {"Pipe8STD", "HSS3X3X3_16", "HSS2X2X1_8"}
    assert [g.name.split()[0] for g in plan.model.groups] == ["Posts", "Rails", "Studs"]
