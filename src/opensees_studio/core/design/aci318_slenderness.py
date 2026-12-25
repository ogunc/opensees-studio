"""Slender columns by moment magnification, ACI 318-19 6.6.4 (same values in 318-25).

* **Sway** (6.6.4.6): the moments of the loads that move the storey sideways grow by
  ``δs = 1 / (1 - Q)`` with ``Q = ΣPu Δo / (Vus lc)`` (6.6.4.4.1). A storey with
  ``Q ≤ 0.05`` is nonsway (6.6.4.3b) and needs none. The formula holds up to ``δs =
  1.5``; beyond it a second-order analysis is needed (6.6.4.6.2).
* **Along the length** (6.6.4.5): ``Mc = δ M2`` with ``δ = Cm / (1 - Pu / 0.75 Pc)``,
  ``Pc = π² (EI)eff / (k lu)²`` and ``k = 1`` (6.6.4.4.3), M2 no less than ``Pu (15 mm +
  0.03 h)`` about each axis, one at a time (6.6.4.5.4). It is neglected when ``lu / r ≤
  34 + 12 M1/M2 ≤ 40`` (6.2.5.1b).

``M1/M2`` is negative in single curvature. No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

#: 6.6.4.3(b): a storey with a smaller stability index is nonsway.
NONSWAY_Q = 0.05
#: 6.6.4.6.2: the largest δs that 1 / (1 - Q) may give.
SWAY_LIMIT = 1.5
#: 6.2.5.3: second-order over first-order moments.
SECOND_ORDER_LIMIT = 1.4


def stability_index(pu: float, drift: float, shear: float, height: float) -> float:
    """``Q`` of a storey (6.6.4.4.1): its factored load, and the drift ``shear`` gives it."""
    return max(0.0, pu) * abs(drift / shear) / height if shear else 0.0


def sway_magnifier(q: float) -> float:
    """``δs`` (6.6.4.6.2a): 1 in a nonsway storey, infinite in an unstable one."""
    if q <= NONSWAY_Q:
        return 1.0
    return 1.0 / (1.0 - q) if q < 1.0 else math.inf


def stiffness_with_bars(ec: float, ig: float, es: float, ise: float, beta: float) -> float:
    """``(EI)eff`` of 6.6.4.4.4(b)."""
    return (0.2 * ec * ig + es * ise) / (1.0 + beta)


def effective_stiffness(
    ec: float, ig: float, beta: float, es: float = 0.0, ise: float = 0.0
) -> float:
    """``(EI)eff``: the larger of 6.6.4.4.4(a) and (b), as the section allows any of them."""
    return max(0.4 * ec * ig / (1.0 + beta), stiffness_with_bars(ec, ig, es, ise, beta))


def critical_load(ei: float, length: float) -> float:
    """``Pc`` with ``k = 1`` (6.6.4.4.2)."""
    return math.pi**2 * ei / length**2


@dataclass(frozen=True)
class AxisMagnifier:
    """The second-order effect along the length about one axis."""

    slender: bool
    ratio: float
    """``lu / r``."""
    limit: float
    m1: float
    m2: float
    m2_min: float
    pc: float
    cm: float
    delta: float
    """``δ``: 1 when the column is not slender, infinite at the critical load."""

    @property
    def design_moment(self) -> float:
        """``Mc`` (6.6.4.5.1)."""
        return self.delta * max(self.m2, self.m2_min) if self.slender else self.m2


def magnify_along_length(
    *,
    pu: float,
    ends: tuple[float, float],
    middle: float,
    h: float,
    ig: float,
    area: float,
    length: float,
    ei: float,
    mm: float,
) -> AxisMagnifier:
    """``δ`` of a column with moments ``ends`` (of one diagram: equal signs, single curvature).

    ``middle`` is the moment at mid-height: when it is off the straight line between
    the ends there are loads along the column, and ``Cm = 1`` (6.6.4.5.3b).
    """
    least = max(0.0, pu) * (15.0 * mm + 0.03 * h)
    first, second = sorted(ends, key=abs)
    if abs(second) <= 1e-9 * least:
        # The round-off of an axis without moment has no curvature: its sign would decide.
        first = second = middle = 0.0
    m1, m2 = abs(first), abs(second)
    # Positive in double curvature.
    quotient = -first / second if second else -1.0
    ratio = length / math.sqrt(ig / area)
    limit = min(40.0, 34.0 + 12.0 * quotient)
    pc = critical_load(ei, length)
    bowed = abs(middle - (first + second) / 2.0) > 1e-3 * max(m2, 1e-30)
    cm = 1.0 if bowed or not second else 0.6 - 0.4 * quotient
    slender = pu > 0.0 and ratio > limit
    delta = 1.0
    if slender:
        rest = 1.0 - pu / (0.75 * pc)
        delta = max(1.0, cm / rest) if rest > 0.0 else math.inf
    return AxisMagnifier(slender, ratio, limit, m1, m2, least, pc, cm, delta)


__all__ = [
    "NONSWAY_Q",
    "SECOND_ORDER_LIMIT",
    "SWAY_LIMIT",
    "AxisMagnifier",
    "critical_load",
    "effective_stiffness",
    "magnify_along_length",
    "stability_index",
    "stiffness_with_bars",
    "sway_magnifier",
]
