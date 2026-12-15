"""What Design → Slabs stores: the strips, the columns and the materials of a slab.

Lengths, forces and stresses are in the project's units (the service converts
them to N and mm for :mod:`.slab` and :mod:`.two_way_shear`).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

from opensees_studio.core.design.settings_base import DesignLoadSet


class SlabStripSpec(BaseModel):
    """A design strip: a band of the slab along an axis, in plan."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    name: str = ""
    start: tuple[float, float]
    end: tuple[float, float]
    width_left: float = Field(..., ge=0.0)
    width_right: float = Field(..., ge=0.0)
    kind: Literal["column", "middle"] = "column"


class SlabColumnSpec(BaseModel):
    """A column under the slab whose two-way shear is checked."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    node_id: PositiveInt
    c_x: PositiveFloat
    """Side of the column along global X."""
    c_y: PositiveFloat
    position: Literal["interior", "edge_x", "edge_y", "corner"] = "interior"
    """``edge_x``: the free edge runs across X (the X moment bends towards it)."""


class SlabDesign(BaseModel):
    """One slab: its level, section, strips and columns."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    name: str = "Slab"
    elevation: float
    thickness: PositiveFloat
    cover: PositiveFloat
    """To the centre of the outer layer of bars."""
    bar_diameter: PositiveFloat
    fc: PositiveFloat
    fy: PositiveFloat
    lam: float = Field(default=1.0, gt=0.0, le=1.0)
    strips: list[SlabStripSpec] = Field(default_factory=list)
    columns: list[SlabColumnSpec] = Field(default_factory=list)
    strength_sets: list[DesignLoadSet] = Field(
        default_factory=list, description="Strength loads; empty = the steel check's."
    )
    service_set: DesignLoadSet | None = Field(
        default=None, description="Full service load (D + L) for the deflection."
    )
    sustained_set: DesignLoadSet | None = Field(
        default=None, description="Sustained service load (D + sustained L)."
    )
    deflection_limit: Literal["sensitive", "insensitive", "floor_live", "roof_live"] = "sensitive"
    stations: int = Field(default=21, ge=3, le=201)


__all__ = ["SlabColumnSpec", "SlabDesign", "SlabStripSpec"]
