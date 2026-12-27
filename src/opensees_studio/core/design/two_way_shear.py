"""Two-way (punching) shear of a slab or footing at a column: ACI 318-19 22.6 and 8.4.4.2.

Everything works in **N, mm, MPa**. The critical section is at ``d/2`` from
the column faces (22.6.4.1); a column at a free edge or corner loses the side
or sides beyond the slab's edge (the section runs to the edge, R22.6.4.1).

**Geometry** (:func:`critical_section`). ``c1`` is the column's side along the
direction the moment acts in (the span), ``c2`` the one across. With ``b1``
the side of the section along the span and ``b2`` across:

* interior: ``b1 = c1 + d``, ``b2 = c2 + d``, four sides;
* edge (the free edge across the span, the moment bending towards it):
  ``b1 = c1 + d/2``, ``b2 = c2 + d``, three sides;
* edge (the free edge along the span): ``b1 = c1 + d``, ``b2 = c2 + d/2``,
  three sides;
* corner: ``b1 = c1 + d/2``, ``b2 = c2 + d/2``, two sides.

``cAB`` is the distance from the section's centroid to the face where the
stress is largest, and ``Jc`` the "polar moment" of R8.4.4.2.3: per side
parallel to the span ``b1 d³/12 + d b1³/12 + b1 d (b1/2 - c)²``, per side
across it ``b2 d c²``, with ``c`` measured from the centroid. For an interior
column that is ``d b1³/6 + b1 d³/6 + d b2 b1²/2``.

**Stresses.** ``γf = 1 / (1 + (2/3) √(b1/b2))`` (8.4.2.2.2), ``γv = 1 - γf``
(8.4.4.2.2) and ``vu = Vu / (b0 d) + γv Msc cAB / Jc`` (8.4.4.2.3).
``vc`` is the least of ``0.33``, ``0.17 (1 + 2/β)`` and ``0.083 (2 + αs d/b0)``
times ``λs λ √f'c`` (Table 22.6.5.2), with ``αs`` 40, 30 or 20 for an interior,
edge or corner column, ``λs = √(2 / (1 + 0.004 d)) ≤ 1`` (22.5.5.1.3) and
``√f'c ≤ 8.3 MPa`` (22.5.3.1). The footings of :mod:`.footing` use the same
functions, so a slab and a footing of the same geometry give the same strength.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

PHI_SHEAR = 0.75
"""ACI 318-19 Table 21.2.1 (shear)."""

Position = Literal["interior", "edge", "edge_parallel", "corner"]
"""Where the column stands: ``edge`` has the free edge across the span (the
moment bends towards it), ``edge_parallel`` along the span."""

ALPHA_S: dict[str, float] = {"interior": 40.0, "edge": 30.0, "edge_parallel": 30.0, "corner": 20.0}


def size_effect(d: float) -> float:
    """``λs`` of ACI 318-19 22.5.5.1.3 (d in mm)."""
    return min(1.0, math.sqrt(2.0 / (1.0 + 0.004 * d)))


def sqrt_fc(fc: float) -> float:
    """``√f'c`` in MPa, at most 8.3 MPa (22.5.3.1)."""
    return math.sqrt(min(fc, 69.0))


def punching_vc(
    fc: float,
    d: float,
    b0: float,
    beta: float,
    alpha_s: float,
    lam: float = 1.0,
    lam_s: float | None = None,
) -> float:
    """``vc`` of Table 22.6.5.2, MPa (no shear reinforcement); ``lam_s`` None = ``λs`` of ``d``."""
    vc = min(0.33, 0.17 * (1.0 + 2.0 / beta), 0.083 * (2.0 + alpha_s * d / b0))
    return vc * (size_effect(d) if lam_s is None else lam_s) * lam * sqrt_fc(fc)


def gamma_v(b1: float, b2: float) -> float:
    """``γv = 1 - 1 / (1 + (2/3) √(b1/b2))``, 8.4.2.2.2 and 8.4.4.2.2."""
    return 1.0 - 1.0 / (1.0 + 2.0 / 3.0 * math.sqrt(b1 / b2))


@dataclass(frozen=True)
class CriticalSection:
    """The section at ``d/2`` and what eccentric shear needs of it."""

    position: str
    d: float
    b1: float
    """Side along the span (the direction of the moment), mm."""
    b2: float
    """Side across the span, mm."""
    b0: float
    """Perimeter, mm."""
    c_ab: float
    """Centroid to the face of largest stress, mm."""
    jc: float
    """Polar moment of R8.4.4.2.3, mm⁴."""
    gamma_v: float
    alpha_s: float


def critical_section(c1: float, c2: float, d: float, position: Position) -> CriticalSection:
    """The critical section of a ``c1`` (along the span) by ``c2`` column."""
    if position == "interior":
        b1, b2 = c1 + d, c2 + d
        along, across = 2, 2  # sides parallel to the span, sides across it
    elif position == "edge":
        b1, b2 = c1 + d / 2.0, c2 + d
        along, across = 2, 1
    elif position == "edge_parallel":
        b1, b2 = c1 + d, c2 + d / 2.0
        along, across = 1, 2
    elif position == "corner":
        b1, b2 = c1 + d / 2.0, c2 + d / 2.0
        along, across = 1, 1
    else:  # pragma: no cover - Literal
        raise ValueError(f"Unknown column position {position!r}.")
    area = d * (along * b1 + across * b2)
    if across == 2:
        centroid = b1 / 2.0  # symmetric about the column along the span
        far = b1 / 2.0
    else:
        # The one side across the span is the inner face (x = 0); the sides
        # along the span run from it to the free edge (x = b1).
        centroid = along * b1 * d * (b1 / 2.0) / area
        far = centroid
    jc = 0.0
    for _ in range(along):
        jc += b1 * d**3 / 12.0 + d * b1**3 / 12.0 + b1 * d * (b1 / 2.0 - centroid) ** 2
    if across == 2:
        jc += 2.0 * b2 * d * (b1 / 2.0) ** 2
    else:
        jc += b2 * d * centroid**2
    return CriticalSection(
        position=position,
        d=d,
        b1=b1,
        b2=b2,
        b0=along * b1 + across * b2,
        c_ab=far,
        jc=jc,
        gamma_v=gamma_v(b1, b2),
        alpha_s=ALPHA_S[position],
    )


def shear_stress(section: CriticalSection, vu: float, msc: float) -> float:
    """``vu = Vu / (b0 d) + γv |Msc| cAB / Jc`` (8.4.4.2.3), MPa from N and N·mm."""
    return vu / (section.b0 * section.d) + section.gamma_v * abs(msc) * section.c_ab / section.jc


@dataclass(frozen=True)
class PunchingCheck:
    """One column's two-way shear: demand, strength and their ratio."""

    section: CriticalSection
    vu_force: float
    msc: float
    vu: float
    """Largest shear stress on the section, MPa."""
    phi_vc: float
    """φ vc, MPa."""

    @property
    def ratio(self) -> float:
        return self.vu / self.phi_vc if self.phi_vc > 0.0 else math.inf


def check_punching(
    c1: float,
    c2: float,
    d: float,
    position: Position,
    *,
    vu: float,
    msc: float,
    fc: float,
    lam: float = 1.0,
) -> PunchingCheck:
    """Two-way shear of a slab without shear reinforcement at one column."""
    section = critical_section(c1, c2, d, position)
    beta = max(c1, c2) / min(c1, c2)
    vc = punching_vc(fc, d, section.b0, beta, section.alpha_s, lam)
    return PunchingCheck(
        section=section,
        vu_force=vu,
        msc=msc,
        vu=shear_stress(section, vu, msc),
        phi_vc=PHI_SHEAR * vc,
    )


__all__ = [
    "ALPHA_S",
    "PHI_SHEAR",
    "CriticalSection",
    "Position",
    "PunchingCheck",
    "check_punching",
    "critical_section",
    "gamma_v",
    "punching_vc",
    "shear_stress",
    "size_effect",
    "sqrt_fc",
]
