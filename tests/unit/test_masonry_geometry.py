"""Masonry walls, phase M2: panels for the screen, defaults of Draw Wall, columns by hand."""

from __future__ import annotations

import pytest

from opensees_studio.core import Project
from opensees_studio.core.masonry import MasonryWall, Opening, masonry_code, plan_confinement
from opensees_studio.core.masonry import layout as lay
from opensees_studio.core.masonry.geometry import (
    default_wall_height,
    default_wall_thickness,
    panel_corners,
    wall_panels,
)
from opensees_studio.core.storeys import Storey
from opensees_studio.core.units import UnitSystem

MP001 = masonry_code("mp001")


def _wall(**kw: object) -> MasonryWall:
    values: dict[str, object] = {
        "id": 1,
        "start": (0.0, 0.0),
        "end": (6.0, 0.0),
        "height": 2.4,
        "thickness": 0.15,
    }
    values.update(kw)
    return MasonryWall(**values)  # type: ignore[arg-type]


def test_panels_leave_the_openings_out_and_cover_the_rest() -> None:
    window = Opening(kind="window", x=2.0, width=1.0, height=1.0, sill=1.0)
    wall = _wall(openings=[window])
    layout = plan_confinement([wall], MP001)
    panels = wall_panels(wall, layout)
    area = sum((s1 - s0) * (z1 - z0) for s0, s1, z0, z1 in panels)
    assert area == pytest.approx(6.0 * 2.4 - 1.0 * 1.0)
    for s0, s1, z0, z1 in panels:
        sm, zm = (s0 + s1) / 2, (z0 + z1) / 2
        assert not (2.0 < sm < 3.0 and 1.0 < zm < 2.0)
    # The columns of the window and of the spacing cut the panels.
    cuts = {s0 for s0, *_ in panels}
    assert {0.0, 2.0, 3.0} <= cuts


def test_panel_corners_follow_the_wall_in_plan() -> None:
    wall = _wall(start=(1.0, 1.0), end=(1.0, 5.0), base=3.0)
    corners = panel_corners(wall, 0.0, 2.0, 0.0, 2.4)
    assert corners[0] == pytest.approx((1.0, 1.0, 3.0))
    assert corners[1] == pytest.approx((1.0, 3.0, 3.0))
    assert corners[2] == pytest.approx((1.0, 3.0, 5.4))


def test_a_column_by_hand_is_planned_and_the_spacing_counts_it() -> None:
    plain = plan_confinement([_wall(end=(5.5, 0.0))], MP001)
    # 5.5 m with columns at most 3 m apart: one in the middle.
    assert [c.s for c in plain.castillos] == pytest.approx([0.0, 2.75, 5.5])
    by_hand = plan_confinement([_wall(end=(5.5, 0.0), extra_castillos=[2.5])], MP001)
    columns = {round(c.s, 6): c.reasons for c in by_hand.castillos}
    assert columns[2.5] == (lay.MANUAL,)
    # 2.5 and 3.0 left on each side: the spacing column is not needed any more.
    assert sorted(columns) == [0.0, 2.5, 5.5]
    assert by_hand.castillos[1].clauses == ()


def test_a_column_by_hand_must_be_on_the_wall() -> None:
    with pytest.raises(ValueError, match="outside the wall"):
        _wall(extra_castillos=[7.0])


def test_columns_by_hand_are_left_out_of_the_file_when_there_are_none() -> None:
    assert "extra_castillos" not in _wall().model_dump()
    assert _wall(extra_castillos=[1.0]).model_dump()["extra_castillos"] == [1.0]


def test_a_drawn_wall_reaches_the_next_storey() -> None:
    project = Project(ndm=3, ndf=6)
    assert default_wall_height(project, 0.0) == pytest.approx(2.7)
    project.storeys.extend(
        [Storey(id=1, name="1", elevation=3.0), Storey(id=2, name="2", elevation=5.8)]
    )
    assert default_wall_height(project, 0.0) == pytest.approx(3.0)
    assert default_wall_height(project, 3.0) == pytest.approx(2.8)
    assert default_wall_height(project, 5.8) == pytest.approx(2.7)


def test_a_drawn_wall_takes_the_last_thickness_in_the_project_units() -> None:
    project = Project(ndm=3, ndf=6)
    project.meta.units = UnitSystem.SI_MM_N
    assert default_wall_thickness(project) == pytest.approx(150.0)
    assert default_wall_height(project, 0.0) == pytest.approx(2700.0)
    project.masonry_walls.append(_wall(thickness=200.0, end=(6000.0, 0.0), height=2700.0))
    assert default_wall_thickness(project) == pytest.approx(200.0)
