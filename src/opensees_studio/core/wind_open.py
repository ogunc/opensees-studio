"""Wind on open structures and objects: signs, free walls, lattices, chimneys, small towers.

:mod:`opensees_studio.core.wind` gives the pressures on a closed building. A
sign, a lattice tower, a chimney or a tank is loaded differently: a **net**
pressure coefficient (windward push and leeward suction together) on the area
the wind sees, ``F = pz A`` with ``pz`` from the code's velocity. Everything is
SI (metres, m/s, N/m²), as in :mod:`core.wind`.

**RNC-07, Título IV, Art. 54** (Reglamento Nacional de la Construcción,
Nicaragua, MTI 2007), transcribed from the regulation (pages RNC-07-48 to 50):

* Caso II, isolated walls and signs (Figuras 9 and 10). A sign is ``he`` high,
  ``d`` long along its face, its top ``H`` above the ground; a sign with
  ``he/H > 0.7`` is treated as a wall (Figura 9, note).

  - Tabla 10, wind normal to the face: signs ``1.2 + 0.02 (d/he - 5)`` for
    ``0 < he/H < 0.2`` and ``1.5`` for ``0.2 <= he/H <= 0.7``; walls ``1.2``.
    It applies for ``1 <= d/he <= 20`` (walls ``1 <= d/H <= 20``); above 20 the
    coefficient is ``2.0``, and so is it for a wall with ``d/H < 1`` and a sign
    with ``d/he < 1`` and ``he/H >= 0.2``. A sign with ``d/he < 1`` and
    ``0 < he/H < 0.2`` takes the Tabla 10 expression with ``d/he`` replaced by
    its inverse.
  - Tabla 11, wind at 45°: by zones measured from the windward free edge,
    signs ``3, 1.5, 0.75`` from 0 to 2he, 2he to 4he and beyond 4he; walls
    ``2.4, 1.2, 0.6`` with ``H``. The resultant is normal to the face, with an
    eccentricity from the centroid of at least ``d/10``.
  - Tabla 12, wind parallel to the face: signs ``±1.2, ±0.6, ±0.3``, walls
    ``±1, ±0.5, ±0.25``, in the same zones.
  - Openings: the pressures are multiplied by ``Φ (2 - Φ)``, Φ the solidity
    ratio of the sign or wall.

* Caso III, lattice structures (open-web girders, trusses the wind passes
  through): ``2.0`` for flat-sided members and ``1.3`` for circular ones, on
  the projected solid area (Art. 56). Frames in several planes may count the
  shielding of the ones behind, for flat-sided members only, with the factor
  ``1 - 1.7 (Φ - 0.01 x)``, ``x`` the spacing of the frames over their depth.
* Caso IV, chimneys, silos and similar, Tabla 13: by cross-section and
  slenderness (height over the smaller side), 1, 7 and 25, interpolated in
  between: square ``1.3, 1.4, 2``; hexagonal or octagonal ``1, 1.2, 1.4``;
  circular rough ``0.7, 0.8, 0.9``; circular smooth ``0.5, 0.6, 0.7``. The
  dynamic effects are to be considered as well (not here).
* Caso V, antennas or towers of small cross-section (square or triangular,
  largest dimension under 1 m), Ec. 31: ``Cp = 4 - 5.5 Φ``, not below 1.8;
  times 0.7 when the members are tubes.

Where the regulation is silent, the choices made here are said in each
function: a slenderness of Tabla 13 outside 1 to 25 takes the end value, and the
shielding factor of Caso III is kept between 0 and 1.

ASCE 7 Chapter 29 (signs, walls, chimneys, open frames, trussed towers) is
:mod:`opensees_studio.core.wind_open_asce`.

This module is part of ``core``: no Qt, no openseespy.
"""

from __future__ import annotations

import itertools

from opensees_studio.core.wind import Profile, WindError, _interpolate, rnc07_pressure, steps

#: Tabla 13: cross-section -> ``(slenderness, Cp)`` at 1, 7 and 25.
RNC07_CHIMNEY_CP: dict[str, tuple[tuple[float, float], ...]] = {
    "square": ((1.0, 1.3), (7.0, 1.4), (25.0, 2.0)),
    "octagonal": ((1.0, 1.0), (7.0, 1.2), (25.0, 1.4)),
    "circular_rough": ((1.0, 0.7), (7.0, 0.8), (25.0, 0.9)),
    "circular_smooth": ((1.0, 0.5), (7.0, 0.6), (25.0, 0.7)),
}

#: Labels of :data:`RNC07_CHIMNEY_CP`, in its order.
RNC07_CHIMNEY_LABELS: dict[str, str] = {
    "square": "Square",
    "octagonal": "Hexagonal or octagonal",
    "circular_rough": "Circular, rough surface",
    "circular_smooth": "Circular, smooth surface",
}

#: Tabla 11 (45°) and Tabla 12 (parallel): Cp by zone from the windward free edge.
_OBLIQUE = {"sign": (3.0, 1.5, 0.75), "wall": (2.4, 1.2, 0.6)}
_PARALLEL = {"sign": (1.2, 0.6, 0.3), "wall": (1.0, 0.5, 0.25)}

#: Caso V applies below this largest cross-section dimension, m.
SMALL_TOWER_MAX_WIDTH = 1.0


def _positive(**values: float) -> None:
    for name, value in values.items():
        if not value > 0.0:
            raise WindError(f"{name} must be positive.")


def _solidity(phi: float) -> None:
    if not 0.0 < phi <= 1.0:
        raise WindError("The solidity ratio Φ is between 0 (open) and 1 (solid).")


def rnc07_is_wall(he: float, top: float) -> bool:
    """Figura 9, note: a sign whose height is more than 0.7 of its top's is a wall."""
    _positive(he=he, top=top)
    if he > top + 1e-9:
        raise WindError("A sign cannot be taller than the height of its top.")
    return he / top > 0.7


def rnc07_sign_normal_cp(d: float, he: float, top: float) -> float:
    """Tabla 10, wind normal to a sign ``d`` long and ``he`` high whose top is at ``top``.

    A sign with ``he/top > 0.7`` is a wall (:func:`rnc07_wall_normal_cp` with
    ``H = top``).
    """
    _positive(d=d, he=he, top=top)
    if rnc07_is_wall(he, top):
        return rnc07_wall_normal_cp(d, top)
    ratio = d / he
    low = he / top < 0.2
    if ratio > 20.0:
        return 2.0
    if ratio < 1.0:
        if not low:
            return 2.0
        ratio = 1.0 / ratio
        if ratio > 20.0:  # the inverse is used as d/he, and so is its limit
            return 2.0
    return 1.2 + 0.02 * (ratio - 5.0) if low else 1.5


def rnc07_wall_normal_cp(d: float, height: float) -> float:
    """Tabla 10, wind normal to an isolated wall ``d`` long and ``height`` high."""
    _positive(d=d, height=height)
    ratio = d / height
    return 2.0 if ratio < 1.0 or ratio > 20.0 else 1.2


def _zones(kind: str, size: float, values: tuple[float, float, float]) -> Profile:
    _positive(size=size)
    return steps((0.0, 2.0 * size, 4.0 * size, float("inf")), values)


def rnc07_oblique_zones(kind: str, size: float) -> Profile:
    """Tabla 11, wind at 45°: Cp against the distance from the windward free edge.

    ``kind`` is ``"sign"`` (``size`` = he) or ``"wall"`` (``size`` = H). The
    resultant is normal to the face; see :func:`rnc07_oblique_eccentricity`.
    """
    if kind not in _OBLIQUE:
        raise WindError(f"Table 11 is for a sign or a wall, not {kind!r}.")
    return _zones(kind, size, _OBLIQUE[kind])


def rnc07_parallel_zones(kind: str, size: float) -> Profile:
    """Tabla 12, wind parallel to the face: the magnitude of ±Cp against the distance."""
    if kind not in _PARALLEL:
        raise WindError(f"Table 12 is for a sign or a wall, not {kind!r}.")
    return _zones(kind, size, _PARALLEL[kind])


def rnc07_oblique_eccentricity(kind: str, d: float, size: float) -> float:
    """Distance from the centroid to the 45° resultant, not below ``d/10`` (Caso II).

    The resultant of the Tabla 11 zones over the length ``d`` lies towards the
    windward edge; the regulation takes at least ``d/10``.
    """
    _positive(d=d)
    zones = rnc07_oblique_zones(kind, size)
    pieces = [0.0, *[b for b in zones.breaks if 0.0 < b < d], d]
    force = moment = 0.0
    for a, b in itertools.pairwise(pieces):
        cp = zones.at(0.5 * (a + b))
        force += cp * (b - a)
        moment += cp * (b - a) * 0.5 * (a + b)
    return max(d / 2.0 - moment / force, d / 10.0)


def rnc07_openings_factor(phi: float) -> float:
    """Caso II: ``Φ (2 - Φ)``, the reduction of a sign or wall with openings."""
    _solidity(phi)
    return phi * (2.0 - phi)


def rnc07_lattice_cp(*, round_members: bool = False) -> float:
    """Caso III: 2.0 for flat-sided members, 1.3 for circular ones."""
    return 1.3 if round_members else 2.0


def rnc07_shielding_factor(phi: float, spacing_over_depth: float) -> float:
    """Caso III: ``1 - 1.7 (Φ - 0.01 x)`` for a frame behind another, flat-sided members.

    ``x`` is the spacing of the frames over their depth. Kept between 0 and 1
    (the regulation gives no bounds; a frame behind another is never loaded
    more than in the open, nor pulled forwards).
    """
    _solidity(phi)
    if spacing_over_depth < 0.0:
        raise WindError("The spacing of the frames cannot be negative.")
    return min(1.0, max(0.0, 1.0 - 1.7 * (phi - 0.01 * spacing_over_depth)))


def rnc07_chimney_cp(shape: str, slenderness: float) -> float:
    """Tabla 13 at ``slenderness`` (height over the smaller side), interpolated.

    Outside 1 to 25 the end value is taken (the table stops there).
    """
    if shape not in RNC07_CHIMNEY_CP:
        raise WindError(f"Table 13 has no cross-section {shape!r}.")
    _positive(slenderness=slenderness)
    return _interpolate(slenderness, RNC07_CHIMNEY_CP[shape])


def rnc07_small_tower_cp(phi: float, *, tubes: bool = False, width: float = 0.0) -> float:
    """Caso V, Ec. 31: ``4 - 5.5 Φ``, not below 1.8; times 0.7 with tubes.

    ``width`` is the largest dimension of the cross-section; Caso V is for
    towers under 1 m, so a wider one is refused (use Caso III, the lattice).
    """
    _solidity(phi)
    if width >= SMALL_TOWER_MAX_WIDTH:
        raise WindError(
            "Case V is for towers less than 1 m across; a wider tower is a lattice (Case III)."
        )
    cp = max(4.0 - 5.5 * phi, 1.8)
    return 0.7 * cp if tubes else cp


def rnc07_force(cp: float, design_speed: float, area: float) -> float:
    """``pz A`` with pz of Ec. 30, N: the net force on ``area`` m² (Art. 56)."""
    if area < 0.0:
        raise WindError("An area cannot be negative.")
    return rnc07_pressure(cp, design_speed) * area


__all__ = [
    "RNC07_CHIMNEY_CP",
    "RNC07_CHIMNEY_LABELS",
    "SMALL_TOWER_MAX_WIDTH",
    "rnc07_chimney_cp",
    "rnc07_force",
    "rnc07_is_wall",
    "rnc07_lattice_cp",
    "rnc07_oblique_eccentricity",
    "rnc07_oblique_zones",
    "rnc07_openings_factor",
    "rnc07_parallel_zones",
    "rnc07_shielding_factor",
    "rnc07_sign_normal_cp",
    "rnc07_small_tower_cp",
    "rnc07_wall_normal_cp",
]
