"""Wind on components and cladding: RNC-07 Arto. 58 and ASCE 7-16 chapter 30, part 1.

A purlin, a girt or a sheet of cladding feels the peaks of the wind over its
own small area, which are larger than the averages the main system is designed
for. Both codes give a coefficient per zone of the envelope (corners and edges
are the worst) that falls with the area the element collects.

Everything here is SI (metres, m², N/m²) on a :class:`~.wind.BuildingShape`:
X across the ridge, Y along it, a single-pitched roof climbing with X. A
positive pressure pushes on the surface from outside, a negative one pulls it
outwards. :func:`cladding_cases` gives two states, both of them the worst of
every wind direction at once: the largest **suction** with the internal
pressure pushing out, and the largest **push** with the internal pressure
pulling in. They are not one wind direction and are never reversed.

**RNC-07, Arto. 58** (Tabla 16, buildings under 20 m), with the pressure of
Ec. 30, ``pz = 0.0479 Cp VD²`` kg/m², A the tributary area in m² and b the
smallest plan dimension:

* Zone 1, the walls: suction ``-2 + A/50 <= -1.1``, push ``1.6 - A/100``.
* Roof up to 30°: zone 2 (inside) ``-1.4 + A/50 <= -1.2``; zone 3 (a strip
  b/10 along the perimeter) ``-3 + A/10 <= -2``. The table gives no push.
* Roof over 30°: zone 4 (inside) ``-1.4 + A/50 <= -1.2``, zone 5 (the strip
  b/10 around each slope, the ridge included) ``-1.7 + A/35 <= -1.4``; push
  ``1.3 - A/50 >= 1.1`` in both.
* Internal pressure: ±0.025 when no wall has openings over 30 % of it, else
  the coefficients of Arto. 55 of every wind direction.

Two readings of the printed table: zone 4 is printed ``1.4 + A/50 < -1.2``,
which no area satisfies, and is taken as ``-1.4 + A/50``; the push of zone 1
has no lower limit, and the windward 0.8 of Tabla 8 is taken as one. Tabla 15
(20 m and over) is not used: its zones 3 and 5 are printed incomplete.

**ASCE/SEI 7-16, 30.3** (``h <= 18.3 m``), Eq. 30.3-1:
``p = qh [(GCp) - (GCpi)]``, not less than 0.77 kN/m² either way (30.2.2).
The figures are straight lines against the logarithm of the effective wind
area; :data:`_WALLS` to :data:`_MONO_10_30` hold their corners in ft², checked
against the equations of Tables C30.3-1 to C30.3-5.

* Figure 30.3-1: walls, zones 4 and 5, reduced 10 % for a roof up to 10°.
* Figures 30.3-2A to 2D: flat and gable roofs up to 45°.
* Figures 30.3-5A and 5B: single-pitched roofs, 3° to 30° (to 3°, 30.3-2A).

Figure 30.3-2C (20° to 27°) puts the most severe line on zone 3r and Table
C30.3-4 puts it on zone 3e: both zones take it here.

Not covered: hip, multispan, sawtooth, stepped and domed roofs, the overhang
curves, parapets, buildings over 18.3 m (ASCE 7) or 20 m (RNC-07).

No Qt, no OpenSees.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from opensees_studio.core.wind import (
    ASCE7_GCPI,
    DIRECTIONS,
    WALLS,
    BuildingShape,
    Surface,
    WindError,
    asce7_velocity_pressure,
    rnc07_design_speed,
    rnc07_internal_cp,
    rnc07_pressure,
)

#: ASCE 7-16 30.2.2: least net pressure on components and cladding, N/m².
ASCE7_MINIMUM_PRESSURE = 0.77e3
#: ASCE 7-16 30.3: the greatest height of part 1, metres (60 ft).
ASCE7_MAX_HEIGHT = 18.3
#: RNC-07 Tabla 16: the height it stops at, metres.
RNC07_MAX_HEIGHT = 20.0
#: RNC-07 Arto. 58: internal factor of a building without large openings.
RNC07_CLOSED_INTERNAL = 0.025

SQFT_PER_M2 = 10.763910416709722

#: The two states of :func:`cladding_cases`.
SUCTION, PUSH = "suction", "push"

Curve = tuple[tuple[float, float], ...]
"""``(effective wind area in ft², GCp)`` corners of one line of a figure."""


def curve_value(curve: Curve, area: float) -> float:
    """A line of the ASCE 7 figures at ``area`` m²: straight against log A, flat beyond its ends."""
    a = area * SQFT_PER_M2
    if a <= curve[0][0]:
        return curve[0][1]
    for (a0, v0), (a1, v1) in itertools.pairwise(curve):
        if a <= a1:
            return v0 + (v1 - v0) * math.log(a / a0) / math.log(a1 / a0)
    return curve[-1][1]


# ─────────────────────────── the figures of ASCE 7-16 ───────────────────────────
#: Zone -> its suction line; ``"+"`` is the push of every zone.
_WALLS: dict[str, Curve] = {
    "4": ((10.0, -1.1), (500.0, -0.8)),
    "5": ((10.0, -1.4), (500.0, -0.8)),
    "+": ((10.0, 1.0), (500.0, 0.7)),
}
#: Figure 30.3-2A, up to 7°.
_FLAT: dict[str, Curve] = {
    "1'": ((100.0, -0.9), (1000.0, -0.4)),
    "1": ((10.0, -1.7), (500.0, -1.0)),
    "2": ((10.0, -2.3), (500.0, -1.4)),
    "3": ((10.0, -3.2), (500.0, -1.4)),
    "+": ((10.0, 0.3), (100.0, 0.2)),
}
_B_EDGE: Curve = ((10.0, -3.0), (250.0, -1.0))
_B_FIELD: Curve = ((20.0, -2.0), (100.0, -0.5))
#: Figure 30.3-2B, over 7° up to 20°.
_GABLE_7_20: dict[str, Curve] = {
    "1": _B_FIELD,
    "2e": _B_FIELD,
    "2n": _B_EDGE,
    "2r": _B_EDGE,
    "3e": _B_EDGE,
    "3r": ((10.0, -3.6), (100.0, -1.8)),
    "+": ((2.0, 0.7), (100.0, 0.3)),
}
_C_EDGE: Curve = ((10.0, -2.5), (150.0, -1.2))
_C_FIELD: Curve = ((20.0, -1.5), (300.0, -0.8))
_C_CORNER: Curve = ((4.0, -3.6), (50.0, -1.8))
#: Figure 30.3-2C, over 20° up to 27° (3e and 3r: see the module's docstring).
_GABLE_20_27: dict[str, Curve] = {
    "1": _C_FIELD,
    "2e": _C_FIELD,
    "2n": _C_EDGE,
    "2r": _C_EDGE,
    "3e": _C_CORNER,
    "3r": _C_CORNER,
    "+": ((2.0, 0.7), (100.0, 0.3)),
}
_D_EDGE: Curve = ((10.0, -2.0), (200.0, -1.0))
_D_FIELD: Curve = ((10.0, -1.8), (100.0, -0.8))
#: Figure 30.3-2D, over 27° up to 45°.
_GABLE_27_45: dict[str, Curve] = {
    "1": _D_FIELD,
    "2e": _D_FIELD,
    "2r": _D_FIELD,
    "2n": _D_EDGE,
    "3r": _D_EDGE,
    "3e": ((2.0, -3.2), (300.0, -1.0)),
    "+": ((10.0, 0.9), (100.0, 0.5)),
}
#: Figure 30.3-5A, over 3° up to 10°.
_MONO_3_10: dict[str, Curve] = {
    "1": ((10.0, -1.1),),
    "2": ((10.0, -1.3), (100.0, -1.2)),
    "2'": ((10.0, -1.6), (100.0, -1.5)),
    "3": ((10.0, -1.8), (100.0, -1.2)),
    "3'": ((10.0, -2.6), (100.0, -1.6)),
    "+": ((10.0, 0.3), (100.0, 0.2)),
}
#: Figure 30.3-5B, over 10° up to 30°.
_MONO_10_30: dict[str, Curve] = {
    "1": ((10.0, -1.3), (100.0, -1.1)),
    "2": ((10.0, -1.6), (100.0, -1.2)),
    "3": ((10.0, -2.9), (100.0, -2.0)),
    "+": ((10.0, 0.4), (100.0, 0.3)),
}


@dataclass(frozen=True)
class ZoneMap:
    """The zones of one surface: a name at every point and where they change."""

    zone: Callable[[float, float], str]
    breaks_s: tuple[float, ...]
    breaks_t: tuple[float, ...]


def asce7_height(shape: BuildingShape) -> float:
    """h of the figures: the eave height for a roof up to 10°, else the mean roof height."""
    return shape.eave_height if shape.roof_angle <= 10.0 else shape.mean_roof_height


def asce7_edge_distance(shape: BuildingShape) -> float:
    """``a`` of Figures 30.3-1 to 30.3-5, metres."""
    least = min(shape.width, shape.length)
    h = asce7_height(shape)
    a = max(min(0.1 * least, 0.4 * h), 0.04 * least, 0.9)
    if shape.roof_angle <= 7.0 and least > 90.0:
        a = min(a, 0.8 * h)
    return a


def _edges(extent: float, *widths: float) -> tuple[float, ...]:
    cuts = {w for w in widths} | {extent - w for w in widths}
    return tuple(sorted(c for c in cuts if 0.0 < c < extent))


def _wall_map(length: float, a: float) -> ZoneMap:
    def zone(s: float, _z: float) -> str:
        return "5" if min(s, length - s) < a else "4"

    return ZoneMap(zone, _edges(length, a), ())


def asce7_roof_map(shape: BuildingShape) -> tuple[dict[str, Curve], ZoneMap, str]:
    """``(lines, zones, figure)`` of the roof of ``shape``."""
    angle = shape.roof_angle
    width, length = shape.width, shape.length
    a = asce7_edge_distance(shape)
    if angle <= 7.0 and (shape.roof != "mono" or angle <= 3.0):
        h = asce7_height(shape)

        def flat(x: float, y: float) -> str:
            dx, dy = min(x, width - x), min(y, length - y)
            near, far = min(dx, dy), max(dx, dy)
            if near < 0.2 * h and far < 0.6 * h:
                return "3"
            if near < 0.6 * h:
                return "2"
            return "1" if near < 1.2 * h else "1'"

        reach = (0.2 * h, 0.6 * h, 1.2 * h)
        return _FLAT, ZoneMap(flat, _edges(width, *reach), _edges(length, *reach)), "30.3-2A"
    if shape.roof == "mono":
        if angle > 30.0:
            raise WindError("ASCE 7-16 gives single-pitched roofs up to 30 degrees.")
        # The roof climbs with X: the high edge is at x = width.
        if angle <= 10.0:

            def low_mono(x: float, y: float) -> str:
                end = min(y, length - y)
                if width - x < 2.0 * a:
                    return "3'" if end < 4.0 * a else "2'"
                if end < 2.0 * a:
                    return "3" if x < 2.0 * a else "2'"
                return "2" if x < a else "1"

            zones = ZoneMap(low_mono, _edges(width, a, 2.0 * a), _edges(length, 2.0 * a, 4.0 * a))
            return _MONO_3_10, zones, "30.3-5A"

        def steep_mono(x: float, y: float) -> str:
            end = min(y, length - y)
            if width - x < 2.0 * a:
                return "3" if end < 4.0 * a else "2"
            return "2" if end < a or x < a else "1"

        zones = ZoneMap(steep_mono, _edges(width, a, 2.0 * a), _edges(length, a, 4.0 * a))
        return _MONO_10_30, zones, "30.3-5B"
    if angle > 45.0:
        raise WindError("ASCE 7-16 gives gable roofs up to 45 degrees.")
    half = width / 2.0

    def gable(x: float, y: float) -> str:
        end = min(y, length - y) < a
        if min(x, width - x) < a:
            return "3e" if end else "2e"
        if abs(x - half) < a:
            return "3r" if end else "2r"
        return "2n" if end else "1"

    zones = ZoneMap(
        gable, tuple(sorted({a, half - a, half, half + a, width - a})), _edges(length, a)
    )
    if angle <= 20.0:
        return _GABLE_7_20, zones, "30.3-2B"
    if angle <= 27.0:
        return _GABLE_20_27, zones, "30.3-2C"
    return _GABLE_27_45, zones, "30.3-2D"


# ─────────────────────────── RNC-07 ───────────────────────────
def rnc07_cladding_cp(zone: int, area: float) -> tuple[float, float]:
    """Tabla 16: ``(suction, push)`` of a zone for a tributary ``area`` in m²; push 0 = none given."""
    if zone == 1:
        return min(-2.0 + area / 50.0, -1.1), max(1.6 - area / 100.0, 0.8)
    if zone == 2:
        return min(-1.4 + area / 50.0, -1.2), 0.0
    if zone == 3:
        return min(-3.0 + area / 10.0, -2.0), 0.0
    if zone == 4:
        return min(-1.4 + area / 50.0, -1.2), max(1.3 - area / 50.0, 1.1)
    if zone == 5:
        return min(-1.7 + area / 35.0, -1.4), max(1.3 - area / 50.0, 1.1)
    raise WindError(f"Table 16 of RNC-07 has zones 1 to 5, not {zone!r}.")


def rnc07_roof_map(shape: BuildingShape) -> ZoneMap:
    """Zones 2 and 3 of a roof up to 30°, 4 and 5 of a steeper one."""
    width, length = shape.width, shape.length
    strip = min(width, length) / 10.0
    steep = shape.roof_angle > 30.0
    ridge = steep and shape.roof == "gable"
    half = width / 2.0

    def zone(x: float, y: float) -> str:
        edge = min(x, width - x, y, length - y) < strip
        if ridge and abs(x - half) < strip:
            edge = True
        return ("5" if edge else "4") if steep else ("3" if edge else "2")

    breaks = list(_edges(width, strip))
    if ridge:
        breaks += [half - strip, half, half + strip]
    return ZoneMap(zone, tuple(sorted(breaks)), _edges(length, strip))


def rnc07_cladding_internal(openings: str) -> tuple[float, float]:
    """``(greatest, least)`` internal factor of every wind direction: Arto. 58 and 55."""
    if openings == "closed":
        return RNC07_CLOSED_INTERNAL, -RNC07_CLOSED_INTERNAL
    values = [rnc07_internal_cp(openings, d) for d in DIRECTIONS]
    # A uniform -0.3 only pulls in; without it nothing pushes out.
    return max(*values, 0.0), min(*values, 0.0)


# ─────────────────────────── the two states ───────────────────────────
@dataclass(frozen=True)
class CladdingCase:
    """One state of the cladding wind: a pressure over each surface for a given area.

    The coordinates of a wall are the plan coordinate along it and the height;
    those of the roof, x and y. ``area`` is the area of the element in m².
    """

    state: str
    wall: Callable[[str, float], Surface]
    """``(wall name of WALLS, area) -> pressure``."""
    roof: Callable[[float], Surface]
    """``area -> pressure``."""
    wall_zones: Callable[[str], ZoneMap]
    roof_zones: ZoneMap


def rnc07_cladding_cases(
    shape: BuildingShape,
    *,
    regional_speed: float,
    roughness: str = "R2",
    topography: str = "T3",
    openings: str = "closed",
) -> list[CladdingCase]:
    """Suction and push of RNC-07 Arto. 58."""
    if regional_speed <= 0.0:
        raise WindError("The regional velocity must be positive.")
    if shape.ridge_height >= RNC07_MAX_HEIGHT:
        raise WindError(
            "Table 16 of RNC-07 is for buildings under 20 m, and Table 15 (20 m and over) "
            "is printed incomplete: use ASCE 7-16 or your own coefficients."
        )

    def unit(z: float) -> float:
        return rnc07_pressure(1.0, rnc07_design_speed(regional_speed, z, roughness, topography))

    high, low = rnc07_cladding_internal(openings)
    qi = unit(shape.mean_roof_height)
    zones = rnc07_roof_map(shape)
    one_zone = ZoneMap(lambda _s, _t: "1", (), ())

    def make(state: str) -> CladdingCase:
        pick = 0 if state == SUCTION else 1
        internal = (high if state == SUCTION else low) * qi

        def wall(_name: str, area: float) -> Surface:
            cp = rnc07_cladding_cp(1, area)[pick]
            return Surface(lambda _s, z: cp * unit(z) - internal, (), (10.0,))

        def roof(area: float) -> Surface:
            def fn(x: float, y: float) -> float:
                cp = rnc07_cladding_cp(int(zones.zone(x, y)), area)[pick]
                return cp * unit(shape.roof_height(x)) - internal

            return Surface(fn, zones.breaks_s, zones.breaks_t)

        return CladdingCase(state, wall, roof, lambda _name: one_zone, zones)

    return [make(SUCTION), make(PUSH)]


def asce7_cladding_cases(
    shape: BuildingShape,
    *,
    speed: float,
    exposure: str = "C",
    kzt: float = 1.0,
    kd: float = 0.85,
    ke: float = 1.0,
    openings: str = "closed",
) -> list[CladdingCase]:
    """Suction and push of ASCE 7-16, 30.3 (enclosed, or partially enclosed with a dominant wall)."""
    if speed <= 0.0:
        raise WindError("The basic wind speed must be positive.")
    if min(kzt, kd, ke) <= 0.0:
        raise WindError("The wind factors must be positive.")
    if shape.mean_roof_height > ASCE7_MAX_HEIGHT:
        raise WindError("ASCE 7-16 30.3 is for a mean roof height up to 18.3 m (60 ft).")
    qh = asce7_velocity_pressure(asce7_height(shape), speed, exposure, kzt=kzt, kd=kd, ke=ke)
    gcpi = ASCE7_GCPI["partially_enclosed" if openings in WALLS else "enclosed"]
    a = asce7_edge_distance(shape)
    lines, roof_zones, _figure = asce7_roof_map(shape)
    wall_factor = 0.9 if shape.roof_angle <= 10.0 else 1.0

    def wall_zones(name: str) -> ZoneMap:
        return _wall_map(shape.length if name[0] == "x" else shape.width, a)

    def make(state: str) -> CladdingCase:
        suction = state == SUCTION

        def net(gcp: float) -> float:
            if suction:
                return min(qh * (gcp - gcpi), -ASCE7_MINIMUM_PRESSURE)
            return max(qh * (gcp + gcpi), ASCE7_MINIMUM_PRESSURE)

        def surface(
            curves: dict[str, Curve], zones: ZoneMap, factor: float, area: float
        ) -> Surface:
            value = {name: net(factor * curve_value(c, area)) for name, c in curves.items()}

            def fn(s: float, t: float) -> float:
                return value[zones.zone(s, t) if suction else "+"]

            return Surface(fn, zones.breaks_s, zones.breaks_t)

        return CladdingCase(
            state,
            lambda name, area: surface(_WALLS, wall_zones(name), wall_factor, area),
            lambda area: surface(lines, roof_zones, 1.0, area),
            wall_zones,
            roof_zones,
        )

    return [make(SUCTION), make(PUSH)]


def zone_names(zones: ZoneMap, s0: float, s1: float, t0: float, t1: float) -> Sequence[str]:
    """The zones a rectangle touches, in order."""

    def middles(a: float, b: float, breaks: tuple[float, ...]) -> list[float]:
        cuts = [a, *[c for c in breaks if a < c < b], b]
        return [0.5 * (p + q) for p, q in itertools.pairwise(cuts)]

    found = {
        zones.zone(s, t)
        for s in middles(s0, s1, zones.breaks_s)
        for t in middles(t0, t1, zones.breaks_t)
    }
    return sorted(found)


__all__ = [
    "ASCE7_MAX_HEIGHT",
    "ASCE7_MINIMUM_PRESSURE",
    "PUSH",
    "RNC07_MAX_HEIGHT",
    "SUCTION",
    "CladdingCase",
    "ZoneMap",
    "asce7_cladding_cases",
    "asce7_edge_distance",
    "asce7_height",
    "asce7_roof_map",
    "curve_value",
    "rnc07_cladding_cases",
    "rnc07_cladding_cp",
    "rnc07_cladding_internal",
    "rnc07_roof_map",
    "zone_names",
]
