"""Critical sections cut by openings, ACI 318-19 22.6.4.3."""

from __future__ import annotations

import pytest

from opensees_studio.core.design.slab_openings import _properties, section_with_openings
from opensees_studio.core.design.two_way_shear import critical_section

C, D, H = 400.0, 170.0, 200.0


def _box(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float]]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def test_an_opening_beside_the_column_takes_the_part_it_hides() -> None:
    # 300 wide, its near face 500 from the centre, centred on X: at the critical
    # section (285 from the centre) it hides 300 · 285/500.
    reduced = section_with_openings(C, C, D, H, [_box(500, -150, 800, 150)])
    assert reduced is not None
    side = C + D
    lost = 300.0 * (side / 2.0) / 500.0
    assert reduced.lost == pytest.approx(lost)
    assert reduced.along_x.b0 == pytest.approx(4 * side - lost)
    # The centroid moves away from the opening, by first moments.
    assert reduced.shift_x == pytest.approx(-lost * side / 2.0 / (4 * side - lost))
    assert reduced.shift_y == pytest.approx(0.0, abs=1e-9)
    # Jc about the new centroid: the full section's, moved, less the hidden piece.
    full = critical_section(C, C, D, "interior")
    e = reduced.shift_x
    expected = full.jc + 4 * side * D * e**2 - lost * D * (side / 2.0 - e) ** 2
    assert reduced.along_x.jc == pytest.approx(expected)


def test_an_opening_beyond_4h_has_no_effect() -> None:
    near, far = C / 2 + 4 * H - 1.0, C / 2 + 4 * H + 1.0
    assert section_with_openings(C, C, D, H, [_box(near, -150, near + 300, 150)]) is not None
    assert section_with_openings(C, C, D, H, [_box(far, -150, far + 300, 150)]) is None


def test_two_openings_that_hide_the_same_part_take_it_once() -> None:
    one = section_with_openings(C, C, D, H, [_box(500, -150, 800, 150)])
    both = section_with_openings(C, C, D, H, [_box(500, -150, 800, 150), _box(600, -100, 900, 100)])
    assert one is not None and both is not None
    assert both.lost == pytest.approx(one.lost)


def test_an_opening_at_a_corner_wraps_around_it() -> None:
    reduced = section_with_openings(C, C, D, H, [_box(300, 300, 600, 600)])
    assert reduced is not None
    # Seen from atan(300/600) to atan(600/300): half of each side beyond the corner.
    assert reduced.lost == pytest.approx(2 * (285.0 - 142.5))
    assert reduced.shift_x == pytest.approx(reduced.shift_y)


@pytest.mark.parametrize("free", [1, -1])
def test_edge_and_corner_columns_keep_their_closed_form_sides(free: int) -> None:
    """The sides the openings cut are those of the closed form of each position."""
    opening = _box(-150, 500, 150, 800) if free < 0 else _box(-150, -800, 150, -500)
    for x, y in (("edge", "edge_parallel"), ("corner", "corner")):
        reduced = section_with_openings(
            C, C, D, H, [opening], position_x=x, position_y=y, free_x=free, free_y=free
        )  # fmt: skip
        assert reduced is not None
        full = critical_section(C, C, D, x)
        assert reduced.along_x.b0 + reduced.lost == pytest.approx(full.b0)


def test_the_sides_without_openings_give_the_closed_form() -> None:
    s = (C + D) / 2.0
    interior = [((-s, -s), (s, -s)), ((s, -s), (s, s)), ((s, s), (-s, s)), ((-s, s), (-s, -s))]
    b0, centroid, jc = _properties(interior, D, 0)
    full = critical_section(C, C, D, "interior")
    assert (b0, centroid) == (pytest.approx(full.b0), pytest.approx(0.0, abs=1e-9))
    assert jc == pytest.approx(full.jc)
    edge = [((-s, -s), (C / 2, -s)), ((C / 2, s), (-s, s)), ((-s, s), (-s, -s))]
    b0, centroid, jc = _properties(edge, D, 0)
    full = critical_section(C, C, D, "edge")
    assert b0 == pytest.approx(full.b0) and jc == pytest.approx(full.jc)
    assert centroid + s == pytest.approx(full.c_ab)


def test_a_column_the_openings_surround_is_refused() -> None:
    ring = [_box(-900, 250, 900, 900), _box(-900, -900, 900, -250)]
    ring += [_box(250, -900, 900, 900), _box(-900, -900, -250, 900)]
    with pytest.raises(ValueError, match="nothing"):
        section_with_openings(C, C, D, H, ring)
