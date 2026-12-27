"""HL-93 lanes placed across a deck, on the influence lines of its stringer lines.

A deck of stringers carries a wheel at ``y`` (across the bridge) to the two
stringers beside it by the lever rule: the slab is taken as simply supported
between stringers and as a cantilever past the outer ones (AASHTO LRFD
4.6.2.2.1 and 4.6.2.4, the lever rule a truss bridge may use). So the
influence line of a load at ``y`` is the stringer lines' lines weighted by
:func:`lever_weights`, linear between stringers and extrapolated past the
outer ones.

:class:`DeckLanes` puts the HL-93 load of Art. 3.6.1.3.1 in design lanes of
Art. 3.6.1.1.1 across the roadway:

* a lane of 12 ft (or half a roadway of 20 to 24 ft), inside the roadway;
* the truck or tandem with its wheels 6 ft apart (Fig. 3.6.1.2.2-1) and no
  wheel centre closer than 2 ft to the edge of its lane (3.6.1.3.1), tried
  against either edge of the lane;
* the lane load spread over 10 ft (3.6.1.2.4), against the same edge;
* one to every design lane loaded, anywhere on the roadway without overlapping,
  times the multiple presence factor ``m`` of Table 3.6.1.1.2-1.

The lanes slide in steps of at most 1 ft from either edge of the roadway.
Each lane takes its own worst vehicle and longitudinal position, as each lane
is loaded independently.

:class:`Hl93Batch` is :func:`core.bridges.aashto_lrfd.hl93_envelope` for many
lines at once (the same vehicles, positions and lane integral, in arrays),
which is what makes the lanes affordable for every member of a model.

Pure: no Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from opensees_studio.core.bridges import aashto_lrfd as lrfd

#: Transverse spacing of the wheels of the truck and tandem (Fig. 3.6.1.2.2-1).
WHEEL_SPACING = 6.0 * lrfd.FOOT
#: Least distance from a wheel centre to the edge of its design lane (3.6.1.3.1).
WHEEL_EDGE = 2.0 * lrfd.FOOT
#: Largest step the lanes slide by across the roadway.
LANE_STEP = 1.0 * lrfd.FOOT


def lever_weights(offsets: Sequence[float] | np.ndarray, y: float) -> np.ndarray:
    """Share of a unit load at ``y`` taken by each stringer line at ``offsets`` (sorted).

    Linear between neighbours (a slab span hinged at the stringers), and the
    outer bay's line extrapolated past the outer stringers (the overhang).
    """
    o = np.asarray(offsets, dtype=float)
    n = o.size
    if n == 1:
        return np.ones(1)
    k = int(np.clip(np.searchsorted(o, y, side="right") - 1, 0, n - 2))
    t = (y - o[k]) / (o[k + 1] - o[k])
    w = np.zeros(n)
    w[k], w[k + 1] = 1.0 - t, t
    return w


def band_weights(offsets: Sequence[float] | np.ndarray, start: float, width: float) -> np.ndarray:
    """Average of :func:`lever_weights` over ``[start, start + width]`` (a load spread over it)."""
    o = np.asarray(offsets, dtype=float)
    end = start + width
    ys = np.unique(np.concatenate([[start, end], o[(o > start) & (o < end)]]))
    ws = np.array([lever_weights(o, float(y)) for y in ys])
    return np.asarray(np.trapezoid(ws, ys, axis=0), dtype=float) / width


# ------------------------------------------------------------------- batches
@dataclass(frozen=True)
class Placement:
    """Every position of one vehicle, both ways: where its axles stand on the line."""

    name: str
    factor: float
    """0.9 for two trucks (3.6.1.3.1), 1 otherwise."""
    loads: np.ndarray  # (axles,)
    index: np.ndarray  # (positions, axles): stop before the axle
    t: np.ndarray  # (positions, axles): fraction to the next stop
    inside: np.ndarray  # (positions, axles): the axle is on the line


def _fronts(stops: np.ndarray, offsets: np.ndarray) -> np.ndarray:
    """Front-axle positions with an axle on a stop.

    The response is linear in the front's position between them, so its
    extremes are there: ``core.influence._sweep`` adds evenly spaced samples
    too, which cannot beat them.
    """
    return np.unique(np.concatenate([stops + offset for offset in offsets]))


def place_vehicle(
    distances: np.ndarray, name: str, factor: float, axles: Sequence[lrfd.Axle]
) -> Placement:
    """Where every axle of ``axles`` stands at every front position, both ways."""
    d = distances
    length = float(d[-1])
    loads = np.array([a.load for a in axles])
    offsets = np.array([a.offset for a in axles])
    ahead = _fronts(d, offsets)[:, None] - offsets[None, :]
    # Travelling the other way: the scalar sweeps the mirrored line.
    back = _fronts(d[-1] - d[::-1], offsets)[:, None] - offsets[None, :]
    at = np.concatenate([ahead, back])
    x = np.concatenate([ahead, length - back])
    inside = (at >= 0.0) & (at <= length)
    index = np.clip(np.searchsorted(d, x, side="right") - 1, 0, d.size - 2)
    t = (x - d[index]) / (d[index + 1] - d[index])
    return Placement(name, factor, loads, index, t, inside)


class Hl93Batch:
    """The HL-93 extremes of :func:`aashto_lrfd.hl93_envelope` for many lines on the same stops.

    The vehicles, the rear spacings, the two trucks of ``negative_moment``,
    the front positions and the lane integral are those of the scalar
    function; only the line changes from row to row, so where every axle
    stands is worked out once.
    """

    def __init__(
        self,
        distances: Sequence[float] | np.ndarray,
        *,
        im: float = 0.33,
        negative_moment: bool = False,
        rear_steps: int = 17,
    ) -> None:
        d = np.asarray(distances, dtype=float)
        if d.size < 2 or np.any(np.diff(d) <= 0.0):
            raise lrfd.AashtoError("an influence line needs two or more stops, in order")
        self.distances = d
        self.im = im
        vehicles: list[tuple[str, float, tuple[lrfd.Axle, ...]]] = [
            ("truck", 1.0, lrfd.design_truck(float(s)))
            for s in np.linspace(lrfd.TRUCK_REAR_MIN, lrfd.TRUCK_REAR_MAX, max(rear_steps, 1))
        ]
        vehicles.append(("tandem", 1.0, lrfd.DESIGN_TANDEM))
        if negative_moment:
            length = float(d[-1] - d[0])
            reach = lrfd.design_truck(lrfd.TRUCK_REAR_MIN)[-1].offset
            gaps = np.linspace(lrfd.DUAL_TRUCK_GAP, max(lrfd.DUAL_TRUCK_GAP, length - reach), 25)
            vehicles += [
                ("dual trucks", lrfd.DUAL_TRUCK_FACTOR, lrfd.dual_trucks(float(g))) for g in gaps
            ]
        self._placements = [self._place(name, f, axles) for name, f, axles in vehicles]

    def _place(self, name: str, factor: float, axles: tuple[lrfd.Axle, ...]) -> Placement:
        return place_vehicle(self.distances, name, factor, axles)

    def _lane(self, lines: np.ndarray, sign: float) -> np.ndarray:
        """``∫ w η dx`` over the part of each line of ``sign`` (exact for a piecewise-linear line)."""
        y0, y1 = sign * lines[:, :-1], sign * lines[:, 1:]
        dx = np.diff(self.distances)[None, :]
        both = (y0 >= 0.0) & (y1 >= 0.0)
        mixed = (y0 * y1) < 0.0
        high = np.maximum(y0, y1)
        span = np.where(mixed, np.abs(y0) + np.abs(y1), 1.0)
        area = np.where(both, (y0 + y1) / 2.0, np.where(mixed, high * high / (2.0 * span), 0.0))
        return sign * lrfd.LANE_LOAD * np.sum(area * dx, axis=1)

    def envelope(
        self, lines: np.ndarray, lane_lines: np.ndarray | None = None
    ) -> tuple[np.ndarray, np.ndarray, list[str], list[str]]:
        """Maximum and minimum of each row of ``lines`` (one lane, no ``m``) and the vehicles.

        ``lane_lines`` (same shape) is what the lane load acts on, ``lines``
        by default.
        """
        v = np.atleast_2d(np.asarray(lines, dtype=float))
        w = v if lane_lines is None else np.atleast_2d(np.asarray(lane_lines, dtype=float))
        if v.shape[1] != self.distances.size or w.shape != v.shape:
            raise lrfd.AashtoError("one value per stop on every line")
        out: list[tuple[np.ndarray, list[str]]] = []
        for sign in (1.0, -1.0):
            lane = self._lane(w, sign)
            effects = []
            for p in self._placements:
                left = v[:, p.index]
                right = v[:, p.index + 1]
                eta = (1.0 - p.t) * left + p.t * right
                kept = np.where(sign * eta > 0.0, eta, 0.0) * p.inside
                total = kept @ p.loads
                axle = total.max(axis=1) if sign > 0 else total.min(axis=1)
                effects.append(p.factor * ((1.0 + self.im) * axle + lane))
            table = np.column_stack(effects)
            pick = np.argmax(sign * table, axis=1)
            best = table[np.arange(table.shape[0]), pick]
            beats = sign * best > 0.0
            names = [
                self._placements[int(k)].name if b else "truck"
                for k, b in zip(pick, beats, strict=True)
            ]
            out.append((np.where(beats, best, 0.0), names))
        return out[0][0], out[1][0], out[0][1], out[1][1]


# --------------------------------------------------------------------- lanes
@dataclass(frozen=True)
class DeckEnvelope:
    """HL-93 extremes of one response with the lanes placed across the deck."""

    maximum: float
    minimum: float
    """Both with ``m`` and IM, as many lanes loaded as is worst."""
    lanes_at_maximum: tuple[float, ...]
    """Left edges (``y``) of the loaded lanes, empty when no lane adds."""
    lanes_at_minimum: tuple[float, ...]
    vehicle_at_maximum: str
    vehicle_at_minimum: str


class DeckLanes:
    """Design lanes of a roadway from ``left`` to ``right`` over stringer lines at ``offsets``.

    ``distances`` are the stops of the stringer lines' influence lines (all
    the same). Lengths in metres, forces in newtons per unit of the lines.
    """

    def __init__(
        self,
        offsets: Sequence[float],
        left: float,
        right: float,
        distances: Sequence[float] | np.ndarray,
        *,
        im: float = 0.33,
        negative_moment: bool = False,
    ) -> None:
        o = np.asarray(offsets, dtype=float)
        if o.size < 1 or np.any(np.diff(o) <= 0.0):
            raise lrfd.AashtoError("the stringer lines must be in order across the deck")
        if right <= left:
            raise lrfd.AashtoError("the roadway's right edge must be right of its left edge")
        self.offsets = o
        self.left, self.right = float(left), float(right)
        self.lanes, self.lane_width = lrfd.design_lanes(self.right - self.left)
        width = self.lane_width
        steps = max(1, math.ceil(width / LANE_STEP - 1e-9))
        self.step = width / steps
        self.spacing = steps  # grid steps from one lane to the next
        count = math.floor((self.right - self.left - width) / self.step + 1e-9) + 1
        from_left = [self.left + j * self.step for j in range(count)]
        from_right = [self.right - width - j * self.step for j in range(count)][::-1]
        self.grids = [from_left, from_right]
        starts = sorted({round(s, 12) for grid in self.grids for s in grid})
        self._column = {s: k for k, s in enumerate(starts)}
        wheel_far = max(WHEEL_EDGE, width - WHEEL_EDGE - WHEEL_SPACING)
        loaded = min(lrfd.LOADED_WIDTH, width)
        wheels, bands = [], []
        for s in starts:
            # Wheels and lane load against the lane's left edge, then its right.
            for wheel, band in ((WHEEL_EDGE, 0.0), (wheel_far, width - loaded)):
                y = s + wheel
                wheels.append((lever_weights(o, y) + lever_weights(o, y + WHEEL_SPACING)) / 2.0)
                bands.append(band_weights(o, s + band, loaded))
        self._wheels = np.array(wheels)
        self._bands = np.array(bands)
        self._batch = Hl93Batch(distances, im=im, negative_moment=negative_moment)

    def envelope(self, stringer_lines: np.ndarray) -> DeckEnvelope:
        """The worst lanes for a response whose line under stringer line ``j`` is row ``j``."""
        lines = np.asarray(stringer_lines, dtype=float)
        if lines.shape[0] != self.offsets.size:
            raise lrfd.AashtoError("one influence line per stringer line")
        high, low, high_by, low_by = self._batch.envelope(self._wheels @ lines, self._bands @ lines)
        # Each lane start: the worse of its two edges.
        high2 = high.reshape(-1, 2)
        low2 = low.reshape(-1, 2)
        hi_pick = np.argmax(high2, axis=1)
        lo_pick = np.argmin(low2, axis=1)
        e_high = high2[np.arange(len(high2)), hi_pick]
        e_low = low2[np.arange(len(low2)), lo_pick]
        best_high: tuple[float, tuple[float, ...], str] = (0.0, (), "truck")
        best_low: tuple[float, tuple[float, ...], str] = (0.0, (), "truck")
        for grid in self.grids:
            cols = [self._column[round(s, 12)] for s in grid]
            for sign, values, picks, names in (
                (1.0, e_high, hi_pick, high_by),
                (-1.0, e_low, lo_pick, low_by),
            ):
                for k, total, chosen in self._place_lanes(sign * values[cols]):
                    value = sign * total * lrfd.multiple_presence(k)
                    current = best_high if sign > 0 else best_low
                    if sign * value > sign * current[0] + 1e-12 * abs(current[0]):
                        first = cols[chosen[0]]
                        vehicle = names[2 * first + int(picks[first])]
                        result = (value, tuple(grid[j] for j in chosen), vehicle)
                        if sign > 0:
                            best_high = result
                        else:
                            best_low = result
        return DeckEnvelope(
            maximum=best_high[0],
            minimum=best_low[0],
            lanes_at_maximum=best_high[1],
            lanes_at_minimum=best_low[1],
            vehicle_at_maximum=best_high[2],
            vehicle_at_minimum=best_low[2],
        )

    def _place_lanes(self, gains: np.ndarray) -> list[tuple[int, float, list[int]]]:
        """For 1 to :attr:`lanes` lanes: the largest sum of ``gains`` at starts a lane apart."""
        n, gap = gains.size, self.spacing
        out = []
        # best[k][j]: largest sum of k lanes starting at j or later.
        previous = np.zeros(n + gap + 1)
        choice: list[np.ndarray] = []
        tables: list[np.ndarray] = []
        for _k in range(1, self.lanes + 1):
            best = np.full(n + gap + 1, -np.inf)
            take = np.zeros(n + gap + 1, dtype=bool)
            for j in range(n - 1, -1, -1):
                with_lane = gains[j] + previous[j + gap] if j + gap <= n + gap else -np.inf
                if with_lane > best[j + 1]:
                    best[j], take[j] = with_lane, True
                else:
                    best[j] = best[j + 1]
            tables.append(best)
            choice.append(take)
            previous = best
        for k in range(1, self.lanes + 1):
            if not np.isfinite(tables[k - 1][0]):
                break
            chosen: list[int] = []
            j, left = 0, k
            while left > 0:
                if choice[left - 1][j]:
                    chosen.append(j)
                    j += gap
                    left -= 1
                else:
                    j += 1
            out.append((k, float(tables[k - 1][0]), chosen))
        return out
