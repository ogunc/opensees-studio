"""What Design → Mat Foundations stores: a mat on soil springs, in the project's units.

The service (:mod:`services.mat_design`) converts it to N and mm. The mat is the
horizontal shells at ``elevation``; its soil is their area springs.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

from opensees_studio.core.design.slab_model import SlabStripSpec


class MatColumnSpec(BaseModel):
    """A column or pedestal on the mat whose two-way shear is checked."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    node_id: PositiveInt
    c_x: PositiveFloat
    """Side along global X."""
    c_y: PositiveFloat


class MatDesign(BaseModel):
    """One mat foundation: level, section, soil, strips and columns."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    name: str = "Mat"
    elevation: float
    thickness: PositiveFloat
    cover_bottom: PositiveFloat
    """Clear cover of the bottom bars, against the ground."""
    cover_top: PositiveFloat
    bar_bottom: PositiveFloat
    """Diameter of the bottom bars, both ways."""
    bar_top: PositiveFloat
    fc: PositiveFloat
    fy: PositiveFloat
    lam: float = Field(default=1.0, gt=0.0, le=1.0)
    allowable_pressure: PositiveFloat
    """Gross allowable soil pressure (service)."""
    settlement_limit: float = Field(default=0.0, ge=0.0)
    """Largest settlement allowed (service); 0 = not checked."""
    size_effect: bool = True
    """Keep ``λs`` in the shear strengths (ACI 318-19 13.2.6.2 lets a mat leave it out)."""
    strips: list[SlabStripSpec] = Field(default_factory=list)
    columns: list[MatColumnSpec] = Field(default_factory=list)


__all__ = ["MatColumnSpec", "MatDesign"]
