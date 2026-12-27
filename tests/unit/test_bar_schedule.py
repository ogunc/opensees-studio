"""The pieces of beams and columns in the bending schedule: laps, hooks, added bars, ties."""

from __future__ import annotations

import itertools
from typing import Any

import pytest

from opensees_studio.core.design.rc_detail_model import RcColumnDetail
from opensees_studio.core.units import UnitSystem
from opensees_studio.services import bar_schedule as bs
from opensees_studio.services.bar_schedule_tables import bending_table, steel_table
from opensees_studio.services.drawings.rc_members import (
    BeamRun,
    ColumnType,
    ConcreteDrawing,
    Span,
    development,
)

BARS = {"φ10": 10.0, "φ16": 16.0, "φ20": 20.0, "φ25": 25.0}
Zones = tuple[tuple[int, str], tuple[int, str], tuple[int, str]]


def _drawing(special: bool = False) -> ConcreteDrawing:
    dev = {n: development(n, d, 28.0, 420.0, special) for n, d in BARS.items()}
    frame: Any = None
    return ConcreteDrawing([], [], 28.0, 420.0, special, dev, UnitSystem.SI_MM_N, frame)


def _run(spans: list[tuple[Zones, Zones]], length: float = 6000.0, **more: Any) -> BeamRun:
    made = [
        Span(k + 1, k * length, length, 500.0, 500.0, top, bottom, "φ10", 2, 100.0, 200.0, 1200.0, **more)
        for k, (top, bottom) in enumerate(spans)
    ]  # fmt: skip
    axes = [str(k) for k in range(len(spans) + 1)]
    return BeamRun("X", "A", "N1", 300.0, 600.0, 50.0, "V", made, axes, "V-1", ["EJE A", "EJE B"])


def _same(n: int, bar: str = "φ20") -> Zones:
    return ((n, bar), (n, bar), (n, bar))


def _of(pieces: list[bs.Piece], use: str) -> list[bs.Piece]:
    return [p for p in pieces if p.use == use]


def test_a_short_beam_has_one_bar_hooked_at_both_ends() -> None:
    pieces = bs.beam_pieces(_run([(_same(2), _same(3))]), _drawing(), 12000.0)
    assert [(p.use, p.n, p.a, p.b, p.hook_a, p.hook_b) for p in pieces] == [
        (bs.TOP, 2, -200.0, 6200.0, True, True),
        (bs.BOTTOM, 3, -200.0, 6200.0, True, True),
    ]
    assert pieces[0].shape().dims == (6400.0, 320.0)


@pytest.mark.parametrize("special", [False, True])
@pytest.mark.parametrize("stock", [6000.0, 9000.0, 12000.0])
def test_long_runs_are_lapped_where_allowed(special: bool, stock: float) -> None:
    run = _run([(_same(2), _same(2))] * 4)
    drawing = _drawing(special)
    dev = drawing.developments["φ20"]
    pieces = bs.beam_pieces(run, drawing, stock)
    for use, lap in ((bs.TOP, dev.lap_top), (bs.BOTTOM, dev.lap_bottom)):
        chain = _of(pieces, use)
        assert chain[0].hook_a and chain[-1].hook_b
        assert (chain[0].a, chain[-1].b) == (-200.0, 24200.0)
        assert all(p.shape().cut_length(20.0) <= stock for p in chain)
        for one, two in itertools.pairwise(chain):
            assert one.b - two.a == pytest.approx(lap)
            middle = (one.b + two.a) / 2.0
            if stock < 9000.0:
                continue  # 6 m bars cannot always reach a good place
            if use == bs.TOP:
                assert middle % 6000.0 == pytest.approx(3000.0)
            elif not special:
                assert middle % 6000.0 == pytest.approx(0.0)
            else:  # 2 h from the faces of the columns, 18.6.3.3
                assert two.a % 6000.0 >= 250.0 + 1200.0 - 1e-6
                assert one.b % 6000.0 <= 6000.0 - 250.0 - 1200.0 + 1e-6


def test_added_bars_over_a_support_are_one_piece() -> None:
    left: Zones = ((2, "φ20"), (2, "φ20"), (4, "φ20"))
    right: Zones = ((3, "φ20"), (2, "φ20"), (3, "φ20"))
    drawing = _drawing()
    pieces = bs.beam_pieces(_run([(left, _same(2)), (right, _same(2))]), drawing, 20000.0)
    added = _of(pieces, bs.TOP_ADDED)
    d = 600.0 - 50.0 - 10.0
    # One bar both spans need, one more of the left span developed past its face, one hooked.
    both, one, end = added
    assert (both.n, both.a, both.b) == (1, 6000.0 - 1500.0 - d, 6000.0 + 1500.0 + d)
    assert (one.n, one.a) == (1, 6000.0 - 1500.0 - d)
    assert one.b == 6000.0 - 250.0 + drawing.developments["φ20"].ld_top
    assert (end.n, end.hook_b, end.b) == (1, True, 12200.0)


def test_through_bars_that_stop_at_an_inner_support_are_developed() -> None:
    drawing = _drawing()
    pieces = bs.beam_pieces(
        _run([(_same(3), _same(2)), (_same(2), _same(2, "φ16"))]), drawing, 20000.0
    )
    top = _of(pieces, bs.TOP)
    assert [(p.n, p.b, p.hook_b) for p in top] == [
        (2, 12200.0, True),
        (1, 6000.0 - 250.0 + drawing.developments["φ20"].ld_top, False),
    ]
    first, second = _of(pieces, bs.BOTTOM)
    assert first.b == 6000.0 - 250.0 + drawing.developments["φ20"].ld_bottom
    assert second.a == 6000.0 + 250.0 - drawing.developments["φ16"].ld_bottom


def test_middle_and_side_bars() -> None:
    bottom: Zones = ((2, "φ20"), (4, "φ20"), (2, "φ20"))
    pieces = bs.beam_pieces(_run([(_same(2), bottom)], side=(1, "φ16")), _drawing(), 12000.0)
    (middle,) = _of(pieces, bs.BOTTOM_MIDDLE)
    assert (middle.n, middle.a, middle.b) == (2, 1500.0 - 540.0, 4500.0 + 540.0)
    (side,) = _of(pieces, bs.SIDE)
    assert side.n == 2  # one on each face


def test_stirrups_are_counted_and_closer_along_a_special_lap() -> None:
    plain = bs.stirrup_layout(5500.0, 100.0, 200.0, 1200.0)
    assert plain.end == 12 and plain.positions[0] == 50.0 and plain.positions[-1] == 5450.0
    gaps = [b - a for a, b in zip(plain.positions, plain.positions[1:], strict=False)]
    assert max(gaps) <= 200.0 + 1e-6
    lapped = bs.stirrup_layout(5500.0, 100.0, 200.0, 1200.0, [(2000.0, 3300.0)], 100.0)
    inside = [p for p in lapped.positions if 2000.0 - 1e-6 <= p <= 3300.0 + 1e-6]
    assert len(inside) == 14 and lapped.lap == (14, 100.0)
    gaps = [b - a for a, b in zip(lapped.positions, lapped.positions[1:], strict=False)]
    assert max(gaps) <= 200.0 + 1e-6 and min(gaps) > 0.0


def test_rows_count_every_member_of_the_type_and_add_up() -> None:
    run = _run([(_same(2), _same(3))])
    run.spans[0].legs = 4
    bars = bs.beam_bars_of(run, _drawing(), 12000.0)
    assert [r.mark for r in bars.rows] == ["V1-1", "V1-2", "V1-3", "V1-4"]
    top, _bottom, stirrup, leg = bars.rows
    assert (top.members, top.per_member, top.total) == (2, 2, 4)
    assert stirrup.shape.dims == (220.0, 520.0)  # 50 mm to the bars, 10 mm stirrup
    assert leg.total == 2 * stirrup.total and leg.shape.dims == (520.0,)
    assert top.mass == pytest.approx(4 * top.cut_length / 1000.0 * 2.466, rel=1e-3)
    schedule = bs.BarSchedule(bars.rows, 12000.0, [bs.BASIS])
    sizes = schedule.sizes()
    assert [s.bar for s in sizes] == ["φ10", "φ20"]
    assert sum(s.mass for s in sizes) == pytest.approx(schedule.mass)
    table = bending_table(schedule)
    assert len(table.rows) == 4 and all(len(r) == len(table.columns) for r in table.rows)
    totals = steel_table(schedule)
    assert totals.rows[-1][3] == pytest.approx(schedule.mass)


# ─────────────────────────── columns ───────────────────────────
def _storeys(
    drawing: ConcreteDrawing, bars: list[tuple[int, str]], height: float = 3500.0
) -> list[Any]:
    out = []
    for k, (n, bar) in enumerate(bars):
        detail = RcColumnDetail(
            element_id=k + 1, bar=bar, n_top=2, n_side=(n - 4) // 2, cover=50.0, spacing=200.0
        )
        ctype = ColumnType(f"C-{k + 1}", "C", 500.0, 500.0, detail, 50.0, elements=[k + 1])
        clear = height - 600.0
        lap = drawing.developments[bar].lap_bottom
        splice = k * height + ((clear - lap) / 2.0 if drawing.special else 0.0)
        out.append(bs._Storey(k + 1, ctype, n, bar, k * height, (k + 1) * height, clear, splice))
    return out


def _pieces(drawing: ConcreteDrawing, storeys: list[Any], base: float | None) -> list[bs.Piece]:
    return [
        p
        for strand in bs._strands(storeys, drawing, base, 50.0)
        for p in bs._column_pieces(strand, storeys, drawing, 12000.0)
    ]


def _bars_at(pieces: list[bs.Piece], z: float) -> int:
    return sum(p.n for p in pieces if p.a < z < p.b)


def test_a_column_is_one_piece_per_storey_from_the_footing() -> None:
    drawing = _drawing()
    lap = drawing.developments["φ20"].lap_bottom
    pieces = _pieces(drawing, _storeys(drawing, [(8, "φ20")] * 3), -900.0)
    assert [(p.a, p.b, p.hook_a, p.hook_b) for p in pieces] == [
        (-900.0, lap, True, False),
        (0.0, 3500.0 + lap, False, False),
        (3500.0, 7000.0 + lap, False, False),
        (7000.0, 10450.0, False, True),
    ]


def test_special_columns_lap_in_the_middle_half() -> None:
    drawing = _drawing(special=True)
    lap = drawing.developments["φ20"].lap_bottom
    pieces = _pieces(drawing, _storeys(drawing, [(8, "φ20")] * 2), -900.0)
    assert len(pieces) == 3
    for one, two in itertools.pairwise(pieces):
        assert one.b - two.a == pytest.approx(lap)
        assert (one.b + two.a) / 2.0 % 3500.0 == pytest.approx(1450.0)  # middle of 2.9 m


@pytest.mark.parametrize("special", [False, True])
@pytest.mark.parametrize(
    "bars",
    [
        [(12, "φ20"), (8, "φ20"), (8, "φ20")],
        [(8, "φ20"), (12, "φ20"), (8, "φ20")],
        [(8, "φ25"), (8, "φ20"), (12, "φ16")],
        [(8, "φ16"), (12, "φ25"), (8, "φ20")],
        [(12, "φ25"), (8, "φ16"), (8, "φ25")],
    ],
)
def test_every_section_has_at_least_the_designed_bars(
    special: bool, bars: list[tuple[int, str]]
) -> None:
    drawing = _drawing(special)
    pieces = _pieces(drawing, _storeys(drawing, bars), -900.0)
    for k, (n, _bar) in enumerate(bars):
        for part in (0.02, 0.3, 0.5, 0.8):
            assert _bars_at(pieces, k * 3500.0 + part * 2900.0) >= n
    assert all(p.shape().cut_length(p.diameter) <= 12000.0 for p in pieces)


def test_column_ties_along_the_height_and_through_the_joint() -> None:
    detail = RcColumnDetail(element_id=1, bar="φ20", n_top=3, n_side=1, cover=50.0, spacing=250.0)
    # 2900 / 250 → 12 along the height; 600 / 200 → 3 in the joint (15.7.1.4).
    assert bs.column_tie_count(2900.0, 600.0, detail, 1.0, 1000.0) == 15
    special = detail.model_copy(
        update={"spacing": 150.0, "spacing_end": 100.0, "end_length": 550.0}
    )
    layout = bs.stirrup_layout(2900.0, 100.0, 150.0, 550.0, [(950.0, 1950.0)], 100.0)
    count = bs.column_tie_count(2900.0, 600.0, special, 1.0, 1000.0)
    assert count == len(layout.positions) + 6
    assert count > bs.column_tie_count(2900.0, 600.0, special, 1.0, 2000.0)
