"""AISC 341-22 Section F4: strength and deformation of buckling-restrained braces.

* **Available strength** (F4.5b.2): the core yields in tension and compression,
  ``Pysc = Fysc Asc`` (F4-1) with φ = 0.90 (LRFD) or Ω = 1.67 (ASD), against
  the brace force of the strength load combinations.
* **Adjusted strengths** (F4.2a): ``ω Ry Pysc`` in tension and ``β ω Ry Pysc``
  in compression. They are the forces the brace connections and the members
  around the brace are designed for (F4.3, F4.6c); ``Ry Fysc`` is the
  expected yield stress (the upper bound of the range, or the coupon value).
* **Expected deformation** (F4.2): the brace deformation at the larger of a
  storey drift of 2 % and twice the design earthquake drift. With a linear
  analysis at the design earthquake (ρ = 1) the inelastic brace deformation is
  ``Δbm = Cd Δb / Ie`` (ASCE 7 12.8.6) and the core strain at twice it is
  ``ε = 2 Δbm / Lysc``. When twice the design drift is under the 2 %, the strain
  is scaled up by ``2 % / (2 Cd δxe / (Ie h))``. ω and β must come from tests at
  a strain at least as large (F4.2b).

This is the method of the SEAOC 2012 IBC Structural/Seismic Design Manual,
Vol. 4, Example 3 (Tables 3-13 and 3-14). No Qt, no OpenSees.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Method = Literal["LRFD", "ASD"]

#: F4.5b.2: resistance factor and safety factor of core yielding.
PHI = 0.90
OMEGA_ASD = 1.67
#: F4.4c: above this β the braces of a line must share the force 30 % to 70 %.
BETA_DISTRIBUTION_LIMIT = 1.3


def yield_strength(asc: float, fysc: float) -> float:
    """F4-1: axial yield strength of the core, ``Pysc = Fysc Asc``."""
    if asc <= 0.0 or fysc <= 0.0:
        raise ValueError("Asc and Fysc must be positive.")
    return fysc * asc


def available_strength(pysc: float, method: Method = "LRFD") -> float:
    """F4.5b.2: ``φ Pysc`` (LRFD) or ``Pysc / Ω`` (ASD), tension and compression alike."""
    if method == "LRFD":
        return PHI * pysc
    if method == "ASD":
        return pysc / OMEGA_ASD
    raise ValueError(f"Unknown design method {method!r}: use 'LRFD' or 'ASD'.")


def adjusted_strengths(
    asc: float, expected_fy: float, omega: float, beta: float
) -> tuple[float, float]:
    """F4.2a: ``(ω Ry Pysc, β ω Ry Pysc)``, tension and compression.

    ``expected_fy`` is ``Ry Fysc``. β below 1.0 is refused (F4.2b: never less).
    """
    if omega < 1.0:
        raise ValueError("ω is the ratio of the maximum tension to the yield force: at least 1.")
    if beta < 1.0:
        raise ValueError("β shall not be taken as less than 1.0 (AISC 341-22 F4.2b).")
    tension = omega * yield_strength(asc, expected_fy)
    return tension, beta * tension


@dataclass(frozen=True)
class CoreDeformation:
    """F4.2: the expected deformation of a brace and the core strain it means."""

    delta_b: float
    """Elastic brace deformation under the design earthquake (the analysis)."""
    drift_ratio: float
    """Twice the design storey drift over the storey height, ``2 Cd δxe / (Ie h)``."""
    scale: float
    """Factor that brings ``drift_ratio`` up to the minimum drift, at least 1."""
    two_delta_bm: float
    """Expected deformation, ``2 Δbm`` times ``scale``: the test's largest cycle."""
    strain: float
    """Core strain at the expected deformation, ``2 Δbm scale / Lysc``."""


def core_deformation(
    delta_b: float,
    storey_drift: float,
    height: float,
    lysc: float,
    *,
    cd: float,
    ie: float = 1.0,
    min_drift: float = 0.02,
) -> CoreDeformation:
    """The expected deformation and core strain of a brace (F4.2, SEAOC Vol. 4 Ex. 3).

    ``delta_b`` and ``storey_drift`` are the elastic brace deformation and storey
    drift under the design earthquake, ``height`` the storey height spanned by
    the brace and ``lysc`` its yielding length.
    """
    if lysc <= 0.0 or height <= 0.0 or cd <= 0.0 or ie <= 0.0:
        raise ValueError("Lysc, the storey height, Cd and Ie must be positive.")
    delta_b = abs(delta_b)
    drift_ratio = 2.0 * cd * abs(storey_drift) / (ie * height)
    scale = max(1.0, min_drift / drift_ratio) if drift_ratio > 0.0 else 1.0
    two_delta_bm = 2.0 * cd * delta_b / ie * scale
    return CoreDeformation(
        delta_b=delta_b,
        drift_ratio=drift_ratio,
        scale=scale,
        two_delta_bm=two_delta_bm,
        strain=two_delta_bm / lysc,
    )


__all__ = [
    "BETA_DISTRIBUTION_LIMIT",
    "OMEGA_ASD",
    "PHI",
    "CoreDeformation",
    "adjusted_strengths",
    "available_strength",
    "core_deformation",
    "yield_strength",
]
