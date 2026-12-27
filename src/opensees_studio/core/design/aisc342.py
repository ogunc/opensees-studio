"""AISC 342-22 permissible plastic rotations of steel beams and columns (ASCE 41-23 Ch. 9).

ASCE 41-23 Chapter 9 takes the modeling parameters and acceptance criteria of
structural steel from AISC 342-22. This module holds the two tables a
pushover of a steel moment frame needs, read from the AISC 342-22 text:

- **Table C2.2**, beams in flexure: a highly ductile section (every element
  ``λ ≤ λhd``) has ``a = 9θy``, ``b = 11θy``, ``c = 0.6`` and IO/LS/CP =
  ``0.25a / a / b``; a section that is not moderately ductile (``λ ≥ λmd``)
  ``a = 4θy``, ``b = 6θy``, ``c = 0.2`` and ``0.25a / 0.75a / a``; between the
  two, linear interpolation per element and the lowest value governs.
  ``θy = MCE LCL / 6EI`` (Eq. C2-2, shear deformation left out, η = 0).
- **Table C3.6**, columns in flexure with axial compression: line 1 (highly
  ductile) ``a = 5.5 (h/tw)^-0.95 (L/ry)^-0.5 (1 - PG/Pye)^2.4 ≤ 0.07``,
  ``b = 20 (h/tw)^-0.9 (L/ry)^-0.5 (1 - PG/Pye)^3.4 ≤ 0.07``; line 2 (not
  moderately ductile) ``a = 1.2 (1 - PG/Pye)^1.2 (1.4 L/ry + 0.1 h/tw + 0.9
  bf/2tf)^-1 - 0.0023 ≥ 0``, ``b = 2.5 (1 - PG/Pye)^1.8 (0.1 L/ry + 0.2 h/tw
  + 2.7 bf/2tf)^-1 - 0.0097 ≥ 0``; IO/LS/CP = ``0.5a / 0.75b / b``; with
  ``PG/Pye > 0.6`` (or ``a = 0``) the column must stay elastic. In tension,
  ``PG/Pye < 0.2`` takes ``a = 9θy``, ``b = 11θy`` and ``θy / a / b``.
  ``θy = MCE LCL / 6 τb E I`` (Eq. C3-15) with MCE of Eq. C3-5/C3-6.

The limits ``λhd`` and ``λmd`` are AISC 341-22 Table D1.1 with ``Ry Fy``
replaced by ``Fye`` and ``Pr`` by ``PG`` (``core.design.aisc341``). The
nonlinear procedures of ASCE 41-23 bound the material properties (6.2.3.2)
instead of applying a knowledge factor, so κ enters only the axial limit of
Eq. C3-5/C3-6.

Pure: dimensions and forces in any consistent units.
"""

from __future__ import annotations

from dataclasses import dataclass

from opensees_studio.core.design.aisc341 import Role, member_limits

#: Performance levels in increasing order of damage.
LEVELS = ("IO", "LS", "CP")


@dataclass(frozen=True)
class HingeLimits:
    """Modeling parameters and permissible plastic rotations of one hinge."""

    theta_y: float
    a: float
    b: float
    c: float
    io: float
    ls: float
    cp: float
    table: str
    """``"C2.2"`` or ``"C3.6"``, with the line used."""
    elastic: bool = False
    """True where the component shall remain elastic for flexure (PG/Pye > 0.6 or a = 0)."""

    def state(self, plastic_rotation: float) -> str:
        """The best level the rotation meets (``"IO"``, ``"LS"``, ``"CP"``) or ``">CP"``."""
        theta = abs(plastic_rotation)
        if self.elastic:
            return "IO" if theta <= 1e-12 else ">CP"
        if theta <= self.io:
            return "IO"
        if theta <= self.ls:
            return "LS"
        if theta <= self.cp:
            return "CP"
        return ">CP"


def interpolation(ratio: float, lam_hd: float, lam_md: float) -> float:
    """0 for ``ratio ≤ λhd`` (line 1), 1 for ``ratio ≥ λmd`` (line 2), linear between."""
    if ratio <= lam_hd:
        return 0.0
    if ratio >= lam_md or lam_md <= lam_hd:
        return 1.0
    return (ratio - lam_hd) / (lam_md - lam_hd)


def beam_theta_y(mce: float, length: float, e: float, inertia: float) -> float:
    """Eq. C2-2 with η = 0: ``MCE LCL / 6EI``."""
    return mce * length / (6.0 * e * inertia)


def beam_limits(theta_y: float, elements: list[tuple[float, float, float]]) -> HingeLimits:
    """Table C2.2; ``elements`` = ``(λ, λhd, λmd)`` of each compression element.

    Each element interpolates between line 1 and line 2 on its own; the
    element with the lowest CP rotation governs.
    """
    ty = theta_y
    best: HingeLimits | None = None
    for ratio, hd, md in elements or [(0.0, 1.0, 2.0)]:
        t = interpolation(ratio, hd, md)
        a = ((1.0 - t) * 9.0 + t * 4.0) * ty
        b = ((1.0 - t) * 11.0 + t * 6.0) * ty
        c = (1.0 - t) * 0.6 + t * 0.2
        io = ((1.0 - t) * 0.25 * 9.0 + t * 0.25 * 4.0) * ty
        ls = ((1.0 - t) * 9.0 + t * 0.75 * 4.0) * ty
        cp = ((1.0 - t) * 11.0 + t * 4.0) * ty
        found = HingeLimits(ty, a, b, c, io, ls, cp, _line("C2.2", t))
        if best is None or found.cp < best.cp:
            best = found
    assert best is not None
    return best


def _line(table: str, t: float) -> str:
    if t <= 0.0:
        return f"{table} line 1"
    if t >= 1.0:
        return f"{table} line 2"
    return f"{table} line 3 (interpolated)"


def expected_column_moment(mpe: float, pg_ratio: float, kappa: float = 1.0) -> float:
    """``MCE`` of Eq. C3-5 / C3-6 for the axial ratio ``PUF / Pye`` (compression)."""
    p = abs(pg_ratio)
    if p < 0.2 * kappa:
        return (1.0 - p / 2.0) * mpe
    return max(0.0, 9.0 / 8.0 * (1.0 - p)) * mpe


def column_theta_y(
    mce: float, length: float, e: float, inertia: float, tau_b: float = 1.0
) -> float:
    """Eq. C3-15 with η = 0: ``MCE LCL / 6 τb E I``."""
    return mce * length / (6.0 * tau_b * e * inertia)


def _column_line_1(h_tw: float, l_ry: float, p: float) -> tuple[float, float]:
    a = min(5.5 * h_tw**-0.95 * l_ry**-0.5 * (1.0 - p) ** 2.4, 0.07)
    b = min(20.0 * h_tw**-0.9 * l_ry**-0.5 * (1.0 - p) ** 3.4, 0.07)
    return a, b


def _column_line_2(h_tw: float, l_ry: float, bf_2tf: float, p: float) -> tuple[float, float]:
    a = 1.2 * (1.0 - p) ** 1.2 / (1.4 * l_ry + 0.1 * h_tw + 0.9 * bf_2tf) - 0.0023
    b = 2.5 * (1.0 - p) ** 1.8 / (0.1 * l_ry + 0.2 * h_tw + 2.7 * bf_2tf) - 0.0097
    return max(a, 0.0), max(b, 0.0)


def column_limits(
    *,
    theta_y: float,
    h_tw: float,
    bf_2tf: float,
    l_ry: float,
    pg_ratio: float,
    elements: list[tuple[float, float, float]],
) -> HingeLimits:
    """Table C3.6 for a wide-flange column; ``pg_ratio`` is ``PG / Pye``, compression positive."""
    if pg_ratio < 0.0:
        p = -pg_ratio
        if p < 0.2:
            a, b = 9.0 * theta_y, 11.0 * theta_y
            return HingeLimits(theta_y, a, b, 0.6, theta_y, a, b, "C3.6 tension line 1")
        factor = max(1.0 - 5.0 / 3.0 * p, 0.0)
        a, b = 13.5 * factor * theta_y, 16.5 * factor * theta_y
        c = max(0.6 * factor + 0.2, 0.2)
        return HingeLimits(theta_y, a, b, c, 0.25 * theta_y, a, b, "C3.6 tension line 2")
    p = pg_ratio
    if p > 0.6:
        return HingeLimits(theta_y, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, "C3.6 (PG/Pye > 0.6)", True)
    a1, b1 = _column_line_1(h_tw, l_ry, p)
    a2, b2 = _column_line_2(h_tw, l_ry, bf_2tf, p)
    best: HingeLimits | None = None
    for ratio, hd, md in elements or [(0.0, 1.0, 2.0)]:
        t = interpolation(ratio, hd, md)
        a = a1 + (a2 - a1) * t
        b = b1 + (b2 - b1) * t
        c = (0.4 - 0.4 * p) + ((0.5 - 0.5 * p) - (0.4 - 0.4 * p)) * t
        found = HingeLimits(
            theta_y,
            a,
            b,
            c,
            0.5 * a,
            0.75 * b,
            b,
            _line("C3.6", t),
            elastic=a <= 0.0,
        )
        if best is None or found.cp < best.cp:
            best = found
    assert best is not None
    return best


def section_elements(
    shape: object, *, role: str, e: float, fye: float, pg_ratio: float
) -> list[tuple[float, float, float]]:
    """``(λ, λhd, λmd)`` of each element of ``shape``: AISC 341-22 Table D1.1b
    for a moment-frame beam or column, with ``Ry Fy`` replaced by ``Fye`` and
    ``Ca`` by ``PG / Pye`` (``pg_ratio``, compression positive)."""
    ca = max(pg_ratio, 0.0)
    member_role: Role = "column" if role == "column" else "beam"
    high = member_limits(shape, role=member_role, system="SMF", e=e, ry=1.0, fy=fye, ca_value=ca)
    moderate = member_limits(
        shape, role=member_role, system="IMF", e=e, ry=1.0, fy=fye, ca_value=ca
    )
    return [(h.ratio, h.limit, m.limit) for h, m in zip(high, moderate, strict=True)]


def plastic_rotation(end_rotation: float, moment: float, mce: float, theta_y: float) -> float:
    """The plastic chord rotation at a member end: total less the elastic ``θy |M| / MCE``.

    ``end_rotation`` is the end's rotation relative to the chord. The elastic
    part is that of a member bent in double curvature (the assumption of
    Eq. C2-2 and C3-15), capped at θy.
    """
    if mce <= 0.0:
        return abs(end_rotation)
    elastic = theta_y * min(abs(moment) / mce, 1.0)
    return max(abs(end_rotation) - elastic, 0.0)


__all__ = [
    "LEVELS",
    "HingeLimits",
    "beam_limits",
    "beam_theta_y",
    "column_limits",
    "column_theta_y",
    "expected_column_moment",
    "interpolation",
    "plastic_rotation",
    "section_elements",
]
