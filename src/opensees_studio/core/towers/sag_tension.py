"""Sag and tension of a wire in a level ruling span (ASCE MOP 74, 4th ed., Sec. 4.4 and 4.5).

* :func:`ruling_span` - Eq. 4-1, ``√(Σ S³ / Σ S)`` of the spans between
  dead-ends;
* :func:`catenary_constant` - Eq. 4-8, ``C = H / w``;
* :func:`sag` - the mid-span sag of a level span, ``C (cosh(S / 2C) - 1)``
  (the catenary of Eqs. 4-5 to 4-7; about ``S² / 8C`` of Eq. 4-4);
* :func:`low_point` - Eqs. 4-5 and 4-6 for supports ``B`` apart in height;
* :func:`unit_load` - the resultant load per length of a bare or iced wire
  under a wind pressure (Fig. 4-2), the ice of :func:`core.towers.mop74.ice_weight`;
* :func:`change_of_state` - the horizontal tension in a new weather and
  temperature from a known one: the wire keeps its unstressed length, stretched
  elastically (``EA``) and thermally (``α``). Linear elastic, so it is one
  state of the wire (initial, or final with the final modulus): creep and the
  permanent stretch of heavy loads (Sec. 4.2) are not modelled; a sag-tension
  program with the manufacturer's stress-strain curves does that.

The manual's Table 5-1 is the golden: its sags follow from its tensions by
:func:`sag` to 0.1 ft, and its six tensions of the Rail conductor follow from
one of them by :func:`change_of_state` within 0.2 % with the ``EA`` and ``α``
two of them fix (``tests/unit/test_sag_tension.py``).

SI: metres, newtons, °C. Pure: no Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from opensees_studio.core.towers.mop74 import Mop74Error, ice_weight


@dataclass(frozen=True)
class WireState:
    """A wire in one weather: horizontal tension ``H`` (N), load ``w`` (N/m), temperature (°C)."""

    tension: float
    load: float
    temperature: float


def ruling_span(spans: Sequence[float]) -> float:
    """Eq. 4-1: the ruling span of the spans (horizontal projections) between dead-ends."""
    if not spans or any(s <= 0.0 for s in spans):
        raise Mop74Error("A ruling span needs one or more positive spans.")
    return math.sqrt(sum(s**3 for s in spans) / sum(spans))


def catenary_constant(tension: float, load: float) -> float:
    """Eq. 4-8: ``C = H / w``, m."""
    if tension <= 0.0 or load <= 0.0:
        raise Mop74Error("The tension and the load per length must be positive.")
    return tension / load


def sag(span: float, constant: float) -> float:
    """Mid-span sag of a level span ``span`` with catenary constant ``constant``, m."""
    return constant * (math.cosh(span / (2.0 * constant)) - 1.0)


def arc_length(span: float, constant: float) -> float:
    """Length of the wire in a level span (twice Eq. 4-7 at ``X = S/2``), m."""
    return 2.0 * constant * math.sinh(span / (2.0 * constant))


def low_point(span: float, rise: float, constant: float) -> tuple[float, float]:
    """Eqs. 4-5 and 4-6: ``(XL, XU)``, the low point's distances to the lower and upper support.

    ``rise`` is the difference in height of the supports ``B``. A low point
    outside the span (a negative ``XL``) is returned as it is: the wire then
    rises all the way from the lower support.
    """
    shift = constant * math.asinh((rise / 2.0) / (constant * math.sinh(span / (2.0 * constant))))
    return span / 2.0 - shift, span / 2.0 + shift


def unit_load(weight: float, diameter: float, pressure: float = 0.0, ice: float = 0.0) -> float:
    """The resultant load per length of a wire, N/m (Fig. 4-2).

    ``weight`` N/m, ``diameter`` m, ``pressure`` the wind on the wire, Pa,
    ``ice`` the radial ice thickness, m (its weight by Eq. 2-18, its diameter
    ``d + 2t`` facing the wind).
    """
    if weight <= 0.0 or diameter <= 0.0 or pressure < 0.0 or ice < 0.0:
        raise Mop74Error("A wire needs a positive weight and diameter; no negative wind or ice.")
    vertical = weight + (ice_weight(diameter, ice) if ice > 0.0 else 0.0)
    return math.hypot(vertical, pressure * (diameter + 2.0 * ice))


def _elastic_stretch(span: float, tension: float, load: float, axial: float) -> float:
    """``∫ T ds / EA`` over a level catenary, m: ``(H / EA)(S/2 + (C/2) sinh(S/C))``."""
    c = tension / load
    return tension / axial * (span / 2.0 + c / 2.0 * math.sinh(span / c))


def change_of_state(
    span: float, axial: float, expansion: float, known: WireState, load: float, temperature: float
) -> float:
    """The horizontal tension, N, of the wire of ``known`` under ``load`` (N/m) at ``temperature``.

    ``span`` is the ruling span, m; ``axial`` the wire's ``EA``, N;
    ``expansion`` its coefficient of thermal expansion, 1/°C. The unstressed
    length at the known state's temperature is kept: ``L(H) - ∫T ds/EA =
    L₀ (1 + α Δt)``, solved for ``H`` by bisection.

    Raises:
        Mop74Error: numbers that are no wire, or no tension that fits.
    """
    if span <= 0.0 or axial <= 0.0 or expansion < 0.0 or load <= 0.0:
        raise Mop74Error("The span, EA and load must be positive, the expansion not negative.")
    catenary_constant(known.tension, known.load)
    unstressed = arc_length(span, known.tension / known.load) - _elastic_stretch(
        span, known.tension, known.load, axial
    )
    target = unstressed * (1.0 + expansion * (temperature - known.temperature))
    if target <= span:
        raise Mop74Error("The wire would be shorter than the span: no tension fits.")

    def gap(h: float) -> float:
        return arc_length(span, h / load) - _elastic_stretch(span, h, load, axial) - target

    # The gap falls as H grows (less sag, more stretch): bracket and bisect.
    low = load * span / 8.0
    while gap(low) < 0.0:
        low /= 2.0
        if span * load / low > 1400.0:  # sinh(S/2C) would overflow: a sag beyond any span
            raise Mop74Error("No tension fits: the wire is too long for the span.")
    high = max(known.tension, low) * 2.0
    while gap(high) > 0.0:
        high *= 2.0
        if high > 1e3 * axial:
            raise Mop74Error("No tension fits: the wire is too short for the span.")
    for _ in range(200):
        middle = (low + high) / 2.0
        if gap(middle) > 0.0:
            low = middle
        else:
            high = middle
        if high - low <= 1e-10 * high:
            break
    return (low + high) / 2.0


__all__ = [
    "WireState",
    "arc_length",
    "catenary_constant",
    "change_of_state",
    "low_point",
    "ruling_span",
    "sag",
    "unit_load",
]
