"""The double angles a project defines (Design → Double Angles).

A pair of equal AISC angles, back to back, with a gap ``s`` between them (the
gusset plate's thickness; 0 = in contact) and stitch connectors every ``a``.
Kept apart from :mod:`core.design.double_angle`, which turns one into the shape
the member check uses: ``core.design.settings`` imports this model and
``Project`` imports the settings, so it must not pull the checks back in.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, PositiveFloat

#: Which legs of an unequal-leg angle stand back to back (AISC's LLBB and SLBB).
BackToBack = Literal["long", "short"]

#: How the stitch connectors join the two angles (AISC 360 E6.1).
Connectors = Literal["welded", "snug"]


class DoubleAngle(BaseModel):
    """Two angles back to back, in project units."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    name: str = Field(min_length=1, description="The name sections and members refer to.")
    angle: str = Field(min_length=1, description="The AISC v16 angle each side is (L4X4X3/8).")
    gap: NonNegativeFloat = Field(
        default=0.0, description="Clear spacing s between the backs of the angles; 0 = in contact."
    )
    legs: BackToBack = Field(
        default="long", description="The legs back to back when they are unequal (LLBB, SLBB)."
    )
    connectors: Connectors = Field(
        default="welded",
        description="Welded or pretensioned-bolt stitches (E6-2), or snug-tight bolts (E6-1).",
    )
    connector_spacing: PositiveFloat | None = Field(
        default=None,
        description="Distance a between the stitch connectors; None = not given (E6 not applied).",
    )


__all__ = ["BackToBack", "Connectors", "DoubleAngle"]
