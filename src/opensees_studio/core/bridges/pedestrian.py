"""AASHTO LRFD Guide Specifications for the Design of Pedestrian Bridges (2009, 2015 interim).

Read from the Guide (the article, equation and table numbers are its own; the
2015 interim changes only Art. 7.2.2). US customary units in the Guide; every
value here is the printed one in SI (newtons, metres, pascals).

* :data:`PEDESTRIAN_LOAD` - Art. 3.1: 90 psf, patterned for the worst effect,
  no dynamic load allowance;
* :func:`maintenance_vehicle` - Art. 3.2, Table 3.2-1 and Fig. 3.2-1: H5 for a
  clear deck of 7 to 10 ft, H10 over 10 ft (axles 0.2 W and 0.8 W, 14 ft apart,
  wheels 6 ft apart), Strength I only, never with the pedestrian load, no IM;
* :data:`EQUESTRIAN_LOAD` - Art. 3.3: 1.0 kip on a 4 in. square;
* :func:`signs_wind_pressure` - Art. 3.4: the wind of AASHTO Signs (Arts. 3.8
  and 3.9) with ``Ir`` 1.15 unless the owner says otherwise, written as the
  Guide's Design Example writes Signs Eq. 3-1, ``Pz = 0.00256 Kz G V² Ir Cd``
  psf (``G`` at least 1.14); plus the vertical 0.020 ksf on the full deck
  width at the windward quarter point (:data:`VERTICAL_WIND`);
* :data:`LIMIT_STATES` - Art. 3.7: Table 3.4.1-1 of AASHTO LRFD without
  Strength II, IV and V; Fatigue I at 1.0, no Fatigue II;
* :data:`DEFLECTION_LIMITS` - Art. 5: L/360 under the pedestrian load, L/220
  for cantilevers, L/360 horizontally under the wind;
* :func:`vibration_check` - Art. 6: vertical frequency above 3.0 Hz, lateral
  above 1.3 Hz; otherwise ``f ≥ 2.86 ln(180 / W)`` (Eq. 6-1) or
  ``W ≥ 180 e^(-0.35 f)`` (Eq. 6-2), ``W`` in kips;
* :func:`lateral_frame_force`, :func:`end_post_force` - Art. 7.1.1;
* :func:`top_chord_k` - Art. 7.1.2, Table 7.1.2-1 (``1/K`` against
  ``C L / Pc`` and the number of panels ``n``; ``Pc`` 1.33 times the factored
  compression), interpolated;
* :func:`u_frame_stiffness` and :func:`beam_frequency` - the formulas the
  Guide's Design Example uses (Galambos 1968 for the U-frame; ``0.18 √(g/Δ)``
  for a simply supported beam).

Pure: no Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from opensees_studio.core.bridges.aashto_lrfd import FOOT, KIP, AashtoError, Axle

INCH = FOOT / 12.0
PSF = KIP / 1000.0 / FOOT**2
MPH = 0.44704

#: Art. 3.1: uniform pedestrian load, Pa.
PEDESTRIAN_LOAD = 90.0 * PSF
#: Art. 3.3: equestrian patch load, N, on a square of this side, m.
EQUESTRIAN_LOAD = 1.0 * KIP
EQUESTRIAN_PATCH = 4.0 * INCH
#: Art. 3.6: least dimension of a loaded area when the pedestrian load is patterned.
LEAST_LOADED_DIMENSION = 2.0 * FOOT

#: Fig. 3.2-1: axle spacing and wheel spacing of the maintenance vehicles.
VEHICLE_AXLE_SPACING = 14.0 * FOOT
VEHICLE_WHEEL_SPACING = 6.0 * FOOT
#: Table 3.2-1: (least clear deck width, design vehicle, front axle, rear axle).
_VEHICLES = (
    (10.0 * FOOT, "H10", 4.0 * KIP, 16.0 * KIP),
    (7.0 * FOOT, "H5", 2.0 * KIP, 8.0 * KIP),
)

#: Art. 3.4: wind importance factor unless the owner says otherwise.
WIND_IMPORTANCE = 1.15
#: The least gust effect factor of AASHTO Signs, as the Design Example quotes it.
MIN_GUST = 1.14
#: Art. 3.4 (AASHTO LRFD 3.8.2): vertical wind on the full deck width, Pa.
VERTICAL_WIND = 0.020 * KIP / FOOT**2

#: Art. 5: span over deflection.
DEFLECTION_LIMITS = {"pedestrian": 360.0, "cantilever": 220.0, "wind": 360.0}

#: Art. 6: least fundamental frequencies without live load, Hz.
VERTICAL_FREQUENCY = 3.0
LATERAL_FREQUENCY = 1.3

#: Art. 3.7: the rows of AASHTO LRFD Table 3.4.1-1 a pedestrian bridge is designed for.
LIMIT_STATES = (
    "Strength I",
    "Strength III",
    "Extreme Event I",
    "Service I",
    "Service II",
    "Fatigue I",
)
#: Art. 3.7: the load factor of Fatigue I.
FATIGUE_FACTOR = 1.0


@dataclass(frozen=True)
class MaintenanceVehicle:
    name: str
    axles: tuple[Axle, ...]
    wheel_spacing: float = VEHICLE_WHEEL_SPACING

    @property
    def weight(self) -> float:
        return sum(a.load for a in self.axles)


#: The names of Table 3.2-1, lightest first.
MAINTENANCE_VEHICLES = tuple(name for _, name, _, _ in reversed(_VEHICLES))


def vehicle_named(name: str) -> MaintenanceVehicle:
    """The vehicle ``name`` of Table 3.2-1 (``"H5"`` or ``"H10"``), front axle first.

    Raises:
        KeyError: the Guide names no such vehicle.
    """
    for _, known, front, rear in _VEHICLES:
        if known == name:
            return MaintenanceVehicle(name, (Axle(front, 0.0), Axle(rear, VEHICLE_AXLE_SPACING)))
    raise KeyError(f"{name} is not a vehicle of Table 3.2-1 ({', '.join(MAINTENANCE_VEHICLES)}).")


def maintenance_vehicle(clear_width: float) -> MaintenanceVehicle | None:
    """The design vehicle of Table 3.2-1 for a clear deck ``clear_width`` m wide.

    ``None`` under 7 ft: the Guide names no vehicle there. The load applies
    only where vehicles are not kept off by permanent physical means.
    """
    for least, name, _, _ in _VEHICLES:
        if clear_width > least + 1e-9 or (name == "H5" and clear_width >= least - 1e-9):
            return vehicle_named(name)
    return None


def signs_wind_pressure(
    speed: float,
    *,
    kz: float = 1.0,
    gust: float = MIN_GUST,
    importance: float = WIND_IMPORTANCE,
    drag: float = 2.0,
) -> float:
    """``Pz`` of AASHTO Signs Eq. 3-1, Pa, for a wind ``speed`` m/s (Art. 3.4).

    ``0.00256 Kz G V² Ir Cd`` psf with ``V`` in mph, as the Guide's Design
    Example writes it. ``kz`` and ``drag`` come from AASHTO Signs (Table 3-5,
    Table 3-6), which the Guide does not reprint: the example takes 1.00 and
    2.0 for a truss.
    """
    if gust < MIN_GUST - 1e-12:
        raise AashtoError("the gust effect factor of AASHTO Signs is at least 1.14")
    mph = speed / MPH
    return 0.00256 * kz * gust * mph**2 * importance * drag * PSF


def vertical_wind_line(deck_width: float) -> float:
    """The uplift per length of Art. 3.4, N/m, at the windward quarter point of the deck."""
    return VERTICAL_WIND * deck_width


def vibration_limit_frequency(weight: float) -> float:
    """``2.86 ln(180 / W)`` of Eq. 6-1, Hz, for a dead weight ``weight`` N."""
    return 2.86 * math.log(180.0 / (weight / KIP))


def vibration_limit_weight(frequency: float) -> float:
    """``180 e^(-0.35 f)`` of Eq. 6-2 in newtons."""
    return 180.0 * math.exp(-0.35 * frequency) * KIP


@dataclass(frozen=True)
class VibrationCheck:
    vertical: float
    lateral: float | None
    weight: float
    vertical_ok: bool
    """Above 3.0 Hz, or Eq. 6-1 / 6-2 met."""
    lateral_ok: bool | None
    eq_6_1: float
    """The least frequency of Eq. 6-1, Hz."""
    eq_6_2: float
    """The least weight of Eq. 6-2, N."""


def vibration_check(vertical: float, weight: float, lateral: float | None = None) -> VibrationCheck:
    """Art. 6 for the fundamental frequencies without live load (Hz) and the dead ``weight`` (N)."""
    eq1 = vibration_limit_frequency(weight)
    eq2 = vibration_limit_weight(vertical)
    ok = vertical > VERTICAL_FREQUENCY or vertical >= eq1 or weight >= eq2
    lateral_ok = None if lateral is None else lateral > LATERAL_FREQUENCY
    return VibrationCheck(vertical, lateral, weight, ok, lateral_ok, eq1, eq2)


def beam_frequency(deflection: float, gravity: float = 9.80665) -> float:
    """``0.18 √(g / Δ)``, Hz: a simply supported uniform beam whose own weight deflects it ``deflection`` m."""
    if deflection <= 0.0:
        raise AashtoError("the dead load deflection must be positive")
    return 0.18 * math.sqrt(gravity / deflection)


# --------------------------------------------------------- half-through truss
#: Table 7.1.2-1: number of panels n → (1/K, C L / Pc) from 1/K = 1 down to C L / Pc = 0.
_TABLE_7_1_2_1: dict[int, tuple[tuple[float, float], ...]] = {}
_ROWS = (
    1.000,
    0.980,
    0.960,
    0.950,
    0.940,
    0.920,
    0.900,
    0.850,
    0.800,
    0.750,
    0.700,
    0.650,
    0.600,
    0.550,
    0.500,
    0.450,
    0.400,
    0.350,
    0.300,
)
_COLUMNS: dict[int, tuple[float | None, ...]] = {
    4: (
        3.686,
        None,
        None,
        None,
        None,
        None,
        3.352,
        None,
        2.961,
        None,
        2.448,
        None,
        2.035,
        None,
        1.750,
        None,
        1.232,
        None,
        0.121,
    ),
    6: (
        3.616,
        3.284,
        3.000,
        None,
        2.754,
        2.643,
        2.593,
        2.460,
        2.313,
        2.147,
        1.955,
        1.739,
        1.639,
        1.517,
        1.362,
        1.158,
        0.886,
        0.530,
        0.187,
    ),
    8: (
        3.660,
        2.944,
        2.665,
        2.595,
        None,
        None,
        2.263,
        2.013,
        1.889,
        1.750,
        1.595,
        1.442,
        1.338,
        1.211,
        1.047,
        0.829,
        0.627,
        0.434,
        0.249,
    ),
    10: (
        3.714,
        2.806,
        2.542,
        None,
        2.303,
        2.146,
        2.045,
        1.794,
        1.629,
        1.501,
        1.359,
        1.236,
        1.133,
        1.007,
        0.847,
        0.714,
        0.555,
        0.352,
        0.170,
    ),
    12: (
        3.754,
        2.787,
        2.456,
        None,
        2.252,
        2.094,
        1.951,
        1.709,
        1.480,
        1.344,
        1.200,
        1.087,
        0.985,
        0.860,
        0.750,
        0.624,
        0.454,
        0.323,
        0.203,
    ),
    14: (
        3.785,
        2.771,
        2.454,
        None,
        2.254,
        2.101,
        1.968,
        1.681,
        1.456,
        1.273,
        1.111,
        0.988,
        0.878,
        0.768,
        0.668,
        0.537,
        0.428,
        0.292,
        0.183,
    ),
    16: (
        3.809,
        2.774,
        2.479,
        None,
        2.282,
        2.121,
        1.981,
        1.694,
        1.465,
        1.262,
        1.088,
        0.940,
        0.808,
        0.708,
        0.600,
        0.500,
        0.383,
        0.280,
        0.187,
    ),
}
#: The rows below 1/K = 0.300 of each column, down to C L / Pc = 0.
_TAILS: dict[int, tuple[tuple[float, float], ...]] = {
    4: ((0.293, 0.0),),
    6: ((0.259, 0.0),),
    8: ((0.250, 0.135), (0.200, 0.045), (0.180, 0.0)),
    10: ((0.250, 0.107), (0.200, 0.068), (0.150, 0.017), (0.139, 0.0)),
    12: ((0.250, 0.103), (0.200, 0.055), (0.150, 0.031), (0.114, 0.0)),
    14: ((0.250, 0.121), (0.200, 0.053), (0.150, 0.029), (0.100, 0.003), (0.097, 0.0)),
    16: ((0.250, 0.112), (0.200, 0.070), (0.150, 0.025), (0.100, 0.010), (0.085, 0.0)),
}
for _n, _column in _COLUMNS.items():
    _pairs = [(k, v) for k, v in zip(_ROWS, _column, strict=True) if v is not None]
    _TABLE_7_1_2_1[_n] = tuple(_pairs) + _TAILS[_n]
PANEL_COUNTS = tuple(sorted(_TABLE_7_1_2_1))
#: Art. 7.1.2: the critical load is 1.33 times the factored compression.
CRITICAL_LOAD_FACTOR = 1.33


def _inverse_k(ratio: float, panels: int) -> float:
    pairs = _TABLE_7_1_2_1[panels]
    inverse = np.array([p[0] for p in pairs])[::-1]
    ratios = np.array([p[1] for p in pairs])[::-1]
    # Above the last row the chord is braced: 1/K = 1 (the table stops there).
    return float(np.interp(ratio, ratios, inverse, left=float(inverse[0]), right=1.0))


def top_chord_k(stiffness: float, length: float, compression: float, panels: int) -> float:
    """``K`` of the top chord of a half-through truss by Table 7.1.2-1.

    ``stiffness`` C of the U-frame, N/m; ``length`` between panel points, m;
    ``compression`` the factored compressive force of the chord, N (``Pc`` is
    1.33 times it); ``panels`` n, interpolated between the table's columns and
    rows (the Guide allows it). Past the first row (``1/K`` = 1) ``K`` is 1.

    Raises:
        AashtoError: ``n`` outside 4 to 16, or no stiffness.
    """
    if compression <= 0.0:
        return 1.0
    if not PANEL_COUNTS[0] <= panels <= PANEL_COUNTS[-1]:
        raise AashtoError("Table 7.1.2-1 covers 4 to 16 panels")
    ratio = stiffness * length / (CRITICAL_LOAD_FACTOR * compression)
    if ratio <= 0.0:
        raise AashtoError("C L / Pc must be positive: the U-frames do not hold the chord")
    if panels in _TABLE_7_1_2_1:
        inverse = _inverse_k(ratio, panels)
    else:
        below = max(n for n in PANEL_COUNTS if n < panels)
        above = min(n for n in PANEL_COUNTS if n > panels)
        t = (panels - below) / (above - below)
        inverse = (1.0 - t) * _inverse_k(ratio, below) + t * _inverse_k(ratio, above)
    return 1.0 / inverse


def u_frame_stiffness(
    modulus: float, height: float, width: float, vertical_inertia: float, floorbeam_inertia: float
) -> float:
    """C = E / (h² (h / 3 Ic + b / 2 Ib)), N/m, of a U-frame (the Guide's example, after Galambos).

    ``height`` h from the floorbeam to the chord's centre, ``width`` b the
    floorbeam's span between the trusses, ``vertical_inertia`` Ic and
    ``floorbeam_inertia`` Ib, all in SI.
    """
    return modulus / (
        height**2 * (height / (3.0 * vertical_inertia) + width / (2.0 * floorbeam_inertia))
    )


#: Art. 7.1.1: the lateral force is at least 0.003 times the chord force.
MIN_LATERAL_RATIO = 0.003


def lateral_frame_force(k: float, average_compression: float) -> float:
    """Art. 7.1.1: the lateral force at the top of a truss vertical, ``0.01 / K`` of the
    average factored compression of the two top chord members beside it (at least 0.003)."""
    return max(0.01 / k, MIN_LATERAL_RATIO) * average_compression


def end_post_force(axial: float) -> float:
    """Art. 7.1.1: an end post is a cantilever with 1.0 % of its axial load at its upper end."""
    return 0.01 * abs(axial)
