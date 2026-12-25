"""HL-93 lanes across a deck (core.bridges.lanes), against the one-line envelope."""

from __future__ import annotations

import itertools

import numpy as np
import pytest

from opensees_studio.core.bridges import aashto_lrfd as lrfd
from opensees_studio.core.bridges.lanes import (
    WHEEL_EDGE,
    WHEEL_SPACING,
    DeckLanes,
    Hl93Batch,
    band_weights,
    lever_weights,
)

FT = lrfd.FOOT


def _simple_moment_line(span: float, at: float, stops: int = 61) -> tuple[np.ndarray, np.ndarray]:
    x = np.linspace(0.0, span, stops)
    return x, np.where(x <= at, x * (span - at) / span, at * (span - x) / span)


@pytest.mark.parametrize("negative_moment", [False, True])
def test_the_batch_is_the_one_line_envelope(negative_moment: bool) -> None:
    rng = np.random.default_rng(7)
    d = np.linspace(0.0, 60.0, 33)
    lines = rng.normal(size=(12, d.size)).cumsum(axis=1) * 0.1
    lanes = rng.normal(size=(12, d.size))
    batch = Hl93Batch(d, im=0.33, negative_moment=negative_moment)
    high, low, high_by, low_by = batch.envelope(lines, lanes)
    for k in range(lines.shape[0]):
        one = lrfd.hl93_envelope(
            d, lines[k], im=0.33, negative_moment=negative_moment, lane_values=lanes[k]
        )
        assert high[k] == pytest.approx(one.maximum, rel=1e-12, abs=1e-6)
        assert low[k] == pytest.approx(one.minimum, rel=1e-12, abs=1e-6)
        assert (high_by[k], low_by[k]) == (one.governs_maximum, one.governs_minimum)


def test_lever_rule_weights() -> None:
    offsets = [0.0, 2.0, 4.0]
    assert lever_weights(offsets, 1.0) == pytest.approx([0.5, 0.5, 0.0])
    assert lever_weights(offsets, 3.5) == pytest.approx([0.0, 0.25, 0.75])
    # Past the outer stringer: the overhang lifts the next one.
    assert lever_weights(offsets, -1.0) == pytest.approx([1.5, -0.5, 0.0])
    assert sum(lever_weights(offsets, 5.3)) == pytest.approx(1.0)
    assert band_weights(offsets, 0.0, 4.0) == pytest.approx([0.25, 0.5, 0.25])
    assert band_weights(offsets, 0.5, 1.0) == pytest.approx([0.5, 0.5, 0.0])


def test_one_stringer_line_is_one_lane_times_1_2() -> None:
    x, line = _simple_moment_line(30.0, 15.0)
    deck = DeckLanes([0.0], -6.5 * FT, 6.5 * FT, x)
    env = deck.envelope(line[None, :])
    one = lrfd.hl93_envelope(x, line)
    assert deck.lanes == 1
    assert env.maximum == pytest.approx(1.2 * one.maximum, rel=1e-12)
    assert env.minimum == 0.0
    assert len(env.lanes_at_maximum) == 1


def test_a_lane_against_the_stringer_it_loads() -> None:
    """Only the left of two stringers answers: the lane hugs the left edge of a 12 ft roadway."""
    x, line = _simple_moment_line(30.0, 15.0)
    spacing = 8.0 * FT
    left, right = -2.0 * FT, 10.0 * FT  # one 12 ft lane, no room to slide
    deck = DeckLanes([0.0, spacing], left, right, x)
    env = deck.envelope(np.array([line, np.zeros_like(line)]))
    best = 0.0
    for wheel, band in ((WHEEL_EDGE, 0.0), (12.0 * FT - WHEEL_EDGE - WHEEL_SPACING, 2.0 * FT)):
        y = left + wheel
        share = 1.0 - (y + WHEEL_SPACING / 2.0) / spacing  # mean of the two wheels
        start, end = left + band, left + band + 10.0 * FT
        mean_y = (start + end) / 2.0
        lane_share = 1.0 - mean_y / spacing
        one = lrfd.hl93_envelope(x, share * line, lane_values=lane_share * line)
        best = max(best, one.maximum)
    assert env.maximum == pytest.approx(1.2 * best, rel=1e-12)
    assert env.lanes_at_maximum == pytest.approx((left,))


def test_every_lane_loaded_when_every_line_answers_alike() -> None:
    """Shares add to one, so k lanes give k m(k) times one lane: three lanes win (2.55)."""
    x, line = _simple_moment_line(30.0, 10.0)
    offsets = [i * 6.0 * FT for i in range(7)]
    deck = DeckLanes(offsets, -1.0 * FT, 37.0 * FT, x)
    env = deck.envelope(np.tile(line, (7, 1)))
    one = lrfd.hl93_envelope(x, line)
    assert deck.lanes == 3
    assert env.maximum == pytest.approx(3 * 0.85 * one.maximum, rel=1e-12)
    starts = sorted(env.lanes_at_maximum)
    assert len(starts) == 3
    assert all(b - a >= 12.0 * FT - 1e-9 for a, b in itertools.pairwise(starts))
    assert starts[0] >= -1.0 * FT - 1e-9 and starts[-1] + 12.0 * FT <= 37.0 * FT + 1e-9


def test_a_narrow_roadway_has_no_lane() -> None:
    x, _ = _simple_moment_line(30.0, 15.0)
    with pytest.raises(lrfd.AashtoError):
        DeckLanes([0.0, 1.0], 0.0, 3.0, x)
