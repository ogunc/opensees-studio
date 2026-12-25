"""AASHTO LRFD 9th edition (2020), Art. 3.8: wind on the structure (WS).

Read from Section 3 of the specifications; the numbers are AASHTO's, in US
customary units, and the functions here take and return SI (m/s, m, Pa):

* :func:`exposure_coefficient` - ``KZ`` of Eqs. 3.8.1.2.1-2 to -4 (exposure
  B, C, D), with the structure height never below 33.0 ft; it applies to the
  Strength III and Service IV combinations, the others take 1.0;
* :func:`design_pressure` - Eq. 3.8.1.2.1-1, ``PZ = 2.56e-6 V² KZ G CD`` ksf
  with V in mph;
* :data:`GUST_FACTOR` (Table 3.8.1.2.1-1) and :data:`DRAG_COEFFICIENTS`
  (Table 3.8.1.2.1-2);
* :data:`FIXED_SPEEDS` - Table 3.8.1.1.2-1: Strength V 80 mph, Service I
  70 mph (Strength III from the map, Service IV 0.75 of it);
* :data:`VERTICAL_WIND` - Art. 3.8.2: 0.020 ksf (Strength III) and 0.010 ksf
  (Service IV) upward, times the width of the deck, at its windward quarter
  point, only with the wind perpendicular to the bridge.

Pure: no Qt, no OpenSees.
"""

from __future__ import annotations

import math

from opensees_studio.core.bridges.aashto_lrfd import FOOT, KSF, AashtoError

#: One mile per hour in m/s.
MPH = 0.44704

#: Least structure height in ``KZ`` (Art. 3.8.1.2.1), m.
MIN_HEIGHT = 33.0 * FOOT

#: Eqs. 3.8.1.2.1-2 to -4: ``(z0 ft, constant, divisor)`` per exposure category.
_KZ_CONSTANTS = {
    "B": (0.9834, 6.87, 345.6),
    "C": (0.0984, 7.35, 478.4),
    "D": (0.0164, 7.65, 616.1),
}

#: Table 3.8.1.2.1-1.
GUST_FACTOR = {"sound barrier": 0.85, "other": 1.00}

#: Table 3.8.1.2.1-2: component -> (windward, leeward); None where the table
#: has no leeward value.
DRAG_COEFFICIENTS: dict[str, tuple[float, float | None]] = {
    "girder": (1.3, None),
    "truss sharp-edged": (2.0, 1.0),
    "truss round": (1.0, 0.5),
    "substructure": (1.6, None),
    "sound barrier": (1.2, None),
}

#: Table 3.8.1.1.2-1: the speeds that do not come from the map, m/s.
FIXED_SPEEDS = {"Strength V": 80.0 * MPH, "Service I": 70.0 * MPH}
#: Service IV takes this fraction of the Strength III speed (Table 3.8.1.1.2-1).
SERVICE_IV_SPEED_RATIO = 0.75

#: Art. 3.8.2, upward pressure on the width of the deck, Pa.
VERTICAL_WIND = {"Strength III": 0.020 * KSF, "Service IV": 0.010 * KSF}


def exposure_coefficient(height: float, exposure: str) -> float:
    """``KZ`` (Eqs. 3.8.1.2.1-2 to -4) at ``height`` m above the ground or water.

    The structure height is never taken below 33.0 ft (Art. 3.8.1.2.1).
    """
    try:
        z0, constant, divisor = _KZ_CONSTANTS[exposure.upper()]
    except KeyError:
        raise AashtoError(f"Wind exposure must be B, C or D, not {exposure!r}.") from None
    z = max(height, MIN_HEIGHT) / FOOT
    return (2.5 * math.log(z / z0) + constant) ** 2 / divisor


def design_pressure(speed: float, kz: float = 1.0, gust: float = 1.0, drag: float = 1.0) -> float:
    """``PZ`` of Eq. 3.8.1.2.1-1 in Pa, ``speed`` the 3-second gust in m/s."""
    if speed < 0.0:
        raise AashtoError("The wind speed cannot be negative.")
    v = speed / MPH
    return 2.56e-6 * v * v * kz * gust * drag * KSF


__all__ = [
    "DRAG_COEFFICIENTS",
    "FIXED_SPEEDS",
    "GUST_FACTOR",
    "MIN_HEIGHT",
    "MPH",
    "SERVICE_IV_SPEED_RATIO",
    "VERTICAL_WIND",
    "design_pressure",
    "exposure_coefficient",
]
