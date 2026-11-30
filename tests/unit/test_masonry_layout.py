"""Masonry walls, the MP-001 rules and the confinement layout (core.masonry)."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from opensees_studio.core import Project
from opensees_studio.core.combinations import model_fingerprint
from opensees_studio.core.masonry import (
    MASONRY_CODES,
    MasonryCodeError,
    MasonryWall,
    Opening,
    masonry_code,
    plan_confinement,
    project_confinement,
)
from opensees_studio.core.masonry import layout as lay
from opensees_studio.core.units import UnitSystem

MP001 = masonry_code("mp001")


def _wall(wid: int = 1, start=(0.0, 0.0), end=(7.0, 0.0), **kw) -> MasonryWall:  # type: ignore[no-untyped-def]
    kw.setdefault("height", 2.4)
    kw.setdefault("thickness", 0.15)
    return MasonryWall(id=wid, start=start, end=end, **kw)


def _positions(layout: lay.ConfinementLayout, wall_id: int) -> list[float]:
    return [round(c.s, 6) for c in layout.castillos_of(wall_id)]


# ───────────────────────── walls ─────────────────────────


def test_an_opening_must_fit_inside_the_wall() -> None:
    with pytest.raises(ValidationError, match="past the end"):
        _wall(openings=[Opening(x=6.5, width=1.0, height=1.0)])
    with pytest.raises(ValidationError, match="past the top"):
        _wall(openings=[Opening(x=1.0, width=1.0, height=2.0, sill=1.0)])


def test_openings_may_not_overlap() -> None:
    with pytest.raises(ValidationError, match="overlap"):
        _wall(
            openings=[Opening(x=1.0, width=1.5, height=1.0), Opening(x=2.0, width=1.0, height=1.0)]
        )


def test_a_door_starts_on_the_floor() -> None:
    with pytest.raises(ValidationError, match="door"):
        Opening(kind="door", x=1.0, width=0.9, height=2.1, sill=0.3)


def test_a_wall_needs_two_points() -> None:
    with pytest.raises(ValidationError, match="two different"):
        _wall(end=(0.0, 0.0))


def test_a_project_without_walls_saves_as_before_and_walls_round_trip() -> None:
    assert "masonry_walls" not in json.loads(Project(ndm=3, ndf=6).model_dump_json())
    wall = _wall(openings=[Opening(x=2.0, width=1.2, height=1.0, sill=1.0)])
    project = Project(ndm=3, ndf=6, masonry_walls=[wall])
    data = json.loads(project.model_dump_json())
    assert data["masonry_walls"][0] == {
        "id": 1,
        "name": "",
        "start": [0.0, 0.0],
        "end": [7.0, 0.0],
        "height": 2.4,
        "thickness": 0.15,
        "openings": [{"kind": "window", "x": 2.0, "width": 1.2, "height": 1.0, "sill": 1.0}],
    }
    assert Project.model_validate(data) == project
    assert project.next_masonry_wall_id() == 2


def test_walls_do_not_change_the_model_fingerprint() -> None:
    empty = Project(ndm=3, ndf=6)
    with_walls = Project(ndm=3, ndf=6, masonry_walls=[_wall()])
    assert model_fingerprint(empty) == model_fingerprint(with_walls)


def test_duplicate_wall_ids_are_refused() -> None:
    with pytest.raises(ValidationError, match="masonry wall"):
        Project(ndm=3, ndf=6, masonry_walls=[_wall(1), _wall(1, start=(0.0, 5.0), end=(7.0, 5.0))])


# ───────────────────────── registry ─────────────────────────


def test_the_registry_holds_mp001_and_refuses_an_unknown_key() -> None:
    assert "mp001" in MASONRY_CODES
    assert MP001.castillo_max_spacing_m == 3.0
    assert MP001.dala_max_spacing_m == 2.5
    assert (MP001.max_storeys, MP001.max_height_m, MP001.max_slenderness) == (2, 7.5, 25.0)
    with pytest.raises(MasonryCodeError):
        masonry_code("nope")


# ───────────────────────── castillos ─────────────────────────


def test_a_free_wall_gets_columns_at_its_ends_and_at_the_maximum_spacing() -> None:
    layout = plan_confinement([_wall()], MP001)
    assert _positions(layout, 1) == pytest.approx([0.0, 7 / 3, 14 / 3, 7.0])
    reasons = [c.reasons for c in layout.castillos_of(1)]
    assert reasons == [
        (lay.FREE_EDGE,),
        (lay.CASTILLO_SPACING,),
        (lay.CASTILLO_SPACING,),
        (lay.FREE_EDGE,),
    ]
    assert layout.castillos_of(1)[1].clauses == ("8.6 c), 8.7",)


def test_a_wall_exactly_at_the_spacing_needs_no_column_between() -> None:
    layout = plan_confinement([_wall(end=(3.0, 0.0))], MP001)
    assert _positions(layout, 1) == [0.0, 3.0]


def test_a_corner_and_a_tee_are_intersections() -> None:
    a = _wall(1, end=(6.0, 0.0))
    b = _wall(2, start=(6.0, 0.0), end=(6.0, 3.0))  # L corner at a's end
    c = _wall(3, start=(2.5, 0.0), end=(2.5, -2.0))  # T on a's interior
    layout = plan_confinement([a, b, c], MP001)
    by_s = {round(col.s, 6): col.reasons for col in layout.castillos_of(1)}
    assert by_s[6.0] == (lay.INTERSECTION,)
    assert by_s[2.5] == (lay.INTERSECTION,)
    assert by_s[0.0] == (lay.FREE_EDGE,)
    assert layout.castillos_of(3)[0].reasons == (lay.INTERSECTION,)


def test_walls_in_line_meet_at_a_wall_end_not_a_free_edge() -> None:
    a = _wall(1, end=(3.0, 0.0))
    b = _wall(2, start=(3.0, 0.0), end=(6.0, 0.0))
    layout = plan_confinement([a, b], MP001)
    assert layout.castillos_of(1)[-1].reasons == (lay.WALL_END,)
    assert layout.castillos_of(2)[0].reasons == (lay.WALL_END,)


def test_walls_of_other_storeys_do_not_meet() -> None:
    a = _wall(1, end=(6.0, 0.0))
    b = _wall(2, start=(3.0, 0.0), end=(3.0, 3.0), base=2.4)
    layout = plan_confinement([a, b], MP001)
    assert all(lay.INTERSECTION not in c.reasons for c in layout.castillos_of(1))


def test_every_opening_gets_a_column_on_each_edge_and_spacing_skips_the_hole() -> None:
    wall = _wall(end=(8.0, 0.0), openings=[Opening(x=1.0, width=4.0, height=1.0, sill=1.0)])
    layout = plan_confinement([wall], MP001)
    # 0 and 1, the 4 m hole (no column inside it), 5, then 5 to 8 is 3 m.
    assert _positions(layout, 1) == [0.0, 1.0, 5.0, 8.0]
    assert layout.castillos_of(1)[1].reasons == (lay.OPENING,)


def test_an_opening_edge_near_a_column_is_the_same_column() -> None:
    wall = _wall(end=(5.0, 0.0), openings=[Opening(x=0.1, width=1.0, height=1.0, sill=1.0)])
    layout = plan_confinement([wall], MP001)
    first = layout.castillos_of(1)[0]
    assert first.s == 0.0
    assert first.reasons == (lay.FREE_EDGE, lay.OPENING)


def test_columns_run_the_full_height_of_the_wall() -> None:
    layout = plan_confinement([_wall(base=2.6, height=2.4, load_bearing=False)], MP001)
    assert {(c.z0, c.z1) for c in layout.castillos} == {(2.6, 5.0)}


# ───────────────────────── dalas ─────────────────────────


def test_a_low_wall_has_only_its_top_beam() -> None:
    layout = plan_confinement([_wall(height=2.5)], MP001)
    assert [(d.z, d.s0, d.s1, d.reasons) for d in layout.dalas] == [
        (2.5, 0.0, 7.0, (lay.FLOOR_LEVEL,))
    ]


def test_a_tall_wall_gets_an_intermediate_beam_interrupted_by_a_door() -> None:
    wall = _wall(height=3.0, openings=[Opening(kind="door", x=3.0, width=1.0, height=2.1)])
    layout = plan_confinement([wall], MP001)
    middle = [(d.s0, d.s1) for d in layout.dalas if d.reasons == (lay.DALA_SPACING,)]
    assert middle == [(0.0, 3.0), (4.0, 7.0)]
    assert {d.z for d in layout.dalas if d.reasons == (lay.DALA_SPACING,)} == {1.5}
    lintel = [d for d in layout.dalas if d.reasons == (lay.OPENING,)]
    assert [(d.z, d.s0, d.s1) for d in lintel] == [(2.1, 3.0, 4.0)]


def test_a_window_gets_a_lintel_and_a_sill() -> None:
    wall = _wall(openings=[Opening(x=2.0, width=1.5, height=1.0, sill=0.9)])
    layout = plan_confinement([wall], MP001)
    opening_beams = sorted(d.z for d in layout.dalas if lay.OPENING in d.reasons)
    assert opening_beams == pytest.approx([0.9, 1.9])


def test_an_intermediate_beam_next_to_a_sill_moves_to_the_sill() -> None:
    # 2.7 m tall: the intermediate beam is at 1.35, 0.15 under the sill at 1.5.
    wall = _wall(height=2.7, openings=[Opening(x=2.0, width=1.0, height=0.6, sill=1.5)])
    layout = plan_confinement([wall], MP001)
    levels = [(d.z, d.s0, d.s1, d.reasons) for d in layout.dalas]
    assert (1.5, 0.0, 7.0, (lay.DALA_SPACING, lay.OPENING)) in levels
    assert all(abs(d.z - 1.35) > 1e-9 for d in layout.dalas)


def test_an_opening_up_to_the_top_shares_the_top_beam() -> None:
    wall = _wall(openings=[Opening(kind="door", x=2.0, width=1.0, height=2.4)])
    layout = plan_confinement([wall], MP001)
    assert [d.reasons for d in layout.dalas] == [(lay.FLOOR_LEVEL, lay.OPENING)]


# ───────────────────────── piers ─────────────────────────


def test_piers_are_the_stretches_between_openings() -> None:
    wall = _wall(
        openings=[
            Opening(x=0.0, width=1.0, height=1.0, sill=1.0),
            Opening(kind="door", x=4.0, width=1.0, height=2.1),
        ]
    )
    layout = plan_confinement([wall], MP001)
    assert [(p.s0, p.s1) for p in layout.piers] == [(1.0, 4.0), (5.0, 7.0)]


def test_a_reinforced_wall_has_piers_but_no_confining_elements() -> None:
    layout = plan_confinement([_wall(kind="reinforced")], MP001)
    assert layout.castillos == [] and layout.dalas == []
    assert len(layout.piers) == 1


# ───────────────────────── warnings ─────────────────────────


def _rules(layout: lay.ConfinementLayout) -> list[str]:
    return [w.rule for w in layout.warnings]


def test_a_slender_wall_is_warned_about() -> None:
    # 2.4 / 0.09 = 26.7 > 25
    assert lay.SLENDERNESS in _rules(plan_confinement([_wall(thickness=0.09)], MP001))
    # Between beams: 3.0 m with a beam at 1.5 m is 1.5 / 0.1 = 15.
    assert lay.SLENDERNESS not in _rules(
        plan_confinement([_wall(height=3.0, thickness=0.1)], MP001)
    )
    # A wall free at its top counts twice its height: 4.8 / 0.15 = 32.
    unbraced = plan_confinement([_wall(top_braced=False)], MP001)
    warning = next(w for w in unbraced.warnings if w.rule == lay.SLENDERNESS)
    assert "32.0" in warning.message and warning.clause == "2.1, 1.1"


def test_a_long_wall_free_at_its_top_needs_transverse_walls() -> None:
    long_wall = _wall(end=(10.0, 0.0), top_braced=False, thickness=0.2, height=2.0)
    assert lay.TRANSVERSE_WALLS in _rules(plan_confinement([long_wall], MP001))
    cross = _wall(2, start=(5.0, -1.0), end=(5.0, 1.0), height=2.0, thickness=0.2)
    assert lay.TRANSVERSE_WALLS not in _rules(plan_confinement([long_wall, cross], MP001))
    braced = _wall(end=(10.0, 0.0), thickness=0.2, height=2.0)
    assert lay.TRANSVERSE_WALLS not in _rules(plan_confinement([braced], MP001))


def test_three_storeys_are_outside_the_scope_of_mp001() -> None:
    walls = [_wall(i + 1, base=2.4 * i) for i in range(3)]
    scope = [w for w in plan_confinement(walls, MP001).warnings if w.rule == lay.SCOPE]
    # three storeys, and 7.2 m is still under 7.5 m
    assert len(scope) == 1 and "3 storeys" in scope[0].message
    tall = [_wall(1, height=4.0), _wall(2, base=4.0, height=4.0)]
    scope = [w for w in plan_confinement(tall, MP001).warnings if w.rule == lay.SCOPE]
    assert len(scope) == 1 and "8 tall" in scope[0].message


def test_a_bearing_wall_needs_a_bearing_wall_under_it() -> None:
    ground = _wall(1, end=(4.0, 0.0))
    upper = _wall(2, end=(6.0, 0.0), base=2.4)
    assert lay.CONTINUITY in _rules(plan_confinement([ground, upper], MP001))
    upper_ok = _wall(2, end=(4.0, 0.0), base=2.4)
    assert lay.CONTINUITY not in _rules(plan_confinement([ground, upper_ok], MP001))
    partition = _wall(2, end=(6.0, 0.0), base=2.4, load_bearing=False)
    assert lay.CONTINUITY not in _rules(plan_confinement([ground, partition], MP001))


# ───────────────────────── units ─────────────────────────


def test_the_rules_follow_the_project_units() -> None:
    wall = MasonryWall(id=1, start=(0.0, 0.0), end=(7000.0, 0.0), height=3000.0, thickness=150.0)
    project = Project(ndm=3, ndf=6, masonry_walls=[wall])
    project.meta.units = UnitSystem.SI_MM_KN
    layout = project_confinement(project)
    assert _positions(layout, 1) == pytest.approx([0.0, 7000 / 3, 14000 / 3, 7000.0])
    assert sorted({d.z for d in layout.dalas}) == [1500.0, 3000.0]
