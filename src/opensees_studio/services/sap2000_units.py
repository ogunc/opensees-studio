"""Units and local axes of SAP2000's text format, for :mod:`services.sap2000_text`.

``CurrUnits`` (``"KN, m, C"``) names the file's force and length units: they give the
factors to a project's unit system and the system a file opens in. SAP2000's frame
triad (local 2 up in the member's vertical plane) and where it lands on OpenSees'
local y and z. No Qt, no OpenSeesPy.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.core.units import UnitSystem, metres_per_unit, newtons_per_unit, system_of
from opensees_studio.services.s3d_import import UnitScale

_KIP_N = 4448.2216152605


_LBF_N = 4.4482216152605


_KGF_N = 9.80665


#: Force unit of ``CurrUnits`` (lower case) → newtons.
FORCE_UNITS: dict[str, float] = {
    "lb": _LBF_N,
    "kip": _KIP_N,
    "n": 1.0,
    "kn": 1e3,
    "kgf": _KGF_N,
    "tonf": 1e3 * _KGF_N,
}


#: Length unit of ``CurrUnits`` (lower case) → metres.
LENGTH_UNITS: dict[str, float] = {
    "in": 0.0254,
    "ft": 0.3048,
    "mm": 1e-3,
    "cm": 1e-2,
    "m": 1.0,
}


#: The project system a file opens in, by its length unit (US forces get the US systems).
_DEFAULT_TARGET: dict[str, UnitSystem] = {
    "in": UnitSystem.US_IN_KIP,
    "ft": UnitSystem.US_FT_KIP,
    "mm": UnitSystem.SI_MM_N,
    "cm": UnitSystem.SI_M_N,
    "m": UnitSystem.SI_M_N,
}


#: Cosine above which two local axes count as the same direction (about 0.06°).
_ALIGNED = 1.0 - 1e-6


#: SAP2000 calls a member vertical when the sine of its angle to Z is below this.
_VERTICAL_SINE = 1e-3


class Sap2000TextError(RuntimeError):
    """The file cannot be read as SAP2000 text, or does not make a valid project."""


def parse_units(text: str) -> tuple[str, str]:
    """``"KN, m, C"`` → ``("kn", "m")``.

    Raises:
        Sap2000TextError: on a force or length unit this module does not know.
    """
    parts = [p.strip().lower() for p in text.split(",")]
    if len(parts) < 2 or parts[0] not in FORCE_UNITS or parts[1] not in LENGTH_UNITS:
        raise Sap2000TextError(
            f"Unknown units {text!r}: the force must be one of lb, Kip, N, KN, Kgf, Tonf and "
            "the length one of in, ft, mm, cm, m."
        )
    return parts[0], parts[1]


def temperature_unit(units: str) -> str | None:
    """The temperature unit of ``CurrUnits`` (``"C"`` or ``"F"``), None when it has none.

    Nothing is converted: a temperature load and the thermal expansion of its
    material are both read in it, so the strain they make is the file's.
    """
    parts = [p.strip().upper() for p in units.split(",")]
    return parts[2] if len(parts) > 2 and parts[2] in ("C", "F") else None


def unit_scale(units: str, target: UnitSystem) -> UnitScale:
    """Factors from the file's ``CurrUnits`` to the project system ``target``."""
    force, length = parse_units(units)
    return UnitScale(
        length=LENGTH_UNITS[length] / metres_per_unit(target),
        force=FORCE_UNITS[force] / newtons_per_unit(target),
    )


def default_target(units: str) -> UnitSystem:
    """The project system with the file's force and length units, else the closest one.

    ``"KN, m, C"`` opens in SI (m, kN): before 0.0.84 the system was chosen from
    the length alone (SI m-N, every force a thousand times larger in number). A
    pair no system has (kip and m, kN and in) keeps the rule it always had.
    """
    force, length = parse_units(units)
    own = system_of(LENGTH_UNITS[length], FORCE_UNITS[force])
    if own is not None:
        return own
    if length in ("m", "cm") and force in ("lb", "kip"):
        return UnitSystem.US_FT_KIP
    if length in ("in", "ft") and force not in ("lb", "kip"):
        return UnitSystem.SI_M_N
    return _DEFAULT_TARGET[length]


def sap_local_axes(
    p_i: np.ndarray, p_j: np.ndarray, angle: float = 0.0
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """SAP2000's frame triad ``(1, 2, 3)``: 2 up in the member's vertical plane, turned by ``angle``°.

    A vertical member has 2 along global +X. The angle turns 2 and 3 about 1.
    """
    e1 = (p_j - p_i) / float(np.linalg.norm(p_j - p_i))
    up = np.array([0.0, 0.0, 1.0])
    if float(np.linalg.norm(np.cross(e1, up))) < _VERTICAL_SINE:
        e2 = np.array([1.0, 0.0, 0.0])
    else:
        e2 = up - float(np.dot(up, e1)) * e1
    e2 = e2 - float(np.dot(e2, e1)) * e1
    e2 /= float(np.linalg.norm(e2))
    e3 = np.cross(e1, e2)
    if angle:
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        e2, e3 = c * e2 + s * e3, -s * e2 + c * e3
    return e1, e2, e3


@dataclass(frozen=True)
class _Orientation:
    """Where SAP2000's local 2 and 3 of one member land on OpenSees' y and z."""

    two_on_y: bool
    """SAP2000's 2 is (±) OpenSees' y: I33 → Iz, AS2 → As2, M3 → M3. Else 2 is on z."""
    exact: bool
    """The triads agree up to that swap and signs; False for any other turn."""


def _orientation(
    ndm: int, p_i: np.ndarray, p_j: np.ndarray, angle: float, turn: float = 0.0
) -> _Orientation:
    """Where SAP2000's 2 lands for a member whose own local-axis angle is ``turn``."""
    ours = frame_local_axes(ndm, p_i.tolist(), p_j.tolist(), turn)
    assert ours is not None  # zero-length members are refused before
    _, e2, _ = sap_local_axes(p_i, p_j, angle)
    on_y, on_z = abs(float(np.dot(e2, ours[1]))), abs(float(np.dot(e2, ours[2])))
    return _Orientation(two_on_y=on_y > on_z, exact=max(on_y, on_z) >= _ALIGNED)


def reader_angle(p_i: np.ndarray, p_j: np.ndarray, angle: float) -> float:
    """The local-axis angle of a 3D member that puts OpenSees' z on SAP2000's 2 turned by
    ``angle``: the inverse of :func:`writer_angle`, so a frame turned by any angle reads
    back turned, not at the nearest quarter turn."""
    base = writer_angle(3, p_i, p_j, 0.0)
    step = writer_angle(3, p_i, p_j, 10.0) - base
    sense = 1.0 if math.isclose(math.remainder(step, 360.0), 10.0, abs_tol=1e-6) else -1.0
    turn = math.remainder(sense * (angle - base), 360.0)
    rounded = round(turn, 9)
    return 0.0 if rounded in (0.0, -0.0) else rounded


def writer_angle(
    ndm: int, p_i: np.ndarray, p_j: np.ndarray, local_axis_angle: float = 0.0
) -> float:
    """The local-axis angle (degrees) that puts SAP2000's 2 on OpenSees' z (y in 2D)."""
    ours = frame_local_axes(ndm, p_i.tolist(), p_j.tolist(), local_axis_angle)
    assert ours is not None
    target = ours[1] if ndm == 2 else ours[2]
    _, e2, e3 = sap_local_axes(p_i, p_j)
    angle = math.degrees(math.atan2(float(np.dot(target, e3)), float(np.dot(target, e2))))
    rounded = round(angle, 9)
    return 0.0 if rounded in (0.0, -0.0) else rounded
