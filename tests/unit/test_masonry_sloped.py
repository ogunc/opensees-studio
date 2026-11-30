"""Masonry walls with a sloped top, and moving, copying and deleting walls."""

from __future__ import annotations

import pytest

from opensees_studio.core.masonry import MasonryWall, Opening, masonry_code, plan_confinement
from opensees_studio.core.masonry import layout as lay
from opensees_studio.core.masonry.edit import delete_walls, move_walls, replicate_walls
from opensees_studio.core.masonry.geometry import panel_outlines, wall_outline

MP001 = masonry_code("mp001")


def _gable(**kw: object) -> MasonryWall:
    values: dict[str, object] = {
        "id": 1,
        "start": (0.0, 0.0),
        "end": (6.0, 0.0),
        "height": 2.5,
        "height_end": 4.0,
        "thickness": 0.15,
    }
    values.update(kw)
    return MasonryWall(**values)  # type: ignore[arg-type]


def _area(polygon: list[tuple[float, float]]) -> float:
    pairs = zip(polygon, [*polygon[1:], polygon[0]], strict=True)
    return 0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in pairs)


def test_the_top_runs_straight_from_start_to_end() -> None:
    wall = _gable()
    assert wall.sloped
    assert wall.height_at(0.0) == 2.5 and wall.height_at(6.0) == 4.0
    assert wall.height_at(3.0) == pytest.approx(3.25)
    assert wall.top == pytest.approx(4.0) and wall.min_height == 2.5
    assert not _gable(height_end=None).sloped and not _gable(height_end=2.5).sloped


def test_a_level_wall_saves_as_before() -> None:
    assert "height_end" not in _gable(height_end=None).model_dump()
    assert _gable().model_dump()["height_end"] == 4.0


def test_an_opening_must_fit_under_the_slope() -> None:
    _gable(openings=[Opening(kind="window", x=0.5, width=1.0, height=1.0, sill=1.0)])
    with pytest.raises(ValueError, match="top of the wall"):
        _gable(openings=[Opening(kind="window", x=0.2, width=1.0, height=2.0, sill=1.0)])


def test_columns_reach_the_top_and_the_top_beam_follows_it() -> None:
    wall = _gable()
    layout = plan_confinement([wall], MP001)
    tops = {round(c.s, 6): c.z1 for c in layout.castillos}
    assert tops[0.0] == 2.5 and tops[6.0] == 4.0
    assert all(c.z1 == pytest.approx(wall.top_at(c.s)) for c in layout.castillos)
    (top,) = [d for d in layout.dalas if lay.FLOOR_LEVEL in d.reasons]
    assert (top.z, top.z_end, top.s0, top.s1) == (2.5, 4.0, 0.0, 6.0)
    assert top.z_at(3.0) == pytest.approx(3.25)


def test_a_beam_up_the_wall_stops_where_the_wall_is_too_low() -> None:
    # Rising from 1.0 to 5.0: a beam at 2.5 can only run where the top is above it.
    wall = _gable(height=1.0, height_end=5.0)
    layout = plan_confinement([wall], MP001)
    inner = [d for d in layout.dalas if lay.DALA_SPACING in d.reasons]
    assert inner
    for beam in inner:
        assert wall.height_at(beam.s0) > beam.z - wall.base
        assert beam.s1 == pytest.approx(6.0)


def test_the_panels_fill_the_wall_under_its_slope() -> None:
    wall = _gable()
    layout = plan_confinement([wall], MP001)
    outlines = panel_outlines(wall, layout)
    assert sum(_area(o) for o in outlines) == pytest.approx(6.0 * (2.5 + 4.0) / 2)
    assert all(z <= wall.height_at(s) + 1e-9 for o in outlines for s, z in o)
    corners = wall_outline(wall)
    assert corners[2] == (6.0, 0.0, 4.0) and corners[3] == (0.0, 0.0, 2.5)


def test_move_replicate_and_delete() -> None:
    a = _gable(name="Wall 1", openings=[Opening(kind="door", x=1.0, width=0.9, height=2.0)])
    b = _gable(id=2, name="Fachada", start=(0.0, 4.0), end=(6.0, 4.0))
    moved = move_walls([a, b], {1}, (1.0, 2.0, 3.0))
    assert moved[0].start == (1.0, 2.0) and moved[0].end == (7.0, 2.0) and moved[0].base == 3.0
    assert moved[0].openings == a.openings and moved[1] is b
    copies = replicate_walls([a, b], {1, 2}, (0.0, 0.0, 3.0), 2)
    assert [w.id for w in copies] == [1, 2, 3, 4, 5, 6]
    assert [w.name for w in copies[2:]] == ["Wall 3", "Fachada", "Wall 5", "Fachada"]
    assert [w.base for w in copies[2:]] == [3.0, 3.0, 6.0, 6.0]
    assert [w.id for w in delete_walls(copies, {2, 5})] == [1, 3, 4, 6]
    with pytest.raises(ValueError, match="one copy"):
        replicate_walls([a], {1}, (0.0, 0.0, 1.0), 0)
