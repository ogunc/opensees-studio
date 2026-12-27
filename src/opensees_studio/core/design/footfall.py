"""Walking vibration of linear stairs: AISC Design Guide 11, 2nd edition, Section 4.3.

Read from the Design Guide (Sections 2.3 and 4.3, Table 4-5, Example 4.6):

* Eq. 4-7, natural frequency of a stair idealised as a simply supported beam
  along its diagonal: ``fn = (π/2) √(g Es It / (Ws Ls³))``, with ``Es It`` the
  stringers' vertical (or, for the lateral mode, lateral) flexural stiffness,
  ``Ws`` the weight of the stair and ``Ls`` the diagonal between supports.
* Recommended: vertical ``fn`` above 5 Hz, lateral above 2.5 Hz.
* Eq. 4-8, peak acceleration ratio of an individual descending:
  ``ap/g = 0.62 e^(-γ fn) R Q cos²θ / (β Ws) φW φR (1 - e^(-100 β))``,
  ``Q`` = 168 lb, ``θ`` the inclination between the supports, ``φ`` the half
  sine mode shape at the walker and at the observer (Eqs. 4-9, 4-10; 1.0 is
  conservative).
* Table 4-5: normal descents (step frequency ≤ 2.5 Hz) R = 0.7, γ = 0.29,
  limit 1.7 %g; rapid descents (2.5 to 4 Hz) γ = 0.19, R = 0.5 if fn ≤ 8 Hz
  and 0.7 above, limit 3.0 %g (not perceptible) or 4.5 %g (perceptible); a
  rapidly descending group is three times a rapid individual, limit 4.5 %g.
* Damping: 0.01 for a bare stair (treads isolated from each other, guardrails
  without frictional interfaces); 0.03 to 0.04 with a drywall soffit and
  frictional treads, risers and guardrails.

Pure functions in consistent units (a force, a length, seconds). No Qt, no
OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

#: DG11 Table 4-5: vertical natural frequency and lateral natural frequency limits, Hz.
MIN_VERTICAL_HZ = 5.0
MIN_LATERAL_HZ = 2.5

#: DG11 Table 4-5 tolerance limits, fraction of g.
NORMAL_LIMIT = 0.017
RAPID_LIMIT = 0.030
RAPID_PERCEPTIBLE_LIMIT = 0.045
GROUP_LIMIT = 0.045

#: The walker's bodyweight of Eq. 4-8, 168 lb, in kN.
WALKER_KN = 168 * 4.4482216152605e-3

#: DG11 4.3: damping of a bare stair, and of one with soffit and frictional interfaces.
BARE_STAIR_DAMPING = 0.01


def stair_frequency(stiffness: float, weight: float, length: float, g: float) -> float:
    """Eq. 4-7: ``(π/2) √(g EI / (Ws Ls³))`` in Hz, every input in consistent units."""
    if not (stiffness > 0.0 and weight > 0.0 and length > 0.0 and g > 0.0):
        raise ValueError("A stair frequency needs a positive stiffness, weight and length.")
    return math.pi / 2.0 * math.sqrt(g * stiffness / (weight * length**3))


def descent_acceleration(
    fn: float,
    weight: float,
    inclination: float,
    damping: float,
    *,
    walker: float,
    rapid: bool = False,
    phi_w: float = 1.0,
    phi_r: float = 1.0,
) -> float:
    """Eq. 4-8: peak acceleration of one person descending, a fraction of g.

    ``inclination`` in radians; ``walker`` the bodyweight in the force unit of
    ``weight``. R and γ follow Table 4-5 for a normal or a rapid descent.
    """
    if not (damping > 0.0 and weight > 0.0):
        raise ValueError("The damping and the weight of the stair must be positive.")
    gamma = 0.19 if rapid else 0.29
    r = 0.7 if not rapid or fn > 8.0 else 0.5
    return (
        0.62
        * math.exp(-gamma * fn)
        * r
        * walker
        * math.cos(inclination) ** 2
        / (damping * weight)
        * phi_w
        * phi_r
        * (1.0 - math.exp(-100.0 * damping))
    )


@dataclass(frozen=True)
class StairVibration:
    """The DG11 checks of one linear flight."""

    vertical_hz: float
    lateral_hz: float
    normal: float
    rapid: float
    group: float

    def failures(self) -> list[str]:
        """What does not meet Table 4-5 and Section 4.3 (the rapid individual against 3 %g)."""
        out: list[str] = []
        if self.vertical_hz < MIN_VERTICAL_HZ:
            out.append("vertical frequency below 5 Hz")
        if self.lateral_hz < MIN_LATERAL_HZ:
            out.append("lateral frequency below 2.5 Hz")
        if self.normal > NORMAL_LIMIT:
            out.append("normal descent above 1.7 %g")
        if self.rapid > RAPID_LIMIT:
            out.append("rapid descent above 3 %g")
        return out


def stair_vibration(
    *,
    vertical_stiffness: float,
    lateral_stiffness: float,
    weight: float,
    length: float,
    inclination: float,
    damping: float,
    g: float,
    walker: float,
) -> StairVibration:
    """Section 4.3 for a linear flight, walker and observer at midspan (φ = 1)."""
    fv = stair_frequency(vertical_stiffness, weight, length, g)
    fl = stair_frequency(lateral_stiffness, weight, length, g)
    normal = descent_acceleration(fv, weight, inclination, damping, walker=walker)
    rapid = descent_acceleration(fv, weight, inclination, damping, walker=walker, rapid=True)
    return StairVibration(fv, fl, normal, rapid, 3.0 * rapid)


__all__ = [
    "BARE_STAIR_DAMPING",
    "GROUP_LIMIT",
    "MIN_LATERAL_HZ",
    "MIN_VERTICAL_HZ",
    "NORMAL_LIMIT",
    "RAPID_LIMIT",
    "RAPID_PERCEPTIBLE_LIMIT",
    "WALKER_KN",
    "StairVibration",
    "descent_acceleration",
    "stair_frequency",
    "stair_vibration",
]
