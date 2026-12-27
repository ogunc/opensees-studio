"""TIA-222-H wind on telecom structures (section 2.6).

A port of the wind functions of openXtorre ("Torre Estudio", by the same
author, AGPL-3.0, ``src/calc.rs``), whose loads are compared there with five
tnxTower calculation reports, and pinned here against its own Rust functions
(``tests/data/tia222_wind_openxtorre.json``).

The code is written in US units, as TIA-222-H is: heights in ft, the basic
wind speed in mph, pressures in psf. Each function says what it takes; the
``*_si`` helpers convert at the boundary (m, m/s, Pa).

* :func:`kz` - exposure coefficient, ``2.01 (z/zg)^(2/α)`` between ``Kz,min``
  and 2.01 (``zg``, ``α`` and ``Kz,min`` of exposure B, C, D);
* :func:`kzt_method1` and :func:`kzt_method2` - topographic factor
  (topographic categories 1 to 4; the rigorous method of 2.6.6.2.2 for a
  crest, flat crest, hill, flat hill or escarpment);
* :func:`ke` - ground elevation factor ``e^(-0.0000362 zs)``;
* :func:`velocity_pressure` - ``qz = 0.00256 Kz Kzt Ks Ke Kd V²`` with
  ``Kd`` 0.85 for a lattice and 0.95 for a pole (0.85 for every structure
  under the service wind);
* :func:`gust_factor` - ``Gh``: 0.85 to 1.0 for a self-supporting lattice by
  its height, 0.85 for a guyed mast, 1.10 for a pole;
* :func:`lattice_cf` - force coefficient of a lattice by its solidity ``ε``;
* :func:`round_reduction` - ``Rr`` of round members, subcritical under
  ``C = √(Kzt Kz Ke) V D`` = 39 (or with ice), supercritical over 78,
  linear in between;
* :func:`direction_factors` - ``Df`` and ``Dr`` of table 2-7;
* :func:`lattice_epa` - ``(EPA)S = Df ΣAf + Dr ΣAr Rr`` and
  :func:`appurtenance_epa`, ``Ka (EPA_N cos²θ + EPA_T sin²θ)``;
* :func:`pole_cf` and :func:`corner_cf` - force coefficient of a round or
  polygonal pole (tables 2-8a, 2-8b, 2-8c).

⚠ The clause numbers and the coefficients follow openXtorre; they have not
been read again here against the text of TIA-222-H, which is not on hand.

Pure: no Qt, no OpenSees.
"""

from __future__ import annotations

import enum
import math

#: 1 ft, 1 mph and 1 psf in SI.
FT = 0.3048
MPH = 0.44704
PSF = 47.880258980335840


class Exposure(enum.Enum):
    B = "B"
    C = "C"
    D = "D"


#: (zg ft, α, Kz,min) of each exposure.
_EXPOSURE = {
    Exposure.B: (1200.0, 7.0, 0.70),
    Exposure.C: (900.0, 9.5, 0.85),
    Exposure.D: (700.0, 11.5, 1.03),
}

#: Ke of method 1 (topographic categories 2 to 4) by exposure.
_KE_TOPO = {Exposure.B: 0.90, Exposure.C: 1.00, Exposure.D: 1.10}

#: Kd: lattice structures and appurtenances, and poles.
KD_LATTICE = 0.85
KD_POLE = 0.95


class TiaWindError(ValueError):
    """An input outside what the wind functions take."""


def kz(z: float, exposure: Exposure, base_elevation: float = 0.0) -> float:
    """Exposure coefficient at ``z`` ft above the base, the base ``base_elevation`` ft up."""
    zg, alpha, kmin = _EXPOSURE[exposure]
    height = max(z + base_elevation, 1.0)
    return min(max(2.01 * math.pow(height / zg, 2.0 / alpha), kmin), 2.01)


def kzt_method1(z: float, exposure: Exposure, category: int, crest_height: float) -> float:
    """``Kzt`` of topographic category 1 to 4 (``crest_height`` H in ft); 1 in category 1."""
    if category <= 1 or crest_height <= 0.0:
        return 1.0
    kt, f = {2: (0.43, 1.25), 3: (0.53, 2.00)}.get(category, (0.72, 1.50))
    kh = math.exp(f * z / crest_height)
    return (1.0 + _KE_TOPO[exposure] * kt / kh) ** 2


class Feature(enum.IntEnum):
    """The topographic feature of the rigorous method (figure 2-1)."""

    CREST = 0
    FLAT_CREST = 1
    HILL = 2
    FLAT_HILL = 3
    ESCARPMENT = 4


_K1 = (
    (0.65, 0.73, 0.78),
    (0.58, 0.63, 0.68),
    (0.48, 0.53, 0.58),
    (0.43, 0.48, 0.53),
    (0.38, 0.43, 0.48),
)


def kzt_method2(
    z: float,
    exposure: Exposure,
    feature: Feature,
    height: float,
    length: float,
    distance: float,
    *,
    downwind: bool = False,
) -> float:
    """``Kzt = (1 + K1 K2 K3)²`` (2.6.6.2.2): H, L and x in ft; 1 when H/L < 0.1."""
    if height <= 0.0 or length <= 0.0 or height / length < 0.1:
        return 1.0
    steep = height / length >= 0.25
    beta = 1.0 if steep else 4.0 * height / length
    k1 = beta * _K1[int(feature)][list(Exposure).index(exposure)]
    x = abs(distance)
    if feature is Feature.ESCARPMENT and downwind:
        k2 = 1.0 - x / (8.0 * height) if steep else 1.0 - x / (2.0 * length)
    else:
        k2 = 1.0 - x / (3.0 * height) if steep else 1.0 - 4.0 * x / (3.0 * length)
    k2 = max(k2, 0.0)
    a, b = {0: (6.0, 1.5), 1: (6.0, 1.5), 2: (8.0, 2.0), 3: (8.0, 2.0)}.get(
        int(feature), (5.0, 1.25)
    )
    z = max(z, 0.0)
    if steep:
        k3 = 0.0 if z >= 4.0 * height else math.exp(-b * z / height)
    else:
        k3 = 0.0 if z >= length else math.exp(-a * z / length)
    return (1.0 + k1 * k2 * k3) ** 2


def ke(site_elevation: float) -> float:
    """Ground elevation factor for a site ``site_elevation`` ft above sea level."""
    return math.exp(-0.0000362 * max(site_elevation, 0.0))


def velocity_pressure(
    kz_: float,
    kzt: float,
    ke_: float,
    speed: float,
    *,
    pole: bool = False,
    service: bool = False,
    ks: float = 1.0,
) -> float:
    """``qz`` in psf for the basic wind speed ``speed`` in mph."""
    kd = KD_POLE if pole and not service else KD_LATTICE
    return 0.00256 * kz_ * kzt * max(ks, 1.0) * ke_ * kd * speed * speed


def gust_factor(height: float, *, pole: bool = False, guyed: bool = False) -> float:
    """``Gh`` of a structure ``height`` ft high."""
    if pole:
        return 1.10
    if guyed:
        return 0.85
    return min(max(0.85 + 0.15 * (max(height, 1.0) / 150.0 - 3.0), 0.85), 1.0)


def lattice_cf(solidity: float, legs: int) -> float:
    """``CF`` of a square (4 legs) or triangular (3 legs) lattice of solidity ``ε``."""
    if legs not in (3, 4):
        raise TiaWindError("A lattice has 3 or 4 legs.")
    e = min(max(solidity, 0.0), 1.0)
    if legs == 4:
        return 4.0 * e * e - 5.9 * e + 4.0
    return 3.4 * e * e - 4.7 * e + 3.4


def round_reduction(solidity: float, c: float, *, ice: bool = False) -> float:
    """``Rr`` of round members; ``c = √(Kzt Kz Ke) V D`` (mph·ft)."""
    e = solidity
    sub = min(0.57 - 0.14 * e + 0.86 * e * e - 0.24 * e**3, 1.0)
    sup = 0.36 + 0.26 * e + 0.97 * e * e - 0.63 * e**3
    if ice or c < 39.0:
        return sub
    if c > 78.0:
        return sup
    return sub + (sup - sub) * (c - 39.0) / 39.0


class WindDirection(enum.Enum):
    """The wind against the tower (table 2-7)."""

    NORMAL = "normal"
    """Normal to a face (0°)."""
    DIAGONAL = "diagonal"
    """Square tower, along a diagonal (45°)."""
    SIXTY = "60"
    """Triangular tower, 60° from the normal to a face (onto a leg)."""
    NINETY = "90"
    """Triangular tower, parallel to a face."""


def direction_factors(legs: int, direction: WindDirection, solidity: float) -> tuple[float, float]:
    """``(Df, Dr)`` of table 2-7."""
    if legs == 4 and direction is WindDirection.DIAGONAL:
        k = min(1.0 + 0.75 * solidity, 1.2)
        return k, k
    if legs == 3 and direction is WindDirection.SIXTY:
        return 0.80, 1.0
    if legs == 3 and direction is WindDirection.NINETY:
        return 0.85, 1.0
    return 1.0, 1.0


def wind_directions(legs: int) -> list[tuple[WindDirection, float]]:
    """The directions a tower is checked for, with their azimuth from the normal to face 1."""
    if legs == 4:
        return [(WindDirection.NORMAL, 0.0), (WindDirection.DIAGONAL, 45.0)]
    return [(WindDirection.NORMAL, 0.0), (WindDirection.SIXTY, 60.0), (WindDirection.NINETY, 90.0)]


def lattice_epa(
    flat_area: float,
    round_area: float,
    gross_area: float,
    legs: int,
    direction: WindDirection,
    rr: float | None = None,
) -> tuple[float, float]:
    """``(CF, CF (Df Af + Dr Ar Rr))`` of one section; areas of one face, in any one unit.

    ``rr`` is the reduction of its round members (:func:`round_reduction`);
    ``None`` takes the subcritical one.
    """
    if gross_area <= 0.0:
        raise TiaWindError("The gross area of a section must be positive.")
    e = min((flat_area + round_area) / gross_area, 1.0)
    cf = lattice_cf(e, legs)
    df, dr = direction_factors(legs, direction, e)
    reduction = round_reduction(e, 0.0, ice=True) if rr is None else rr
    return cf, cf * (df * flat_area + dr * round_area * min(reduction, 1.0))


def ka_inside(solidity: float) -> float:
    """``Ka = 1 - ε``, at most 0.6: an appurtenance inside the face zone of a lattice."""
    return min(max(1.0 - solidity, 0.0), 0.6)


def appurtenance_epa(
    front: float, side: float, angle: float, *, ka: float = 1.0, count: float = 1.0
) -> float:
    """``count Ka (EPA_N cos²θ + EPA_T sin²θ)``; ``angle`` θ in degrees from its front."""
    th = math.radians(angle)
    return count * ka * (front * math.cos(th) ** 2 + side * math.sin(th) ** 2)


def pole_cf(sides: int, c: float, *, with_lines: bool = False, ice: bool = False) -> float:
    """``CF`` of a pole, round (``sides`` 0) or with 8 or more sides (tables 2-8a, 2-8b).

    ``c = √(Kzt Kz Ke) V D`` (mph·ft); ``with_lines``: linear appurtenances
    outside the pole (table 2-8a).
    """
    if sides == 0:
        sub, k, n, sup = (1.2, 46.8, 1.0, 0.60) if with_lines else (1.1, 124.0, 1.29, 0.45)
    elif sides >= 18:
        sub, k, n, sup = (1.2, 16.6, 0.717, 0.73) if with_lines else (1.1, 20.9, 0.804, 0.63)
    elif sides >= 16:
        sub, k, n, sup = (1.2, 14.4, 0.678, 0.75) if with_lines else (1.1, 17.7, 0.759, 0.65)
    elif sides >= 12:
        sub, k, n, sup = (1.2, 4.12, 0.337, 0.95) if with_lines else (1.2, 7.43, 0.498, 0.85)
    else:
        return 1.2
    if ice or c < 39.0:
        return sub
    if c <= 78.0:
        return k / math.pow(c, n)
    return sup


def corner_cf(sides: int, corner_ratio: float, cf_polygon: float, cf_round: float) -> float:
    """``CF`` of a polygon with rounded corners (table 2-8c).

    ``corner_ratio`` is the corner radius over half the width across flats.
    """
    if sides >= 18:
        rm, rr = 0.217, 0.570
    elif sides >= 16:
        rm, rr = 0.260, 0.625
    elif sides >= 12:
        rm, rr = 0.500, 0.750
    elif sides >= 8:
        rm, rr = 0.750, 1.00
    else:
        return cf_polygon
    if corner_ratio <= rm:
        return cf_polygon
    if corner_ratio >= rr:
        return cf_round
    return cf_round + (cf_polygon - cf_round) * (rr - corner_ratio) / (rr - rm)


__all__ = [
    "FT",
    "KD_LATTICE",
    "KD_POLE",
    "MPH",
    "PSF",
    "Exposure",
    "Feature",
    "TiaWindError",
    "WindDirection",
    "appurtenance_epa",
    "corner_cf",
    "direction_factors",
    "gust_factor",
    "ka_inside",
    "ke",
    "kz",
    "kzt_method1",
    "kzt_method2",
    "lattice_cf",
    "lattice_epa",
    "pole_cf",
    "round_reduction",
    "velocity_pressure",
    "wind_directions",
]
