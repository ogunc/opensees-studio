"""The shapes a reinforcing bar is bent to, and the length to cut for each (ACI 318 25.3).

A bent bar is called by its **out-to-out** dimensions, as it is measured on the
bending table: ``A`` for the main leg, ``B`` for the leg of a 90° hook, ``A`` by
``B`` for a closed stirrup. The length to cut is measured along the bar's
centre line, so it is shorter than the sum of the dimensions: each bend turns on
the minimum inside diameter of Table 25.3.1 (main bars) or Table 25.3.2
(stirrups, ties and crossties), and a hook ends in the straight extension of the
same table.

Lengths are in millimetres. No Qt.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

STRAIGHT = "straight"
HOOKED = "hooked"
"""A 90° hook at one end."""
DOUBLE_HOOKED = "double_hooked"
"""A 90° hook at both ends, to the same side."""
STIRRUP = "stirrup"
"""A closed rectangular stirrup, tie or hoop with two 135° hooks at one corner."""
CROSSTIE = "crosstie"
"""One leg with a 135° hook at one end and a 90° hook at the other (25.3.5)."""
CIRCULAR = "circular"
"""A circular tie: its ends overlap 150 mm and are hooked 135° (25.7.2.4)."""
SPIRAL = "spiral"
KINDS = (STRAIGHT, HOOKED, DOUBLE_HOOKED, STIRRUP, CROSSTIE, CIRCULAR, SPIRAL)

NAMES = {
    STRAIGHT: "Straight",
    HOOKED: "90° hook at one end",
    DOUBLE_HOOKED: "90° hooks at both ends",
    STIRRUP: "Closed stirrup, 135° hooks",
    CROSSTIE: "Crosstie, 135° and 90° hooks",
    CIRCULAR: "Circular tie, 135° hooks",
    SPIRAL: "Spiral",
}

CIRCULAR_OVERLAP = 150.0
"""25.7.2.4: the ends of a circular tie overlap at least this."""
SPIRAL_EXTRA_TURNS = 3.0
"""25.7.3.4: one and a half extra turns at each end of a spiral."""
STEEL_DENSITY = 7.85e-6
"""kg/mm³."""
CUT_STEP = 10.0
"""The length to cut is rounded up to this many millimetres."""

_SLACK = 0.4
"""mm: a metric bar and the US bar it stands for (φ16 and #5, φ25 and #8) share a row."""


def main_bend(diameter: float) -> float:
    """Minimum inside bend diameter of a main bar (Table 25.3.1)."""
    if diameter <= 25.4 + _SLACK:
        return 6.0 * diameter
    if diameter <= 36.0 + _SLACK:
        return 8.0 * diameter
    return 10.0 * diameter


def tie_bend(diameter: float) -> float:
    """Minimum inside bend diameter of a stirrup, tie, hoop or crosstie (Table 25.3.2)."""
    return (4.0 if diameter <= 16.0 + _SLACK else 6.0) * diameter


def tie_extension(diameter: float, angle: float = 135.0) -> float:
    """Straight extension of a stirrup hook: 6 db ≥ 75 mm; 12 db at 90° over φ16 (Table 25.3.2)."""
    if angle < 135.0 and diameter > 16.0 + _SLACK:
        return 12.0 * diameter
    return max(6.0 * diameter, 75.0)


def _arc(angle: float, bend: float, diameter: float) -> float:
    return math.radians(angle) * (bend + diameter) / 2.0


def bend_deduction(bend: float, diameter: float) -> float:
    """What a 90° bend takes off the sum of the two out-to-out dimensions it joins."""
    return 2.0 * (bend / 2.0 + diameter) - _arc(90.0, bend, diameter)


def hook_leg(diameter: float) -> float:
    """Out-to-out leg of a standard 90° hook: the bend, the bar and 12 db (Table 25.3.1)."""
    return _up(main_bend(diameter) / 2.0 + diameter + 12.0 * diameter, 10.0)


def _up(value: float, step: float) -> float:
    return math.ceil(value / step - 1e-6) * step


@dataclass(frozen=True)
class BarShape:
    """A shape and its out-to-out dimensions, mm (see :data:`DIMENSIONS`)."""

    kind: str
    dims: tuple[float, ...]

    def cut_length(self, diameter: float) -> float:
        """Along the centre line, rounded up to :data:`CUT_STEP`."""
        return _up(self.developed_length(diameter), CUT_STEP)

    def developed_length(self, diameter: float) -> float:
        d = diameter
        if self.kind == STRAIGHT:
            return self.dims[0]
        if self.kind in (HOOKED, DOUBLE_HOOKED):
            hooks = 1 if self.kind == HOOKED else 2
            a, b = self.dims
            return a + hooks * (b - bend_deduction(main_bend(d), d))
        bend = tie_bend(d)
        corner = bend / 2.0 + d
        """From the outside of a leg to where its straight part begins."""
        hook135 = _arc(135.0, bend, d) + tie_extension(d)
        if self.kind == STIRRUP:
            a, b = self.dims
            return 2.0 * (a + b) - 3.0 * bend_deduction(bend, d) - 2.0 * corner + 2.0 * hook135
        if self.kind == CROSSTIE:
            hook90 = _arc(90.0, bend, d) + tie_extension(d, 90.0)
            return self.dims[0] - 2.0 * corner + hook135 + hook90
        if self.kind == CIRCULAR:
            return math.pi * (self.dims[0] - d) + CIRCULAR_OVERLAP + 2.0 * hook135
        if self.kind == SPIRAL:
            across, pitch, height = self.dims
            turns = height / pitch + SPIRAL_EXTRA_TURNS
            return turns * math.hypot(math.pi * (across - d), pitch)
        raise ValueError(f"{self.kind!r} is not a bar shape.")

    def extension(self, diameter: float) -> float | None:
        """The straight extension of the 135° hooks, for the shapes that have them."""
        return tie_extension(diameter) if self.kind in (STIRRUP, CROSSTIE, CIRCULAR) else None


def mass_per_metre(diameter: float) -> float:
    """kg/m of a bar of nominal ``diameter`` mm."""
    return math.pi * diameter**2 / 4.0 * STEEL_DENSITY * 1000.0


@dataclass(frozen=True)
class Sketch:
    """How a shape is drawn in a box 100 wide and 40 high: not to scale."""

    lines: tuple[tuple[tuple[float, float], ...], ...]
    labels: tuple[tuple[str, float, float], ...]
    """(letter, x, y) of each dimension of :attr:`BarShape.dims`."""


def _circle(cx: float, cy: float, r: float) -> tuple[tuple[float, float], ...]:
    steps = 24
    return tuple(
        (
            cx + r * math.cos(2.0 * math.pi * k / steps),
            cy + r * math.sin(2.0 * math.pi * k / steps),
        )
        for k in range(steps + 1)
    )


SKETCHES: dict[str, Sketch] = {
    STRAIGHT: Sketch((((5, 20), (95, 20)),), (("A", 50, 28),)),
    HOOKED: Sketch((((14, 6), (14, 30), (95, 30)),), (("A", 55, 22), ("B", 6, 18))),
    DOUBLE_HOOKED: Sketch((((14, 6), (14, 30), (86, 30), (86, 6)),), (("A", 50, 22), ("B", 6, 18))),
    STIRRUP: Sketch(
        (((38, 24), (30, 32), (30, 6), (70, 6), (70, 36), (30, 36), (30, 32), (30, 36), (42, 28)),),
        (("A", 50, 13), ("B", 78, 20)),
    ),
    CROSSTIE: Sketch((((26, 20), (14, 30), (86, 30), (86, 18)),), (("A", 50, 22),)),
    CIRCULAR: Sketch(
        (_circle(50, 20, 16), ((50, 36), (44, 26)), ((56, 35), (52, 25))), (("A", 50, 16),)
    ),
    SPIRAL: Sketch(
        (((20, 6), (80, 12), (20, 18), (80, 24), (20, 30), (80, 36)),),
        (("A", 50, 2), ("B", 88, 18), ("C", 11, 20)),
    ),
}


@dataclass(frozen=True)
class StockOrder:
    """The commercial bars to buy of one size."""

    pieces: int
    """Commercial bars."""
    cut: float
    """Sum of the lengths cut from them, mm."""
    longer: int
    """Pieces longer than a commercial bar: not in the count."""

    def waste(self, stock: float) -> float:
        """Fraction of the bought length that is left over."""
        bought = self.pieces * stock
        return 1.0 - self.cut / bought if bought > 0.0 else 0.0


def stock_order(lengths: Iterable[tuple[float, int]], stock: float) -> StockOrder:
    """How many bars of length ``stock`` give the ``(length, count)`` pieces.

    First fit, longest pieces first: each piece goes to the first commercial bar
    with room for it. It is a cutting plan that can be done, not always the best.
    """
    bins: list[tuple[float, int]] = []
    """(what is left, how many bars are cut alike)."""
    cut = 0.0
    longer = 0
    for length, count in sorted(lengths, reverse=True):
        if length <= 0.0 or count <= 0:
            continue
        if length > stock + 1e-6:
            longer += count
            continue
        cut += length * count
        left = count
        after: list[tuple[float, int]] = []
        for room, bars in bins:
            each = math.floor(room / length + 1e-9)
            if left == 0 or each == 0:
                after.append((room, bars))
                continue
            full = min(bars, left // each)
            if full:
                after.append((room - each * length, full))
                left -= full * each
            rest = bars - full
            if rest and left:  # fewer than `each` pieces are left: one more bar takes them
                after.append((room - left * length, 1))
                left, rest = 0, rest - 1
            if rest:
                after.append((room, rest))
        each = math.floor(stock / length + 1e-9)
        if left:
            full, rest = divmod(left, each)
            if full:
                after.append((stock - each * length, full))
            if rest:
                after.append((stock - rest * length, 1))
        bins = after
    return StockOrder(sum(bars for _room, bars in bins), cut, longer)


__all__ = [
    "CIRCULAR",
    "CROSSTIE",
    "DOUBLE_HOOKED",
    "HOOKED",
    "KINDS",
    "NAMES",
    "SKETCHES",
    "SPIRAL",
    "STIRRUP",
    "STRAIGHT",
    "BarShape",
    "Sketch",
    "StockOrder",
    "bend_deduction",
    "hook_leg",
    "main_bend",
    "mass_per_metre",
    "stock_order",
    "tie_bend",
    "tie_extension",
]
