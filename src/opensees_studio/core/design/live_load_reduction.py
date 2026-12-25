"""The live load reduction factor of one member, by code. Areas in m², pressures in kPa.

* **ASCE 7-22** 4.7.2: ``0.25 + 4.57 / sqrt(KLL AT)`` for ``KLL AT >= 37.16 m²``, at least 0.5
  for a member that supports one floor and 0.4 for two or more. Loads above 4.79 kPa
  (4.7.3) and passenger vehicle garages (4.7.4) only for members of two or more floors and
  by 20 % at most; assembly areas never (4.7.5). Ordinary flat roofs, 4.8.2: ``R1`` with
  the reduced load at least 0.58 kPa.
* **NSCM** 7.1.6: the same expression for ``At > 36 m²``, at least 0.5; not roofs or
  garages. Above 500 kg/m² only columns, at least 0.8.
* **RNC-07** Art. 10, Table 1 notes 1 and 2, for ``A > 36 m²``: residential
  ``100 + 420/√A``, offices ``180 + 420/√A`` kg/m². Any other use, Art. 12, for
  ``A > 14 m²``: 0.86 % per m² of supported area, at most 60 % and at most
  ``R = 23.1 (1 + D/L)``; not assembly. Above 500 kg/m² only columns, by 20 %.
* **EN 1991-1-1** 6.3.1.2(10): ``αA = 5/7 ψ0 + 10/A`` for beams, at least 0.6 in
  categories C and D. The storey factor ``αn`` of columns is not applied: it may not be
  combined with ``ψ0`` (6.2.2, 3.3.2), and a factor per member cannot tell the
  combinations with ``ψ0`` from the others.

No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

MemberKind = Literal["beam", "cantilever", "column"]

KGF_M2 = 9.80665e-3
"""One kgf/m² in kPa."""
ASCE_HEAVY = 4.79
HEAVY_500 = 500.0 * KGF_M2
#: A pressure typed with three figures must not count as over the limit.
_TOL = 1.005

#: Table 1 of RNC-07: the maximum live load the notes reduce, and the note's constant.
_RNC_NOTES = {"residential": (200.0, 100.0), "office": (250.0, 180.0)}


@dataclass(frozen=True)
class Reduction:
    factor: float
    clause: str
    """The clause that gives the factor, or that forbids reducing."""


def element_factor(code: str, kind: MemberKind, overhangs: int = 0, edge_slab: bool = False) -> int:
    """``KLL``: ASCE 7-22 Table 4.7-1, NSCM Tabla 7.1.3.

    ``overhangs`` is the number of plan directions a cantilever leaves the column in;
    ``edge_slab``: the beam is the edge beam of a cantilever slab.
    """
    if kind == "column":
        if overhangs <= 0:
            return 4
        return 3 if overhangs == 1 or code == "NSCM" else 2
    return 1 if kind == "cantilever" or edge_slab else 2


def _asce(occupancy: str, area: float, k: float, floors: int, pressure: float) -> Reduction:
    if occupancy == "roof":
        if pressure > 0.96 * _TOL or pressure <= 0.0:
            return Reduction(1.0, "4.8.2")
        r1 = min(1.0, max(0.6, 1.2 - 0.011 * area))
        return Reduction(min(1.0, max(r1, 0.58 / pressure)), "4.8.2")
    if occupancy == "assembly":
        return Reduction(1.0, "4.7.5")
    influence = k * area
    value = 0.25 + 4.57 / math.sqrt(influence) if influence >= 37.16 else 1.0
    value = min(1.0, max(value, 0.4 if floors >= 2 else 0.5))
    if occupancy == "garage" or pressure > ASCE_HEAVY * _TOL:
        clause = "4.7.4" if occupancy == "garage" else "4.7.3"
        return Reduction(max(0.8, value) if floors >= 2 else 1.0, clause)
    return Reduction(value, "4.7.2")


def _nscm(occupancy: str, kind: str, area: float, k: float, pressure: float) -> Reduction:
    if occupancy in ("roof", "garage"):
        return Reduction(1.0, "7.1.6.1")
    value = 0.25 + 4.57 / math.sqrt(k * area) if area > 36.0 else 1.0
    value = min(1.0, max(0.5, value))
    if pressure > HEAVY_500 * _TOL:
        return Reduction(max(0.8, value) if kind == "column" else 1.0, "7.1.6.2")
    return Reduction(value, "7.1.6.1")


def _rnc(occupancy: str, kind: str, area: float, pressure: float, dead: float) -> Reduction:
    if occupancy in ("assembly", "roof", "garage"):
        return Reduction(1.0, "Art. 12")
    if pressure > HEAVY_500 * _TOL:
        return Reduction(0.8 if kind == "column" else 1.0, "Art. 12 II")
    if occupancy in _RNC_NOTES:
        table, constant = _RNC_NOTES[occupancy]
        load = pressure / KGF_M2
        # A load above the table's (partitions, say) takes the table's proportion.
        base = min(load, table) if load > 0.0 else table
        value = (constant + 420.0 / math.sqrt(area)) / base if area > 36.0 else 1.0
        return Reduction(min(1.0, value), "Art. 10")
    if area <= 14.0:
        return Reduction(1.0, "Art. 12 I")
    ratio = dead / pressure if pressure > 0.0 else 0.0
    percent = min(0.86 * area, 60.0, 23.1 * (1.0 + ratio))
    return Reduction(1.0 - percent / 100.0, "Art. 12 I")


def _en(occupancy: str, kind: str, area: float) -> Reduction:
    if kind == "column":
        return Reduction(1.0, "6.2.2(2)")
    if occupancy in ("garage", "roof"):
        return Reduction(1.0, "6.2.1(4)")
    psi0 = 1.0 if occupancy == "storage" else 0.7
    value = 5.0 / 7.0 * psi0 + 10.0 / area
    if occupancy in ("assembly", "shop"):
        value = max(0.6, value)
    return Reduction(min(1.0, value), "6.3.1.2(10)")


def reduction(
    code: str,
    occupancy: str,
    kind: MemberKind,
    *,
    area: float,
    k: float,
    floors: int = 1,
    pressure: float = 0.0,
    dead: float = 0.0,
) -> Reduction:
    """The factor on the live load of a member that supports ``area`` m² of it.

    ``pressure`` is the unreduced live load and ``dead`` the dead load, both in kPa;
    ``floors`` how many floors the member supports.
    """
    if area <= 0.0:
        return Reduction(1.0, "")
    if code == "NSCM":
        return _nscm(occupancy, kind, area, k, pressure)
    if code == "RNC-07":
        return _rnc(occupancy, kind, area, pressure, dead)
    if code == "EN 1991-1-1":
        return _en(occupancy, kind, area)
    return _asce(occupancy, area, k, floors, pressure)


__all__ = ["KGF_M2", "MemberKind", "Reduction", "element_factor", "reduction"]
