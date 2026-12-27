"""ASCE 7 Chapter 29: wind on signs, free walls, chimneys, open frames and trussed towers.

Read from ASCE/SEI 7-22 (Sections 29.3 and 29.4, Figures 29.3-1, 29.4-1,
29.4-2 and 29.4-3, Table 26.6-1). Everything is SI (metres, N/m²), as in
:mod:`opensees_studio.core.wind`.

**Kd.** ASCE 7-22 takes the directionality factor out of the velocity
pressure, ``qz = 0.613 Kz Kzt Ke V²`` (Eq. 26.10-1), and puts it in the force,
``F = qz Kd G Cf Af`` (Eqs. 29.3-1 and 29.4-1); ASCE 7-16, which
:func:`core.wind.asce7_velocity_pressure` follows, keeps it in ``qz``. The
product is the same. Here ``qz`` never carries ``Kd``: compute it with
``asce7_velocity_pressure(..., kd=1.0)`` and pass ``Kd`` to the force
(:func:`asce7_kd` gives the value of Table 26.6-1). The ``D √qz`` limit of the
round sections uses that ``qz``, 5.3 in SI.

* Solid freestanding walls and signs, Figure 29.3-1: ``qh`` at the top ``h``.
  Cases A and B by the clearance ratio ``s/h`` and the aspect ratio ``B/s``
  (Case B with the force ``0.2 B`` off the centre toward the windward edge);
  Case C, for ``B/s ≥ 2``, by regions from the windward edge, reduced by a
  return corner (starred values) and by ``1.8 - s/h`` when ``s/h > 0.8``;
  openings under 30 % may reduce every case by ``1 - (1 - ε)^1.5``.
* Chimneys, tanks and similar, Figure 29.4-1, by ``h/D`` (1, 7, 25).
* Open signs and single-plane open frames, Figure 29.4-2, by the solidity
  ``ε`` (flat-sided or round members).
* Trussed towers, Figure 29.4-3: ``4.0ε² - 5.9ε + 4.0`` (square),
  ``3.4ε² - 4.7ε + 3.4`` (triangular), ``ε`` of one face; round members may be
  reduced by ``0.51ε² + 0.57 ≤ 1``; a square tower with the wind along its
  diagonal is multiplied by ``1 + 0.75ε ≤ 1.2``.

Choices made where the figures are silent are said in each function. No Qt,
no OpenSees.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from opensees_studio.core.wind import WindError, _interpolate

#: Table 26.6-1 for the structures of Chapter 29.
ASCE7_KD_OTHER: dict[str, float] = {
    "solid_sign": 0.85,
    "open_sign": 0.85,
    "trussed_tower": 0.85,
    "chimney_square": 0.90,
    "chimney_hexagonal": 0.95,
    "chimney_octagonal": 1.0,
    "chimney_round": 1.0,
}

#: Gust-effect factor of a rigid structure (26.11.1).
ASCE7_RIGID_GUST = 0.85

#: ``D √qz`` (m, N/m²) above which a round section is in supercritical flow (SI).
ROUND_FLOW_LIMIT = 5.3

#: Figure 29.3-1, Cases A and B: aspect ratios ``B/s`` and, per clearance ``s/h``, Cf.
_AB_ASPECT = (0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 4.0, 5.0, 10.0, 20.0, 30.0, 45.0)
_AB_ROWS: tuple[tuple[float, tuple[float, ...]], ...] = (
    (0.16, (1.95, 1.90, 1.85, 1.85, 1.80, 1.80, 1.85, 1.85, 1.85, 1.90, 1.90, 1.95)),
    (0.2, (1.95, 1.90, 1.85, 1.80, 1.80, 1.80, 1.80, 1.80, 1.85, 1.90, 1.90, 1.95)),
    (0.3, (1.95, 1.90, 1.85, 1.80, 1.80, 1.80, 1.80, 1.80, 1.80, 1.85, 1.85, 1.85)),
    (0.5, (1.95, 1.85, 1.80, 1.75, 1.75, 1.70, 1.70, 1.70, 1.70, 1.70, 1.70, 1.75)),
    (0.7, (1.90, 1.85, 1.75, 1.70, 1.65, 1.60, 1.60, 1.55, 1.55, 1.55, 1.55, 1.55)),
    (0.9, (1.85, 1.75, 1.70, 1.60, 1.55, 1.50, 1.45, 1.45, 1.40, 1.40, 1.40, 1.40)),
    (1.0, (1.80, 1.70, 1.65, 1.55, 1.45, 1.40, 1.35, 1.35, 1.30, 1.30, 1.30, 1.30)),
)

#: Figure 29.3-1, Case C: per aspect ratio ``B/s``, the regions as
#: ``(end of the region in multiples of s, Cf)``; the last one runs to the end.
_C_COLUMNS: tuple[tuple[float, tuple[tuple[float, float], ...]], ...] = (
    (2.0, ((1.0, 2.25), (2.0, 1.50))),
    (3.0, ((1.0, 2.60), (2.0, 1.70), (3.0, 1.15))),
    (4.0, ((1.0, 2.90), (2.0, 1.90), (3.0, 1.30), (10.0, 1.10))),
    (5.0, ((1.0, 3.10), (2.0, 2.00), (3.0, 1.45), (10.0, 1.05))),
    (6.0, ((1.0, 3.30), (2.0, 2.15), (3.0, 1.55), (10.0, 1.05))),
    (7.0, ((1.0, 3.40), (2.0, 2.25), (3.0, 1.65), (10.0, 1.05))),
    (8.0, ((1.0, 3.55), (2.0, 2.30), (3.0, 1.70), (10.0, 1.05))),
    (9.0, ((1.0, 3.65), (2.0, 2.35), (3.0, 1.75), (10.0, 1.00))),
    (10.0, ((1.0, 3.75), (2.0, 2.45), (3.0, 1.85), (10.0, 0.95))),
    (
        13.0,
        ((1.0, 4.00), (2.0, 2.60), (3.0, 2.00), (4.0, 1.50), (5.0, 1.35), (10.0, 0.90)),
    ),
    (
        45.0,
        ((1.0, 4.30), (2.0, 2.55), (3.0, 1.95), (4.0, 1.85), (5.0, 1.85), (10.0, 1.10)),
    ),
)
#: Beyond ``10 s`` (columns 13 and ≥ 45 only).
_C_FAR = 0.55
#: Starred values of Case C: the first region from ``B/s = 5`` on.
_C_STARRED_FROM = 5.0
#: Return-corner reduction of the starred values, by ``Lr/s``.
_RETURN_CORNER = ((0.3, 0.90), (1.0, 0.75), (2.0, 0.60))

#: Figure 29.4-1: cross-section -> Cf at ``h/D`` 1, 7 and 25.
ASCE7_CHIMNEY_CF: dict[str, tuple[float, float, float]] = {
    "square_normal": (1.3, 1.4, 2.0),
    "square_diagonal": (1.0, 1.1, 1.5),
    "octagonal": (1.0, 1.2, 1.4),
    "round_smooth": (0.5, 0.6, 0.7),
    "round_rough": (0.7, 0.8, 0.9),
    "round_very_rough": (0.8, 1.0, 1.2),
    "round_subcritical": (0.7, 0.8, 1.2),
}

#: Figure 29.4-2: solidity bands -> (flat-sided, round subcritical, round supercritical).
_OPEN_SIGN = (
    (0.1, (2.0, 1.2, 0.8)),
    (0.3, (1.8, 1.3, 0.9)),
    (0.7, (1.6, 1.5, 1.1)),
)


def _positive(**values: float) -> None:
    for name, value in values.items():
        if not (math.isfinite(value) and value > 0.0):
            raise WindError(f"{name} must be positive.")


def _solidity(epsilon: float) -> None:
    if not 0.0 < epsilon <= 1.0:
        raise WindError("The solidity ratio ε is between 0 (open) and 1 (solid).")


def asce7_kd(kind: str) -> float:
    """Kd of Table 26.6-1 for one of :data:`ASCE7_KD_OTHER`."""
    if kind not in ASCE7_KD_OTHER:
        raise WindError(f"Table 26.6-1 has no structure type {kind!r} here.")
    return ASCE7_KD_OTHER[kind]


def asce7_other_force(
    qz: float, cf: float, area: float, *, kd: float, gust: float = ASCE7_RIGID_GUST
) -> float:
    """``F = qz Kd G Cf Af`` (Eqs. 29.3-1, 29.4-1), N; ``qz`` without Kd."""
    if area < 0.0:
        raise WindError("An area cannot be negative.")
    _positive(kd=kd, gust=gust)
    return qz * kd * gust * cf * area


# ───────────────────────── solid walls and signs ─────────────────────────
def asce7_solid_sign_cf(width: float, height: float, top: float) -> float:
    """Cf of Figure 29.3-1 for Cases A and B, interpolated in ``B/s`` and ``s/h``.

    ``width`` is ``B``, ``height`` the sign's own ``s``, ``top`` its top above
    the ground ``h``. Outside the table the end rows and columns are taken
    (``s/h`` below 0.16, ``B/s`` below 0.05 or above 45).
    """
    _positive(width=width, height=height, top=top)
    if height > top * (1.0 + 1e-12):
        raise WindError("A sign cannot be taller than its top's height above the ground.")
    aspect, clearance = width / height, min(height / top, 1.0)
    by_row = [
        (ratio, _interpolate(aspect, tuple(zip(_AB_ASPECT, row, strict=True))))
        for ratio, row in _AB_ROWS
    ]
    return _interpolate(clearance, by_row)


def asce7_solid_sign_eccentricity(width: float) -> float:
    """Case B: the resultant ``0.2 B`` from the centre toward the windward edge."""
    _positive(width=width)
    return 0.2 * width


def asce7_return_corner_factor(return_over_height: float) -> float:
    """Reduction of the starred Case C values for a return corner ``Lr/s`` (interpolated).

    Below 0.3 no reduction is taken (the table starts there).
    """
    if return_over_height <= 0.0:
        return 1.0
    if return_over_height < _RETURN_CORNER[0][0]:
        return 1.0
    return _interpolate(return_over_height, _RETURN_CORNER)


def _column_value(regions: tuple[tuple[float, float], ...], far: float | None, x: float) -> float:
    for end, value in regions:
        if x <= end:
            return value
    return far if far is not None else regions[-1][1]


def asce7_solid_sign_case_c(
    width: float, height: float, top: float, *, return_corner: float = 0.0
) -> list[tuple[float, float, float]]:
    """Case C of Figure 29.3-1: ``[(start, end, Cf)]`` along the sign from its windward edge.

    Only for ``B/s ≥ 2`` (empty below). Between two columns of the table each
    region takes the straight-line interpolation of the two columns' values at
    its middle; the regions are the union of both columns' ones. ``return_corner``
    is ``Lr/s``. ``s/h > 0.8`` multiplies every value by ``1.8 - s/h`` (Note 3).
    """
    _positive(width=width, height=height, top=top)
    aspect = width / height
    if aspect < 2.0:
        return []
    clearance = min(height / top, 1.0)
    columns = [c[0] for c in _C_COLUMNS]
    aspect_used = min(aspect, columns[-1])
    upper = next(i for i, c in enumerate(columns) if aspect_used <= c)
    lower = max(upper - 1, 0)
    pair = (_C_COLUMNS[lower], _C_COLUMNS[upper])
    span = pair[1][0] - pair[0][0]
    share = 0.0 if span == 0.0 else (aspect_used - pair[0][0]) / span
    ends = sorted(
        {end for _, regions in pair for end, _ in regions if end < aspect}
        | ({10.0} if aspect > 10.0 else set())
        | {aspect}
    )
    corner = asce7_return_corner_factor(return_corner)
    out: list[tuple[float, float, float]] = []
    start = 0.0
    for end in ends:
        middle = (start + end) / 2.0
        values = []
        for ratio, regions in pair:
            far = _C_FAR if ratio > 10.0 else None
            value = _column_value(regions, far, middle)
            if middle <= 1.0 and ratio >= _C_STARRED_FROM:
                value *= corner
            values.append(value)
        cf = values[0] + (values[1] - values[0]) * share
        if clearance > 0.8:
            cf *= 1.8 - clearance
        out.append((start * height, end * height, cf))
        start = end
    return out


def asce7_solid_openings_factor(epsilon: float) -> float:
    """Note 1: ``1 - (1 - ε)^1.5`` for a wall or sign with openings under 30 %."""
    _solidity(epsilon)
    if epsilon < 0.7:
        raise WindError("With openings of 30 % or more the sign is an open sign (Figure 29.4-2).")
    return 1.0 - float((1.0 - epsilon) ** 1.5)


# ───────────────────────── chimneys, tanks ─────────────────────────
def round_flow_parameter(diameter: float, qz: float) -> float:
    """``D √qz`` (SI) that chooses between the round rows of Figures 29.4-1 and 29.4-2."""
    _positive(diameter=diameter)
    if qz < 0.0:
        raise WindError("A velocity pressure cannot be negative.")
    return diameter * math.sqrt(qz)


def asce7_chimney_cf(section: str, h_over_d: float) -> float:
    """Cf of Figure 29.4-1, interpolated in ``h/D`` (end values outside 1 to 25).

    ``section`` is one of :data:`ASCE7_CHIMNEY_CF`; a round section above the
    flow limit takes its surface row, at or below it ``round_subcritical``.
    """
    if section not in ASCE7_CHIMNEY_CF:
        raise WindError(f"Figure 29.4-1 has no cross-section {section!r}.")
    _positive(h_over_d=h_over_d)
    values = ASCE7_CHIMNEY_CF[section]
    return _interpolate(h_over_d, tuple(zip((1.0, 7.0, 25.0), values, strict=True)))


def asce7_round_section(diameter: float, qz: float, surface: str = "smooth") -> str:
    """The Figure 29.4-1 row of a round section from ``D √qz`` and its surface."""
    if surface not in ("smooth", "rough", "very_rough"):
        raise WindError(f"Unknown surface {surface!r}.")
    if round_flow_parameter(diameter, qz) <= ROUND_FLOW_LIMIT:
        return "round_subcritical"
    return f"round_{surface}"


# ───────────────────────── open signs and frames ─────────────────────────
def asce7_open_sign_cf(epsilon: float, *, round_members: bool = False, flow: float = 0.0) -> float:
    """Cf of Figure 29.4-2 for the solidity ``ε`` (on the solid area).

    ``flow`` is ``D √qz`` of a typical round member. ``ε`` of 0.7 or more is a
    solid sign (Figure 29.3-1); the bands are taken as written (below 0.1,
    0.1 to 0.3, 0.3 to 0.7), with no interpolation between them.
    """
    _solidity(epsilon)
    if epsilon >= 0.7:
        raise WindError("A sign with openings under 30 % is a solid sign (Figure 29.3-1).")
    for limit, (flat, sub, sup) in _OPEN_SIGN:
        if epsilon < limit:
            if not round_members:
                return flat
            return sub if flow <= ROUND_FLOW_LIMIT else sup
    raise AssertionError("unreachable")


# ───────────────────────── trussed towers ─────────────────────────
def asce7_tower_cf(
    epsilon: float, *, faces: int, round_members: bool = False, diagonal: bool = False
) -> float:
    """Cf of Figure 29.4-3 for a tower face of solidity ``ε`` (on its solid area).

    ``round_members`` applies Note 3 (``0.51ε² + 0.57 ≤ 1``) to the whole
    face, which is right when every member is round; a mixed face should
    weigh it per member. ``diagonal`` applies Note 4 to a square tower.
    """
    _solidity(epsilon)
    if faces == 4:
        cf = 4.0 * epsilon**2 - 5.9 * epsilon + 4.0
    elif faces == 3:
        cf = 3.4 * epsilon**2 - 4.7 * epsilon + 3.4
    else:
        raise WindError("A trussed tower is square (4 faces) or triangular (3).")
    if round_members:
        cf *= min(0.51 * epsilon**2 + 0.57, 1.0)
    if diagonal:
        if faces != 4:
            raise WindError("Note 4 (wind along the diagonal) is for square towers.")
        cf *= min(1.0 + 0.75 * epsilon, 1.2)
    return cf


def solidity(solid_areas: Sequence[float], gross_area: float) -> float:
    """``ε``: the solid area over the gross area."""
    _positive(gross_area=gross_area)
    total = sum(solid_areas)
    if total < 0.0 or total > gross_area * (1.0 + 1e-9):
        raise WindError("The solid area must lie between 0 and the gross area.")
    return total / gross_area


__all__ = [
    "ASCE7_CHIMNEY_CF",
    "ASCE7_KD_OTHER",
    "ASCE7_RIGID_GUST",
    "ROUND_FLOW_LIMIT",
    "asce7_chimney_cf",
    "asce7_kd",
    "asce7_open_sign_cf",
    "asce7_other_force",
    "asce7_return_corner_factor",
    "asce7_round_section",
    "asce7_solid_openings_factor",
    "asce7_solid_sign_case_c",
    "asce7_solid_sign_cf",
    "asce7_solid_sign_eccentricity",
    "asce7_tower_cf",
    "round_flow_parameter",
    "solidity",
]
