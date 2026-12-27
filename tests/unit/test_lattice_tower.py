"""The lattice tower generator (``core.lattice_tower``): joints, members, bracing patterns."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.lattice_tower import (
    GROUPS,
    Bracing,
    LatticeTowerError,
    LatticeTowerSpec,
    Panel,
    build_lattice_tower,
    leg_positions,
    uniform_panels,
)

SECTIONS = {"legs": 1, "diagonals": 2, "horizontals": 3}


def _spec(legs: int = 4, bracing: Bracing = Bracing.X, **kw: object) -> LatticeTowerSpec:
    args: dict[str, object] = {
        "legs": legs,
        "base_width": 4.0,
        "top_width": 1.5,
        "taper_height": 20.0,
        "panels": uniform_panels(30.0, 6, bracing),
    }
    args.update(kw)
    return LatticeTowerSpec(**args)  # type: ignore[arg-type]


def _coords(tower):  # type: ignore[no-untyped-def]
    return {n.id: n.coords for n in tower.nodes}


def _length(tower, element):  # type: ignore[no-untyped-def]
    c = _coords(tower)
    return math.dist(c[element.nodes[0]], c[element.nodes[1]])


@pytest.mark.parametrize("legs", [3, 4])
def test_the_plan_is_a_regular_polygon_of_the_face_width(legs: int) -> None:
    points = leg_positions(legs, 2.0)
    sides = [math.dist(points[k], points[(k + 1) % legs]) for k in range(legs)]
    assert sides == pytest.approx([2.0] * legs)
    assert sum(p[0] for p in points) == pytest.approx(0.0, abs=1e-12)
    assert sum(p[1] for p in points) == pytest.approx(0.0, abs=1e-12)


def test_the_width_tapers_then_stays_straight() -> None:
    spec = _spec()
    assert spec.width_at(0.0) == 4.0
    assert spec.width_at(10.0) == pytest.approx(2.75)
    assert spec.width_at(20.0) == 1.5
    assert spec.width_at(30.0) == 1.5
    assert spec.levels() == [0.0, 5.0, 10.0, 15.0, 20.0, 25.0, 30.0]


@pytest.mark.parametrize("legs", [3, 4])
@pytest.mark.parametrize("bracing", list(Bracing))
def test_every_pattern_builds_a_clean_model(legs: int, bracing: Bracing) -> None:
    tower = build_lattice_tower(_spec(legs, bracing), SECTIONS, first_node_id=10)
    ids = [n.id for n in tower.nodes]
    assert ids == list(range(10, 10 + len(ids)))
    used = {i for e in tower.elements for i in e.nodes}
    assert used == set(ids), "a joint no member reaches"
    pairs = [frozenset(e.nodes) for e in tower.elements]
    assert len(pairs) == len(set(pairs)), "two members between the same joints"
    assert min(_length(tower, e) for e in tower.elements) > 0.1
    assert {g for g, members in tower.members.items() if members} == set(GROUPS)
    assert all(not e.auto_mesh for e in tower.elements)
    # The base joints are supported, nothing else.
    supported = {n.id for n in tower.nodes if any(n.restraint)}
    assert supported == set(tower.base_node_ids)
    assert len(tower.base_node_ids) == legs
    assert tower.unbraced == {e.id: pytest.approx(_length(tower, e)) for e in tower.elements}


def test_the_legs_are_continuous_and_the_braces_pinned_at_the_legs() -> None:
    tower = build_lattice_tower(_spec(4, Bracing.X), SECTIONS)
    by_id = {e.id: e for e in tower.elements}
    legs = {n for level in tower.leg_nodes for n in level}
    for element_id in tower.members["legs"]:
        assert not by_id[element_id].releases.any
    for group in ("diagonals", "horizontals"):
        for element_id in tower.members[group]:
            element = by_id[element_id]
            for end, node in zip("ij", element.nodes, strict=True):
                released = element.releases.end(end).released
                assert ("M2" in released) == (node in legs)
                assert "T" not in released


def test_an_x_brace_is_joined_where_its_diagonals_cross() -> None:
    spec = _spec(4, Bracing.X)
    tower = build_lattice_tower(spec, SECTIONS)
    c = _coords(tower)
    # Two diagonals per face and panel, each in two halves.
    assert len(tower.members["diagonals"]) == 4 * 4 * 6
    by_id = {e.id: e for e in tower.elements}
    first = [by_id[i] for i in tower.members["diagonals"][:4]]
    cross = first[0].nodes[1]
    a0, b1 = first[0].nodes[0], first[1].nodes[1]
    b0, a1 = first[2].nodes[0], first[3].nodes[1]
    for p, q in ((a0, b1), (b0, a1)):
        # The crossing lies on both diagonals.
        whole = math.dist(c[p], c[q])
        assert math.dist(c[p], c[cross]) + math.dist(c[cross], c[q]) == pytest.approx(whole)


def test_horizontals_go_where_a_pattern_needs_them_and_at_the_top() -> None:
    panels = (
        Panel(5.0, Bracing.SINGLE),
        Panel(5.0, Bracing.K_DOWN),
        Panel(5.0, Bracing.SINGLE),
    )
    spec = _spec(3, taper_height=0.0, base_width=1.5, top_width=1.5, panels=panels)
    tower = build_lattice_tower(spec, SECTIONS)
    levels = sorted({tower.face_of[i][0] for i in tower.members["horizontals"]})
    assert levels == [2, 3]
    # The K level: each horizontal in two halves through the chevron's joint.
    at_k = [i for i in tower.members["horizontals"] if tower.face_of[i][0] == 2]
    assert len(at_k) == 2 * 3
    everywhere = build_lattice_tower(
        LatticeTowerSpec(**{**spec.__dict__, "horizontals": True}), SECTIONS
    )
    levels = sorted({everywhere.face_of[i][0] for i in everywhere.members["horizontals"]})
    assert levels == [0, 1, 2, 3]


def test_a_single_diagonal_alternates_from_panel_to_panel() -> None:
    tower = build_lattice_tower(_spec(4, Bracing.SINGLE), SECTIONS)
    by_id = {e.id: e for e in tower.elements}
    face0 = [by_id[i] for i in tower.members["diagonals"] if tower.face_of[i][1] == 0]
    starts = [tower.leg_nodes[p].index(e.nodes[0]) for p, e in enumerate(face0)]
    assert starts == [0, 1, 0, 1, 0, 1]


def test_the_diamond_shares_the_middle_of_a_leg_between_two_faces() -> None:
    tower = build_lattice_tower(_spec(4, Bracing.DIAMOND), SECTIONS)
    # One middle joint per leg and panel, one per face and level that has a
    # diamond above or below.
    assert len(tower.nodes) == 7 * 4 + 6 * 4 + 7 * 4
    assert len(tower.members["legs"]) == 2 * 6 * 4


def test_fixed_or_pinned_base() -> None:
    pinned = build_lattice_tower(_spec(), SECTIONS)
    fixed = build_lattice_tower(_spec(fixed_base=True), SECTIONS)
    assert pinned.nodes[0].restraint == (True, True, True, False, False, False)
    assert fixed.nodes[0].restraint == (True,) * 6


def test_the_origin_moves_the_tower() -> None:
    tower = build_lattice_tower(_spec(origin=(10.0, 5.0, 2.0)), SECTIONS)
    assert tower.nodes[0].coords == (8.0, 3.0, 2.0)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"legs": 5}, "3 or 4 legs"),
        ({"panels": ()}, "at least one panel"),
        ({"panels": (Panel(0.0),)}, "positive height"),
        ({"top_width": 0.0}, "positive"),
        ({"taper_height": 40.0}, "taper"),
        ({"taper_height": 0.0}, "straight"),
    ],
)
def test_a_spec_that_is_not_a_tower_is_refused(change: dict[str, object], message: str) -> None:
    with pytest.raises(LatticeTowerError, match=message):
        build_lattice_tower(_spec(**change), SECTIONS)


def test_a_group_without_a_section_is_refused() -> None:
    with pytest.raises(LatticeTowerError, match="horizontals"):
        build_lattice_tower(_spec(), {"legs": 1, "diagonals": 2})
