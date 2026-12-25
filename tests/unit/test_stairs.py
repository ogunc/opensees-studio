"""Steel stairs: the frame of each layout, its supports, and the loads on the plan."""

from __future__ import annotations

import numpy as np
import pytest

from opensees_studio.core import Project
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.stairs import (
    STAIR_MEMBERS,
    StairError,
    StairLoads,
    StairSpec,
    build_stair,
    plan_stair,
    stair_live_load,
)

KGF = 9.80665e-3  # kN


def _spec(kind: str = "straight", **extra: object) -> StairSpec:
    values: dict[str, object] = {
        "height": 3.0,
        "width": 1.2,
        "risers": 18,
        "going": 0.28,
        "kind": kind,
        "landing_length": 1.3 if kind == "u" else 0.0,
        "well": 0.1 if kind == "u" else 0.0,
    }
    values.update(extra)
    return StairSpec(**values)  # type: ignore[arg-type]


def _vertical(plan, pattern_name: str) -> float:  # type: ignore[no-untyped-def]
    """Total vertical force of one pattern's member loads (positive down)."""
    model = plan.model
    nodes = {n.id: n for n in model.nodes}
    elements = {e.id: e for e in model.elements}
    pattern = next(p for p in model.patterns if p.name == pattern_name)
    total = 0.0
    for pattern_id, _list, items in model.pattern_loads:
        if pattern_id != pattern.id:
            continue
        for load in items:
            ci, cj = (np.asarray(nodes[n].coords) for n in elements[load.element_id].nodes)
            axes = frame_local_axes(3, ci, cj)
            w = load.wx * axes[0] + load.wy * axes[1] + load.wz * axes[2]
            total -= w[2] * float(np.linalg.norm(cj - ci))
    return total


@pytest.mark.parametrize(
    ("kind", "flights", "landing", "posts"),
    [("straight", (18,), 0, 0), ("u", (9, 9), 10, 4), ("l", (9, 9), 4, 4)],
)
def test_each_layout_builds_its_flights_and_landing(kind, flights, landing, posts) -> None:  # type: ignore[no-untyped-def]
    stair = build_stair(_spec(kind), dict.fromkeys(STAIR_MEMBERS, 1))
    assert tuple(f.risers for f in stair.flights) == flights
    assert len(stair.members["stringer"]) == 2 * 18
    assert len(stair.members["tread"]) == 18 - len(flights)
    assert (len(stair.members["landing"]), len(stair.members["post"])) == (landing, posts)
    top = max(n.coords[2] for n in stair.nodes)
    assert top == pytest.approx(3.0)
    # every joint is on some member
    used = {n for e in stair.elements for n in e.nodes}
    assert used == {n.id for n in stair.nodes}


def test_the_u_landing_spans_both_flights_and_flight_2_comes_back() -> None:
    spec = _spec("u")
    stair = build_stair(spec, dict.fromkeys(STAIR_MEMBERS, 1))
    assert spec.across == pytest.approx(2.5) and spec.landing_level == pytest.approx(1.5)
    ys = {round(n.coords[1], 6) for n in stair.nodes}
    assert ys == {0.0, 1.2, 1.3, 2.5}
    head = max(stair.nodes, key=lambda n: n.coords[2])
    assert head.coords[0] == pytest.approx(0.0)  # back over the foot
    assert sum(stair.landing_lines.values()) == pytest.approx(2.5)


def test_the_supports_are_forks_pins_or_a_slide() -> None:
    stair = build_stair(_spec(), dict.fromkeys(STAIR_MEMBERS, 1))
    feet = [n for n in stair.nodes if n.coords[2] == 0.0]
    heads = [n for n in stair.nodes if n.coords[2] == pytest.approx(3.0)]
    fork = (True, True, True, True, False, True)
    assert [tuple(n.restraint) for n in feet] == [fork, fork]
    assert [tuple(n.restraint) for n in heads] == [fork, fork]
    sliding = build_stair(_spec(base="sliding"), dict.fromkeys(STAIR_MEMBERS, 1))
    foot = next(n for n in sliding.nodes if n.coords[2] == 0.0)
    assert tuple(foot.restraint) == (False, True, True, True, False, True)
    hung = build_stair(_spec("u", landing_support="hung"), dict.fromkeys(STAIR_MEMBERS, 1))
    assert not hung.members["post"]
    pinned = [n for n in hung.nodes if n.restraint[2] and n.coords[2] == pytest.approx(1.5)]
    assert len(pinned) == 2 and all(n.coords[0] == pytest.approx(9 * 0.28 + 1.3) for n in pinned)


@pytest.mark.parametrize("kind", ["straight", "u", "l"])
def test_the_loads_cover_the_plan_exactly(kind: str) -> None:
    spec = _spec(kind)
    plan = plan_stair(Project(), spec, loads=StairLoads(code="asce7_lrfd", finish=0.5))
    area = spec.plan_area()
    assert _vertical(plan, "STAIR LIVE") == pytest.approx(4790.0 * area)
    assert _vertical(plan, "DEAD") == pytest.approx(500.0 * area)
    assert plan.model.workspace == "stair"
    assert {g.name.split(" ")[0] for g in plan.model.groups} >= {"Stringers", "Treads"}
    assert plan.model.combinations
    assert any("1.33 kN" in note for note in plan.model.notes)


def test_the_live_load_of_each_code() -> None:
    assert stair_live_load("asce7_lrfd") == 4.79
    assert stair_live_load("asce7_asd", dwelling=True) == 1.92
    assert stair_live_load("rnc07") == pytest.approx(500 * KGF)
    assert stair_live_load("nscm") == pytest.approx(500 * KGF)
    plan = plan_stair(Project(), _spec(), loads=StairLoads(code="rnc07", live=3.0))
    assert _vertical(plan, "STAIR LIVE") == pytest.approx(3000.0 * _spec().plan_area())
    assert any("60 kg/m" in note for note in plan.model.notes)


def test_bad_numbers_and_projects_are_refused() -> None:
    with pytest.raises(StairError, match="at least 4 risers"):
        _spec("u", risers=3)
    with pytest.raises(StairError, match="depth of its landing"):
        _spec("u", landing_length=0.0)
    with pytest.raises(StairError, match="width"):
        _spec(width=0.0)
    with pytest.raises(StairError, match="3D frame model"):
        plan_stair(Project(ndm=2, ndf=3), _spec())
    with pytest.raises(StairError, match="combination code"):
        plan_stair(Project(), _spec(), loads=StairLoads(code="en1990"))


def test_a_straight_stair_is_checked_for_walking_vibration() -> None:
    plan = plan_stair(Project(), _spec(), loads=StairLoads(code="asce7_lrfd", finish=0.5))
    vib = plan.vibration
    assert vib is not None
    assert vib.vertical_hz > 5.0 and vib.group == pytest.approx(3.0 * vib.rapid)
    note = next(n for n in plan.model.notes if n.startswith("Walking vibration"))
    assert "Design Guide 11" in note and ("Passes." in note or "Does not pass" in note)
    # More damping, less acceleration; the frequencies do not change.
    damped = plan_stair(Project(), _spec(), loads=StairLoads(code="asce7_lrfd", damping=0.04))
    assert damped.vibration is not None
    assert damped.vibration.rapid < vib.rapid
    assert damped.vibration.vertical_hz == pytest.approx(vib.vertical_hz)
    # With no finish and no material behind the sections the steel still weighs.
    bare = plan_stair(Project(), _spec(), loads=StairLoads(code="asce7_lrfd", finish=0.0))
    assert bare.vibration is not None and bare.vibration.vertical_hz > vib.vertical_hz


def test_a_u_stair_is_sent_to_a_modal_analysis() -> None:
    plan = plan_stair(Project(), _spec("u"), loads=StairLoads(code="asce7_lrfd"))
    assert plan.vibration is None
    assert any("modal analysis" in n for n in plan.model.notes)
