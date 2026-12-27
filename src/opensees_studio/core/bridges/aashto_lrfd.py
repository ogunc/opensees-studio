"""AASHTO LRFD Bridge Design Specifications, 9th edition (2020): the vehicular live load.

Read from Section 3 of the specifications (the article, equation and table
numbers are AASHTO's). The 9th edition is in US customary units only; every
value here is the printed one converted to SI with the exact foot and kip
(newtons, metres).

* :func:`design_lanes` - Art. 3.6.1.1.1: ``INT(w / 12 ft)`` lanes of 12 ft;
  a roadway of 20 to 24 ft has two lanes of half its width;
* :func:`multiple_presence` - Table 3.6.1.1.2-1 (1.20, 1.00, 0.85, 0.65);
* :func:`design_truck`, :data:`DESIGN_TANDEM`, :data:`LANE_LOAD`,
  :func:`fatigue_truck` - Arts. 3.6.1.2.2 to 3.6.1.2.4 and 3.6.1.4.1 (8, 32
  and 32 kip, 14 ft then 14 to 30 ft; 2 × 25 kip at 4 ft; 0.64 klf; the
  fatigue truck at a constant 30 ft);
* :func:`dynamic_allowance` - Table 3.6.2.1-1 (75 % deck joints, 15 %
  fatigue, 33 % otherwise), never on the lane or pedestrian load;
* :data:`PEDESTRIAN_LOAD` - Art. 3.6.1.6, 0.075 ksf;
* :func:`braking_force` - Art. 3.6.4;
* :data:`LOAD_COMBINATIONS` and :data:`PERMANENT_FACTORS` - Tables 3.4.1-1
  and 3.4.1-2 for the loads a steel superstructure model carries;
* :func:`hl93_envelope` - Art. 3.6.1.3.1 on one influence line: the larger of
  the tandem and the truck (rear spacing swept from 14 to 30 ft), times
  ``1 + IM``, plus the lane load on the parts of the line of the same sign;
  with ``negative_moment=True`` also 90 % of two trucks (14 ft, at least
  50 ft apart) plus 90 % of the lane. Axles that do not contribute are
  neglected (Art. 3.6.1.3.1): the maximum is taken on the positive part of the
  line, the minimum on the negative part;
* :func:`deflection_envelope` - Art. 3.6.1.3.2 with the IM of 2.5.2.6.2: the
  larger of the truck alone and 25 % of the truck plus the lane.

Multiple presence and the transverse position of the lanes act outside one
influence line: the caller multiplies by :func:`multiple_presence` for the
number of loaded lanes.

Pure: no Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from opensees_studio.core.influence import moving_load_envelope

#: One kip, one foot and one kip per foot in newtons and metres.
KIP = 4448.2216152605
FOOT = 0.3048
KLF = KIP / FOOT
KSF = KIP / FOOT**2

#: Width of a design lane (Art. 3.6.1.1.1) and of the loaded width in it (3.6.1.2.1).
LANE_WIDTH = 12.0 * FOOT
LOADED_WIDTH = 10.0 * FOOT

#: Design lane load, N/m (Art. 3.6.1.2.4).
LANE_LOAD = 0.64 * KLF
#: Pedestrian load on sidewalks wider than 2 ft, Pa (Art. 3.6.1.6).
PEDESTRIAN_LOAD = 0.075 * KSF

#: Axle spacings of the design truck (Art. 3.6.1.2.2), m.
TRUCK_FRONT_SPACING = 14.0 * FOOT
TRUCK_REAR_MIN = 14.0 * FOOT
TRUCK_REAR_MAX = 30.0 * FOOT
#: Spacing of the rear axles of the fatigue truck (Art. 3.6.1.4.1).
FATIGUE_REAR_SPACING = 30.0 * FOOT
#: Least distance from the lead axle of one truck to the rear axle of the next (3.6.1.3.1).
DUAL_TRUCK_GAP = 50.0 * FOOT
DUAL_TRUCK_FACTOR = 0.90

TRUCK_AXLES = (8.0 * KIP, 32.0 * KIP, 32.0 * KIP)
TANDEM_AXLE = 25.0 * KIP
TANDEM_SPACING = 4.0 * FOOT

#: Spans to which the deflection limits of 2.5.2.6.2 relate.
DEFLECTION_LIMITS = {
    "vehicular": 800.0,
    "vehicular and pedestrian": 1000.0,
    "cantilever": 300.0,
    "cantilever with pedestrians": 375.0,
}


class AashtoError(ValueError):
    """An input outside what the specifications cover."""


@dataclass(frozen=True)
class Axle:
    """An axle: its force (N, positive in the sense of the unit influence load) and its distance behind the front."""

    load: float
    offset: float


def design_truck(rear_spacing: float = TRUCK_REAR_MIN) -> tuple[Axle, ...]:
    """The design truck of Fig. 3.6.1.2.2-1 with ``rear_spacing`` (14 to 30 ft) between the 32-kip axles."""
    if not TRUCK_REAR_MIN - 1e-9 <= rear_spacing <= TRUCK_REAR_MAX + 1e-9:
        raise AashtoError(
            "the rear axle spacing of the design truck is 14 to 30 ft (4.27 to 9.14 m)"
        )
    front, middle, rear = TRUCK_AXLES
    return (
        Axle(front, 0.0),
        Axle(middle, TRUCK_FRONT_SPACING),
        Axle(rear, TRUCK_FRONT_SPACING + rear_spacing),
    )


DESIGN_TANDEM = (Axle(TANDEM_AXLE, 0.0), Axle(TANDEM_AXLE, TANDEM_SPACING))


def fatigue_truck() -> tuple[Axle, ...]:
    """The fatigue load of Art. 3.6.1.4.1: the design truck with the rear axles 30 ft apart."""
    return design_truck(FATIGUE_REAR_SPACING)


def dual_trucks(gap: float) -> tuple[Axle, ...]:
    """Two design trucks (rear spacing 14 ft) with ``gap`` from the lead axle of the second to the rear of the first."""
    if gap < DUAL_TRUCK_GAP - 1e-9:
        raise AashtoError("the two trucks are at least 50 ft (15.24 m) apart")
    first = design_truck(TRUCK_REAR_MIN)
    start = first[-1].offset + gap
    return first + tuple(Axle(a.load, start + a.offset) for a in first)


def design_lanes(width: float) -> tuple[int, float]:
    """Number and width of design lanes for a clear roadway ``width`` m (Art. 3.6.1.1.1).

    ``INT(w / 12 ft)`` lanes of 12 ft; from 20 to 24 ft, two lanes of half the
    width. Under 12 ft there is no design lane (one traffic lane of its own
    width is the owner's case, Art. 3.6.1.1.1, and is not inferred here).
    """
    w_ft = width / FOOT
    if 20.0 - 1e-9 <= w_ft <= 24.0 + 1e-9:
        return 2, width / 2.0
    lanes = math.floor(w_ft / 12.0 + 1e-9)
    if lanes < 1:
        raise AashtoError(
            "a roadway narrower than 12 ft (3.66 m) has no design lane of Art. 3.6.1.1.1"
        )
    return lanes, LANE_WIDTH


def multiple_presence(loaded_lanes: int) -> float:
    """``m`` of Table 3.6.1.1.2-1 (not for fatigue, Art. 3.6.1.1.2)."""
    if loaded_lanes < 1:
        raise AashtoError("at least one loaded lane")
    return {1: 1.20, 2: 1.00, 3: 0.85}.get(loaded_lanes, 0.65)


#: Components of Table 3.6.2.1-1.
IM_CASES = ("deck joints", "fatigue", "other")


def dynamic_allowance(case: str = "other") -> float:
    """``IM`` of Table 3.6.2.1-1 as a fraction: 0.75, 0.15 or 0.33."""
    table = {"deck joints": 0.75, "fatigue": 0.15, "other": 0.33}
    if case not in table:
        raise AashtoError(f"IM case {case!r} is not one of {IM_CASES}")
    return table[case]


def braking_force(span_loaded: float) -> float:
    """``BR`` per lane of Art. 3.6.4, N: the greater of 25 % of the truck or tandem axles
    and 5 % of the truck or tandem plus the lane load over ``span_loaded`` m.

    Applied 6 ft above the roadway in every lane carrying traffic in the same
    direction, times the multiple presence factor.
    """
    truck, tandem = sum(TRUCK_AXLES), 2.0 * TANDEM_AXLE
    lane = LANE_LOAD * span_loaded
    return max(0.25 * truck, 0.25 * tandem, 0.05 * (truck + lane), 0.05 * (tandem + lane))


# ------------------------------------------------------------- combinations
#: Permanent-load factors of Table 3.4.1-2 (maximum, minimum).
PERMANENT_FACTORS = {"DC": (1.25, 0.90), "DC strength IV": (1.50, 0.90), "DW": (1.50, 0.65)}


@dataclass(frozen=True)
class LimitState:
    """One row of Table 3.4.1-1 for the loads of a steel superstructure."""

    name: str
    dc: float | None
    """``None`` takes ``γp`` (Table 3.4.1-2)."""
    ll: float | None
    """LL, IM, BR, PL (``None``: not in the combination; Service III's γLL is 1.0 for steel)."""
    ws: float | None
    wl: float | None
    tu: tuple[float, float] | None
    """TU: the smaller factor for forces, the larger for deformations."""
    eq: float | None = None


LOAD_COMBINATIONS = (
    LimitState("Strength I", None, 1.75, None, None, (0.50, 1.20)),
    LimitState("Strength II", None, 1.35, None, None, (0.50, 1.20)),
    LimitState("Strength III", None, None, 1.00, None, (0.50, 1.20)),
    LimitState("Strength IV", None, None, None, None, (0.50, 1.20)),
    LimitState("Strength V", None, 1.35, 1.00, 1.00, (0.50, 1.20)),
    LimitState("Extreme Event I", 1.00, None, None, None, None, eq=1.00),
    LimitState("Service I", 1.00, 1.00, 1.00, 1.00, (1.00, 1.20)),
    LimitState("Service II", 1.00, 1.30, None, None, (1.00, 1.20)),
    LimitState("Fatigue I", None, 1.75, None, None, None),
    LimitState("Fatigue II", None, 0.80, None, None, None),
)
"""Rows of Table 3.4.1-1. Extreme Event I takes ``γEQ`` (the owner's, 0 to
1.0, Art. C3.4.1) for the live load: ``ll`` is ``None`` there and the caller
supplies it. Fatigue rows carry LL, IM and CE only (``dc`` is ``None`` and
unused)."""


def limit_state(name: str) -> LimitState:
    for row in LOAD_COMBINATIONS:
        if row.name == name:
            return row
    raise AashtoError(f"no limit state {name!r} in Table 3.4.1-1")


# ---------------------------------------------------------------- envelopes
@dataclass(frozen=True)
class LiveLoadEnvelope:
    """Extremes of one response under the HL-93 load of one lane (no multiple presence)."""

    maximum: float
    minimum: float
    governs_maximum: str
    """``truck``, ``tandem`` or ``dual trucks``: the vehicle of the maximum."""
    governs_minimum: str


def _lane_effect(distances: np.ndarray, values: np.ndarray) -> float:
    """``∫ w η dx`` of the lane load over the part of the line it is given (trapezoids, linear η)."""
    return float(LANE_LOAD * np.sum((values[1:] + values[:-1]) * np.diff(distances)) / 2.0)


def _signed_parts(
    distances: np.ndarray, values: np.ndarray, sign: float
) -> tuple[np.ndarray, np.ndarray]:
    """The line kept where ``sign * η > 0`` (zero elsewhere), with its zero crossings as stops.

    Inserting the crossings keeps the trapezoids exact for a piecewise-linear line.
    """
    xs, ys = [float(distances[0])], [float(values[0])]
    for k in range(1, len(distances)):
        x0, x1, y0, y1 = distances[k - 1], distances[k], values[k - 1], values[k]
        if y0 * y1 < 0.0:
            t = y0 / (y0 - y1)
            xs.append(float(x0 + t * (x1 - x0)))
            ys.append(0.0)
        xs.append(float(x1))
        ys.append(float(y1))
    x, y = np.asarray(xs), np.asarray(ys)
    kept = np.where(sign * y > 0.0, y, 0.0)
    return x, kept


def _axle_extreme(x: np.ndarray, part: np.ndarray, axles: Sequence[Axle], sign: float) -> float:
    envelope = moving_load_envelope(x, part, axles)
    return envelope.maximum if sign > 0 else envelope.minimum


def hl93_envelope(
    distances: Sequence[float] | np.ndarray,
    values: Sequence[float] | np.ndarray,
    *,
    im: float = 0.33,
    negative_moment: bool = False,
    rear_steps: int = 17,
    lane_values: Sequence[float] | np.ndarray | None = None,
) -> LiveLoadEnvelope:
    """The HL-93 extremes of one unit influence line, for one lane (Art. 3.6.1.3.1).

    ``values`` is the response to a unit load in the sense the axles act
    (downward for gravity). ``rear_steps`` is how many rear spacings from
    14 to 30 ft are tried (17: every foot). ``negative_moment`` adds the two
    trucks of 3.6.1.3.1 (negative moment between points of contraflexure and
    reactions at interior piers); they enter the minimum and, for a reaction
    whose line is positive, the maximum. ``lane_values``, when given, is the
    line the lane load acts on (a lane spread over 10 ft of a deck is not on
    the wheel lines); by default the lane load acts on ``values``.
    """
    d = np.asarray(distances, dtype=float)
    v = np.asarray(values, dtype=float)
    w = v if lane_values is None else np.asarray(lane_values, dtype=float)
    if d.size < 2 or d.shape != v.shape or w.shape != v.shape:
        raise AashtoError("an influence line needs two or more stops, one value per stop")
    spacings = np.linspace(TRUCK_REAR_MIN, TRUCK_REAR_MAX, max(rear_steps, 1))
    out: dict[float, tuple[float, str]] = {}
    for sign in (1.0, -1.0):
        x, part = _signed_parts(d, v, sign)
        lane = _lane_effect(*_signed_parts(d, w, sign))
        best = (0.0, "truck")
        for name, axle_sets in (
            ("truck", [design_truck(float(s)) for s in spacings]),
            ("tandem", [DESIGN_TANDEM]),
        ):
            for axles in axle_sets:
                effect = (1.0 + im) * _axle_extreme(x, part, axles, sign) + lane
                if sign * effect > sign * best[0]:
                    best = (effect, name)
        if negative_moment:
            length = float(d[-1] - d[0])
            reach = design_truck(TRUCK_REAR_MIN)[-1].offset
            gaps = np.linspace(DUAL_TRUCK_GAP, max(DUAL_TRUCK_GAP, length - reach), 25)
            for gap in gaps:
                trucks = dual_trucks(float(gap))
                effect = DUAL_TRUCK_FACTOR * (
                    (1.0 + im) * _axle_extreme(x, part, trucks, sign) + lane
                )
                if sign * effect > sign * best[0]:
                    best = (effect, "dual trucks")
        out[sign] = best
    return LiveLoadEnvelope(
        maximum=out[1.0][0],
        minimum=out[-1.0][0],
        governs_maximum=out[1.0][1],
        governs_minimum=out[-1.0][1],
    )


def deflection_envelope(
    distances: Sequence[float] | np.ndarray,
    values: Sequence[float] | np.ndarray,
    *,
    im: float = 0.33,
) -> float:
    """Largest live-load deflection of one lane by Art. 3.6.1.3.2, IM included (2.5.2.6.2).

    ``values`` is the deflection under a unit load (downward positive). The
    larger of the truck alone (rear spacing swept) and 25 % of the truck
    plus the lane load.
    """
    d = np.asarray(distances, dtype=float)
    x, part = _signed_parts(d, np.asarray(values, dtype=float), 1.0)
    lane = _lane_effect(x, part)
    truck = max(
        _axle_extreme(x, part, design_truck(float(s)), 1.0)
        for s in np.linspace(TRUCK_REAR_MIN, TRUCK_REAR_MAX, 17)
    )
    return max((1.0 + im) * truck, 0.25 * (1.0 + im) * truck + lane)
