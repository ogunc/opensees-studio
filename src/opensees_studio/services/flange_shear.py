"""The shear across a wall with flanges, which its flanges carry (ACI 318-19 11.5.4, 18.10.4).

A rectangular wall has no check here: its shear out of the plane is that of a slab.
No Qt, no OpenSees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from opensees_studio.core.design import aci318_walls as walls
from opensees_studio.core.design.aci318 import Check
from opensees_studio.services.wall_members import Actions, WallMember
from opensees_studio.services.wall_results import WallResult

#: φ of a wall governed by shear (21.2.4.1), and of an ordinary one.
_PHI_SQUAT, _PHI = 0.60, 0.75


@dataclass
class AcrossShear:
    """The largest V3 of one member over the strength of its flanges."""

    member: WallMember
    rho_t: float
    """Horizontal steel ratio of the web; the flanges have the same bars."""
    hw: float
    fc: float
    fyt: float
    lam: float
    mpa: float
    worst: float = field(default=0.0, init=False)

    def _strength(self, *, special: bool) -> float:
        shape = self.member.shape
        if shape is None or not shape.flanges:
            return math.inf
        longest = max(shape.flanges, key=lambda leg: leg.length)
        thickest = max(leg.thickness for leg in shape.flanges)
        hw_lw = self.hw / longest.length
        vn = walls.shear_strength(
            acv=shape.flange_area,
            fc=self.fc,
            rho_t=self.rho_t * self.member.spec.thickness / thickest,
            fyt=self.fyt,
            hw_lw=hw_lw,
            lam=self.lam,
            mpa=self.mpa,
        )
        # Without the moment strength about this axis alone, the lower φ where squat.
        return (_PHI_SQUAT if special and hw_lw < 2.0 else _PHI) * vn

    def add(self, at: Actions, amplification: walls.Amplification | None = None) -> None:
        """Take the shear of ``at``; ``amplification`` in a load set with an earthquake."""
        if self.member.shape is None:
            return
        ve = abs(at.v_across)
        if amplification is not None:
            ve = amplification.design_shear(at.v_across, at.v_across_earthquake)
        strength = self._strength(special=amplification is not None)
        self.worst = max(self.worst, ve / strength if strength > 0.0 else math.inf)

    def report(self, result: WallResult, label: str, clause: str) -> None:
        if self.member.shape is not None and self.member.shape.flanges:
            result.checks.append(
                Check(f"Shear of the flanges, {label}", self.worst, clause, "V3 / φVn")
            )


__all__ = ["AcrossShear"]
