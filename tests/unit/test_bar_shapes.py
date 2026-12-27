"""Cut lengths of bent bars (ACI 318 Tables 25.3.1 and 25.3.2) and the commercial bars to buy."""

from __future__ import annotations

import itertools
import math

import pytest

from opensees_studio.core.design.bar_shapes import (
    CIRCULAR,
    CROSSTIE,
    DOUBLE_HOOKED,
    HOOKED,
    KINDS,
    NAMES,
    SKETCHES,
    SPIRAL,
    STIRRUP,
    STRAIGHT,
    BarShape,
    hook_leg,
    main_bend,
    mass_per_metre,
    stock_order,
    tie_bend,
    tie_extension,
)


def test_bends_and_extensions_are_those_of_the_code_tables() -> None:
    assert [main_bend(d) / d for d in (10.0, 25.0, 28.0, 36.0, 43.0)] == [6, 6, 8, 8, 10]
    assert [tie_bend(d) / d for d in (10.0, 16.0, 20.0, 25.0)] == [4, 4, 6, 6]
    assert tie_extension(10.0) == 75.0
    assert tie_extension(16.0) == 96.0
    assert tie_extension(20.0, 90.0) == 240.0


def _centre_line(points: list[tuple[float, float]], radius: float) -> float:
    """Length of a polyline whose corners are turned on ``radius`` (to the centre line)."""
    total = sum(math.dist(p, q) for p, q in itertools.pairwise(points))
    for a, b, c in zip(points, points[1:], points[2:], strict=False):
        u = (a[0] - b[0], a[1] - b[1])
        v = (c[0] - b[0], c[1] - b[1])
        inner = math.acos((u[0] * v[0] + u[1] * v[1]) / (math.hypot(*u) * math.hypot(*v)))
        total += radius * (math.pi - inner) - 2.0 * radius / math.tan(inner / 2.0)
    return total


def test_hooked_bars_measure_the_centre_line() -> None:
    d = 20.0
    r = (main_bend(d) + d) / 2.0  # 70 mm
    leg = 320.0
    assert hook_leg(d) == leg  # 3 db + db + 12 db
    one = _centre_line([(d / 2, -leg), (d / 2, -d / 2), (3000.0, -d / 2)], r)
    assert BarShape(HOOKED, (3000.0, leg)).developed_length(d) == pytest.approx(one)
    two = _centre_line(
        [(d / 2, -leg), (d / 2, -d / 2), (3000.0 - d / 2, -d / 2), (3000.0 - d / 2, -leg)], r
    )
    assert BarShape(DOUBLE_HOOKED, (3000.0, leg)).developed_length(d) == pytest.approx(two)
    assert BarShape(HOOKED, (3000.0, leg)).cut_length(d) == math.ceil(one / 10.0) * 10.0


def test_a_stirrup_measures_the_centre_line() -> None:
    d, a, b = 10.0, 170.0, 520.0
    r = (tie_bend(d) + d) / 2.0  # 25 mm
    # Straight parts of the four sides, three 90° turns, two 135° turns and two extensions.
    sides = 2.0 * (a - 60.0) + 2.0 * (b - 60.0)
    expected = sides + 3.0 * math.pi / 2.0 * r + 2.0 * (0.75 * math.pi * r + 75.0)
    shape = BarShape(STIRRUP, (a, b))
    assert shape.developed_length(d) == pytest.approx(expected)
    assert shape.cut_length(d) == 1530.0
    tie = (520.0 - 60.0) + (0.75 + 0.5) * math.pi * r + 150.0
    assert BarShape(CROSSTIE, (520.0,)).developed_length(d) == pytest.approx(tie)


def test_round_ties_and_spirals() -> None:
    d = 10.0
    hooks = 2.0 * (0.75 * math.pi * 25.0 + 75.0)
    ring = math.pi * 390.0 + 150.0 + hooks
    assert BarShape(CIRCULAR, (400.0,)).developed_length(d) == pytest.approx(ring)
    turns = 3000.0 / 75.0 + 3.0  # one and a half more at each end, 25.7.3.4
    spiral = turns * math.hypot(math.pi * 390.0, 75.0)
    assert BarShape(SPIRAL, (400.0, 75.0, 3000.0)).developed_length(d) == pytest.approx(spiral)


def test_nominal_masses() -> None:
    # ASTM A615/A706: #5 1.552 kg/m, #8 3.973 kg/m.
    assert mass_per_metre(15.875) == pytest.approx(1.552, rel=2e-3)
    assert mass_per_metre(25.4) == pytest.approx(3.973, rel=2e-3)


def test_every_shape_has_a_name_and_a_sketch() -> None:
    assert set(NAMES) == set(SKETCHES) == set(KINDS)
    for kind, letters in ((STRAIGHT, "A"), (HOOKED, "AB"), (STIRRUP, "AB"), (SPIRAL, "ABC")):
        assert "".join(letter for letter, _x, _y in SKETCHES[kind].labels) == letters


def test_commercial_bars_first_fit() -> None:
    # 10 of 7 m and 10 of 5 m: each 12 m bar gives one of each.
    order = stock_order([(5000.0, 10), (7000.0, 10)], 12000.0)
    assert (order.pieces, order.longer) == (10, 0)
    assert order.waste(12000.0) == pytest.approx(0.0)
    # 7 pieces of 4 m: three a bar, and one more bar with the last.
    assert stock_order([(4000.0, 7)], 12000.0).pieces == 3
    # The offcut of a 9 m piece takes one of 3 m; the other four need another bar.
    order = stock_order([(9000.0, 1), (3000.0, 5)], 12000.0)
    assert order.pieces == 2 and order.cut == 24000.0
    assert stock_order([(13000.0, 2), (6000.0, 1)], 12000.0).longer == 2
    assert stock_order([], 12000.0).waste(12000.0) == 0.0


def test_commercial_bars_match_a_piece_by_piece_first_fit() -> None:
    pieces = [(4100.0, 7), (2270.0, 30), (10890.0, 5), (1530.0, 113), (5050.0, 11)]
    rooms: list[float] = []
    for length, count in sorted(pieces, reverse=True):
        for _ in range(count):
            at = next((k for k, room in enumerate(rooms) if room >= length), None)
            if at is None:
                rooms.append(12000.0 - length)
            else:
                rooms[at] -= length
    order = stock_order(pieces, 12000.0)
    assert order.pieces == len(rooms)
    assert order.cut == sum(length * count for length, count in pieces)
