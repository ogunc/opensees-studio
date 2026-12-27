"""ASCE Manual of Practice No. 74 (4th ed., 2020): wind and ice on a transmission line.

*Guidelines for Electrical Transmission Line Structural Loading*, chapter 2
(weather-related loads) and section 4.5 (loads at wire attachment points).
SI throughout (m, m/s, N, Pa); the manual's equations are in feet, so the
heights go through feet where an equation is written in them.

* Wind force (Eq. 2-1): ``F = Q Kz Kzt V² G Cf A`` with ``Q = 0.613``
  (Eq. 2-2) and ``V`` the 3-second gust at 10 m in Exposure C for the chosen
  mean recurrence interval (100 years recommended, 1.5.1).
* ``Kz = 2.01 (zh/zg)^(2/α)`` for ``33 ft ≤ zh ≤ zg`` (Eq. 2-3, Table 2-1);
  Table 2-2 holds the 33 ft value below it.
* Gust response factors (Eqs. 2-4 to 2-8, Table 2-3):
  ``G = (1 + 4.6 Iz B)/(1 + 6.1 Iz)``, ``Iz = cexp (33/zh)^(1/6)``,
  ``Bt = √(1/(1 + 0.56 zh/Ls))`` for the structure (``zh`` = two thirds of
  its height, 2.1.4.3) and ``Bw = √(1/(1 + 0.8 S/Ls))`` for the wires
  (``zh`` = the average height of the attachments, ``S`` the wind span).
* Wires: ``Cf = 1.0`` (Eq. 2-11), ``cos² Ψ`` with a yawed wind (Eq. 2-12).
* Latticed towers: ``Cf`` of Table 2-4 (ASCE 7-16), times
  ``0.51 Φ² + 0.57 ≤ 1`` for round members (Eq. 2-13), and on a face the
  wind angle magnification ``δΨ = 1 + 0.2 sin²(2Ψ)`` (Eq. 2-14a).
* Glaze ice (2.3.4): ``tz = t (z/10 m)^0.10`` (Eq. 2-17b), times ``Kzt^0.35``
  on a hill; ``Wi = 0.0282 (d + tz) tz`` N/m with mm (Eq. 2-18).
* At an attachment (Eqs. 4-2, 4-3 and the example of 5.0.2):
  ``T = wh × wind span + 2 H sin(Δ/2)`` and ``V = wv × weight span + hardware``,
  with the horizontal tension ``H`` of the wire in that weather.
* Load factors (Appendix M.6.3): 1.0 on weather loads and on dead loads.

Pinned by the latticed suspension tower example of section 5.0.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

FT = 0.3048
#: Eq. 2-2, m/s to Pa.
Q_SI = 0.613
#: Eq. 2-11.
WIRE_CF = 1.0
#: Eq. 2-18, mm to N/m.
ICE_WEIGHT_SI = 0.0282
#: Appendix M.6.3.
WEATHER_LOAD_FACTOR = 1.0
DEAD_LOAD_FACTOR = 1.0


class Mop74Error(ValueError):
    """Numbers outside what the manual's equations cover."""


@dataclass(frozen=True)
class Exposure:
    alpha: float
    zg_ft: float
    cexp: float
    ls_ft: float


#: Tables 2-1 and 2-3.
EXPOSURES: dict[str, Exposure] = {
    "B": Exposure(7.0, 1200.0, 0.3, 170.0),
    "C": Exposure(9.5, 900.0, 0.2, 220.0),
    "D": Exposure(11.5, 700.0, 0.15, 250.0),
}


def _exposure(name: str) -> Exposure:
    try:
        return EXPOSURES[name]
    except KeyError:
        raise Mop74Error(f"Exposure {name!r} is not B, C or D.") from None


def _height_ft(z: float) -> float:
    if z < 0.0:
        raise Mop74Error("A height above ground is not negative.")
    return z / FT


def kz(z: float, exposure: str = "C") -> float:
    """Eq. 2-3 at ``z`` m, held at 33 ft below it and at ``zg`` above it."""
    e = _exposure(exposure)
    zf = min(max(_height_ft(z), 33.0), e.zg_ft)
    return 2.01 * float((zf / e.zg_ft) ** (2.0 / e.alpha))


def turbulence(zh: float, exposure: str = "C") -> float:
    """Eq. 2-6 at the effective height ``zh`` m."""
    zf = _height_ft(zh)
    if zf <= 0.0:
        raise Mop74Error("The effective height must be positive.")
    return _exposure(exposure).cexp * float((33.0 / zf) ** (1.0 / 6.0))


def gust_structure(height: float, exposure: str = "C") -> float:
    """Gt of Eqs. 2-4 and 2-7 for a structure ``height`` m tall (``zh`` = 2/3 of it)."""
    zh = 2.0 * height / 3.0
    iz = turbulence(zh, exposure)
    bt = math.sqrt(1.0 / (1.0 + 0.56 * _height_ft(zh) / _exposure(exposure).ls_ft))
    return (1.0 + 4.6 * iz * bt) / (1.0 + 6.1 * iz)


def gust_wire(zh: float, wind_span: float, exposure: str = "C") -> float:
    """Gw of Eqs. 2-5 and 2-8 for wires at ``zh`` m over a ``wind_span`` m."""
    if wind_span <= 0.0:
        raise Mop74Error("The wind span must be positive.")
    iz = turbulence(zh, exposure)
    bw = math.sqrt(1.0 / (1.0 + 0.8 * _height_ft(wind_span) / _exposure(exposure).ls_ft))
    return (1.0 + 4.6 * iz * bw) / (1.0 + 6.1 * iz)


def pressure(
    speed: float, z: float, gust: float, exposure: str = "C", *, kzt: float = 1.0, cf: float = 1.0
) -> float:
    """``Q Kz Kzt V² G Cf`` (Eq. 2-1), Pa."""
    if speed < 0.0:
        raise Mop74Error("The wind speed is not negative.")
    return Q_SI * kz(z, exposure) * kzt * speed**2 * gust * cf


def lattice_cf(solidity: float, faces: int = 4) -> float:
    """Table 2-4 (flat-sided members), on the solid area of one face."""
    if not 0.0 < solidity <= 1.0:
        raise Mop74Error("A solidity ratio is between 0 and 1.")
    if faces == 4:
        return 4.0 * solidity**2 - 5.9 * solidity + 4.0
    if faces == 3:
        return 3.4 * solidity**2 - 4.7 * solidity + 3.4
    raise Mop74Error("A latticed tower is square (4 faces) or triangular (3).")


def round_member_factor(solidity: float) -> float:
    """Eq. 2-13: ``0.51 Φ² + 0.57``, at most 1."""
    return min(0.51 * solidity**2 + 0.57, 1.0)


def yaw_magnification(yaw: float) -> float:
    """``δΨ = 1 + 0.2 sin²(2Ψ)`` of Eq. 2-14a, ``yaw`` in degrees from normal to the line."""
    return 1.0 + 0.2 * math.sin(math.radians(2.0 * yaw)) ** 2


def face_force(
    q_gust: float, yaw: float, transverse: tuple[float, float], longitudinal: tuple[float, float]
) -> float:
    """Eq. 2-14a: ``Fd`` for ``q_gust = Q Kz Kzt V² Gt`` and ``(Cf, A)`` of each face.

    ``transverse`` is the face parallel to the line (``Cft``, ``Amt``),
    ``longitudinal`` the one perpendicular to it (``Cfl``, ``Aml``).
    """
    c = math.cos(math.radians(yaw)) ** 2
    s = 1.0 - c
    cft, amt = transverse
    cfl, aml = longitudinal
    return q_gust * yaw_magnification(yaw) * (cft * amt * c + cfl * aml * s)


def ice_thickness(t_mri: float, z: float, *, kzt: float = 1.0) -> float:
    """Eq. 2-17b: ``t (z/10)^0.10`` (any unit of ``t``), ``z`` m, times ``Kzt^0.35`` (2.3.4.2)."""
    if t_mri < 0.0:
        raise Mop74Error("An ice thickness is not negative.")
    if t_mri == 0.0:
        return 0.0
    if not 0.0 < z < 275.0:
        raise Mop74Error("Eq. 2-17b holds between 0 and 275 m above ground.")
    return t_mri * float((z / 10.0) ** 0.10) * float(kzt**0.35)


def ice_weight(diameter: float, thickness: float) -> float:
    """Eq. 2-18: glaze ice on a wire, N/m, for a bare ``diameter`` and ``thickness`` in m."""
    return ICE_WEIGHT_SI * (diameter * 1000.0 + thickness * 1000.0) * thickness * 1000.0


@dataclass(frozen=True)
class Wire:
    """A conductor or shield wire at one attachment, SI."""

    attachment: str
    diameter: float
    """Bare diameter, m."""
    weight: float
    """N/m."""
    tension: float
    """Horizontal tension H in the weather considered, N."""
    hardware: float = 0.0
    """Weight of the insulator or hardware assembly, N."""


@dataclass(frozen=True)
class LineWeather:
    """The weather and the spans that load the wires of one hypothesis, SI."""

    speed: float
    """3-second gust at 10 m, Exposure C (ice: the concurrent speed), m/s."""
    wind_span: float
    weight_span: float
    line_angle: float = 0.0
    """Degrees."""
    yaw: float = 0.0
    """Wind direction, degrees from normal to the line."""
    exposure: str = "C"
    kzt: float = 1.0
    ice: float = 0.0
    """Nominal radial glaze ice at 10 m, m."""


@dataclass(frozen=True)
class AttachmentLoad:
    attachment: str
    vertical: float
    """N, downwards."""
    transverse: float
    """N, across the line."""
    longitudinal: float = 0.0
    pressure: float = 0.0
    """Wind pressure on the wire, Pa (before cos² Ψ)."""
    iced_diameter: float = 0.0
    """m."""


def wire_height(heights: Sequence[float]) -> float:
    """The effective height of the wires: the average of their attachments (2.1.4.3)."""
    if not heights:
        raise Mop74Error("No wire attachment to take a height from.")
    return sum(heights) / len(heights)


def attachment_loads(
    wires: Sequence[Wire], weather: LineWeather, zh: float
) -> list[AttachmentLoad]:
    """The vertical and transverse loads of each wire on its attachment (5.0.2 to 5.0.4).

    ``zh`` is the effective height of the wires, m; the ice grows to it
    (Eq. 2-17b). The loads are unfactored, which is the manual's 1.0.
    """
    if weather.weight_span < 0.0:
        raise Mop74Error("The weight span is not negative.")
    gw = gust_wire(zh, weather.wind_span, weather.exposure)
    p = pressure(weather.speed, zh, gw, weather.exposure, kzt=weather.kzt, cf=WIRE_CF)
    tz = ice_thickness(weather.ice, zh, kzt=weather.kzt) if weather.ice > 0.0 else 0.0
    yaw = math.cos(math.radians(weather.yaw)) ** 2
    angle = 2.0 * math.sin(math.radians(weather.line_angle) / 2.0)
    out: list[AttachmentLoad] = []
    for wire in wires:
        if wire.diameter <= 0.0 or wire.weight < 0.0 or wire.tension < 0.0:
            raise Mop74Error(
                f"{wire.attachment}: a wire needs a positive diameter and no negative weight "
                "or tension."
            )
        wi = ice_weight(wire.diameter, tz) if tz > 0.0 else 0.0
        di = wire.diameter + 2.0 * tz
        out.append(
            AttachmentLoad(
                wire.attachment,
                vertical=(wire.weight + wi) * weather.weight_span + wire.hardware,
                transverse=p * yaw * di * weather.wind_span + wire.tension * angle,
                pressure=p,
                iced_diameter=di,
            )
        )
    return out


def attachment_loads_kn(
    wires: Sequence[Wire], weather: LineWeather, heights: Mapping[str, float]
) -> dict[str, tuple[float, float, float]]:
    """``attachment -> (vertical, transverse, longitudinal)`` in kN, ``zh`` from ``heights`` (m)."""
    missing = [w.attachment for w in wires if w.attachment not in heights]
    if missing:
        raise Mop74Error(f"No attachment {missing[0]!r} on the tower.")
    zh = wire_height([heights[w.attachment] for w in wires])
    return {
        a.attachment: (a.vertical / 1000.0, a.transverse / 1000.0, a.longitudinal / 1000.0)
        for a in attachment_loads(wires, weather, zh)
    }


__all__ = [
    "DEAD_LOAD_FACTOR",
    "EXPOSURES",
    "WEATHER_LOAD_FACTOR",
    "AttachmentLoad",
    "LineWeather",
    "Mop74Error",
    "Wire",
    "attachment_loads",
    "attachment_loads_kn",
    "face_force",
    "gust_structure",
    "gust_wire",
    "ice_thickness",
    "ice_weight",
    "kz",
    "lattice_cf",
    "pressure",
    "round_member_factor",
    "wire_height",
    "yaw_magnification",
]
