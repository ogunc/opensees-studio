"""Live load distribution factors of AASHTO LRFD 9th ed. 4.6.2.2 for steel girders.

A concrete deck on steel beams (cross-section "a" of Table 4.6.2.2.1-1), in
lanes per girder, multiple presence included (fatigue excluded):

* interior moment, Table 4.6.2.2.2b-1:
  one lane ``0.06 + (S/14)^0.4 (S/L)^0.3 (Kg/(12 L ts³))^0.1``,
  two or more ``0.075 + (S/9.5)^0.6 (S/L)^0.2 (Kg/(12 L ts³))^0.1``;
* interior shear, Table 4.6.2.2.3a-1: ``0.36 + S/25`` and
  ``0.2 + S/12 - (S/35)²``;
* exterior moment and shear, Tables 4.6.2.2.2d-1 and 4.6.2.2.3b-1: the lever
  rule for one lane (the wheel 2 ft from the barrier, times ``m1 = 1.2``) and
  ``e g_interior`` for two or more, ``e = 0.77 + de/9.1`` (moment) or
  ``0.6 + de/10`` (shear); and, with cross-frames (4.6.2.2.2d), not less than
  the rigid cross-section of Eq. C4.6.2.2.2d-1, ``R = NL/Nb + Xext Σe/Σx²``
  times ``m``, the trucks 2 ft from the edge of 12 ft lanes packed from the
  barrier (as Steel Bridge Design Handbook Example 2B places them);
* ``Kg = n (I + A eg²)`` (4.6.2.2.1-1);
* fatigue: the one-lane factor without ``m`` (3.6.1.1.2); deflection: every
  girder alike, ``m NL/Nb`` at its largest (2.5.2.6.2).

Equal girder spacing, symmetric section, ``Nb ≥ 4``. The equations' ranges
of applicability (``3.5 ≤ S ≤ 16 ft``, ``4.5 ≤ ts ≤ 12 in.``,
``20 ≤ L ≤ 240 ft``, ``10,000 ≤ Kg ≤ 7,000,000 in.⁴``, ``-1 ≤ de ≤ 5.5 ft``)
are reported, not enforced. ``L`` follows Table 4.6.2.2.1-2 (the caller
passes the span, or the average of two spans for negative moment near a pier).

Inputs in metres and metres⁴ (the equations are evaluated in feet and inches).
Pure: no Qt, no OpenSees.
"""

from __future__ import annotations

from dataclasses import dataclass

from opensees_studio.core.bridges import aashto_lrfd as lrfd

FOOT = lrfd.FOOT
INCH = FOOT / 12.0
#: Wheel centre to the barrier or to the edge of the lane (3.6.1.3.1).
WHEEL_EDGE_FT = 2.0
WHEEL_GAUGE_FT = 6.0
LANE_FT = 12.0


class DistributionError(ValueError):
    """A cross-section outside what the approximate method covers here."""


@dataclass(frozen=True)
class GirderDeck:
    """Equally spaced girders under a symmetric deck (m, m⁴)."""

    girders: int
    spacing: float
    de: float
    """Exterior web to the inside face of the barrier, positive inboard."""
    slab: float
    """Structural deck thickness ``ts``."""
    kg: float
    """Longitudinal stiffness parameter (4.6.2.2.1-1)."""

    def __post_init__(self) -> None:
        if self.girders < 4:
            raise DistributionError(
                "four or more girders: with three, Tables 4.6.2.2.2b-1 and "
                "4.6.2.2.3a-1 take the lever rule"
            )
        if self.spacing <= 0.0 or self.slab <= 0.0 or self.kg <= 0.0:
            raise DistributionError("spacing, slab and Kg must be positive")

    @property
    def x_exterior(self) -> float:
        return (self.girders - 1) * self.spacing / 2.0

    @property
    def roadway(self) -> float:
        return 2.0 * (self.x_exterior + self.de)


def stiffness_parameter(n: float, inertia: float, area: float, eg: float) -> float:
    """``Kg = n (I + A eg²)``, Eq. 4.6.2.2.1-1, in the units given."""
    return n * (inertia + area * eg * eg)


@dataclass(frozen=True)
class Factor:
    one_lane: float
    multi_lane: float
    governing: float
    source: str


@dataclass(frozen=True)
class DistributionFactors:
    interior_moment: Factor
    interior_shear: Factor
    exterior_moment: Factor
    exterior_shear: Factor
    fatigue_interior_moment: float
    fatigue_exterior_moment: float
    fatigue_interior_shear: float
    fatigue_exterior_shear: float
    deflection: float
    notes: tuple[str, ...]


def _interior_moment(s: float, length: float, ts: float, kg: float) -> tuple[float, float]:
    stiffness = (kg / (12.0 * length * ts**3)) ** 0.1
    one = 0.06 + (s / 14.0) ** 0.4 * (s / length) ** 0.3 * stiffness
    multi = 0.075 + (s / 9.5) ** 0.6 * (s / length) ** 0.2 * stiffness
    return one, multi


def _interior_shear(s: float) -> tuple[float, float]:
    return 0.36 + s / 25.0, 0.2 + s / 12.0 - (s / 35.0) ** 2


def lever_rule_exterior(deck: GirderDeck) -> float:
    """One lane on the exterior girder by the lever rule, without ``m``.

    The slab hinged at the first interior girder; the outer wheel 2 ft from
    the barrier, the other 6 ft inboard, half the lane each.
    """
    s = deck.spacing / FOOT
    x_ext = deck.x_exterior / FOOT
    hinge = x_ext - s
    outer = x_ext + deck.de / FOOT - WHEEL_EDGE_FT
    share = 0.0
    for y in (outer, outer - WHEEL_GAUGE_FT):
        share += 0.5 * max(0.0, (y - hinge) / s)
    return share


def rigid_section(deck: GirderDeck) -> tuple[float, float]:
    """Eq. C4.6.2.2.2d-1 times ``m``: (one lane, the worst of two or more)."""
    s = deck.spacing / FOOT
    nb = deck.girders
    x_ext = deck.x_exterior / FOOT
    xs = [(i - (nb - 1) / 2.0) * s for i in range(nb)]
    sum_x2 = sum(x * x for x in xs)
    lanes, _ = lrfd.design_lanes(deck.roadway)
    edge = x_ext + deck.de / FOOT
    eccentricities = [
        edge - i * LANE_FT - WHEEL_EDGE_FT - WHEEL_GAUGE_FT / 2.0 for i in range(lanes)
    ]
    values = []
    for loaded in range(1, lanes + 1):
        reaction = loaded / nb + x_ext * sum(eccentricities[:loaded]) / sum_x2
        values.append(lrfd.multiple_presence(loaded) * reaction)
    return values[0], max(values[1:], default=0.0)


def distribution_factors(
    deck: GirderDeck, length: float, *, cross_frames: bool = True
) -> DistributionFactors:
    """The factors of 4.6.2.2 for a span ``length`` (m, Table 4.6.2.2.1-2)."""
    s = deck.spacing / FOOT
    span = length / FOOT
    ts = deck.slab / INCH
    kg = deck.kg / INCH**4
    de = deck.de / FOOT
    notes = []
    for name, value, low, high in (
        ("S (ft)", s, 3.5, 16.0),
        ("ts (in.)", ts, 4.5, 12.0),
        ("L (ft)", span, 20.0, 240.0),
        ("Kg (in.4)", kg, 10000.0, 7.0e6),
        ("de (ft)", de, -1.0, 5.5),
    ):
        if not low - 1e-9 <= value <= high + 1e-9:
            notes.append(f"{name} = {value:.4g} outside {low:g} to {high:g}")
    lanes, _ = lrfd.design_lanes(deck.roadway)
    m1 = lrfd.multiple_presence(1)

    one, multi = _interior_moment(s, span, ts, kg)
    if lanes < 2:
        multi = 0.0
    interior_moment = Factor(one, multi, max(one, multi), "Table 4.6.2.2.2b-1")
    v_one, v_multi = _interior_shear(s)
    if lanes < 2:
        v_multi = 0.0
    interior_shear = Factor(v_one, v_multi, max(v_one, v_multi), "Table 4.6.2.2.3a-1")

    lever = lever_rule_exterior(deck) * m1
    rigid_one, rigid_multi = rigid_section(deck) if cross_frames else (0.0, 0.0)

    def exterior(interior: Factor, e: float, table: str) -> Factor:
        candidates = {
            f"lever rule ({table})": lever,
            f"e g interior ({table})": e * interior.multi_lane,
        }
        if cross_frames:
            candidates["rigid section (4.6.2.2.2d)"] = max(rigid_one, rigid_multi)
        source = max(candidates, key=lambda k: candidates[k])
        one_lane = max(lever, rigid_one)
        multi_lane = max(e * interior.multi_lane, rigid_multi)
        return Factor(one_lane, multi_lane, candidates[source], source)

    exterior_moment = exterior(interior_moment, 0.77 + de / 9.1, "Table 4.6.2.2.2d-1")
    exterior_shear = exterior(interior_shear, 0.6 + de / 10.0, "Table 4.6.2.2.3b-1")
    deflection = max(
        lrfd.multiple_presence(loaded) * loaded / deck.girders for loaded in range(1, lanes + 1)
    )
    return DistributionFactors(
        interior_moment=interior_moment,
        interior_shear=interior_shear,
        exterior_moment=exterior_moment,
        exterior_shear=exterior_shear,
        fatigue_interior_moment=one / m1,
        fatigue_exterior_moment=exterior_moment.one_lane / m1,
        fatigue_interior_shear=v_one / m1,
        fatigue_exterior_shear=exterior_shear.one_lane / m1,
        deflection=deflection,
        notes=tuple(notes),
    )
