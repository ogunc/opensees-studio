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


RibbedKind = Literal["one_way", "waffle", "joist_block"]


class RibbedSlab(BaseModel):
    """What a shell section stands for when it is a ribbed slab (Define → Ribbed Slab Wizard).

    The ribs ``1`` run along the shells' local axis ``ribs_along``; a waffle slab
    has the ribs ``2`` across them. Lengths in project units.
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    section_id: PositiveInt
    name: str = ""
    kind: RibbedKind = "one_way"
    topping: PositiveFloat
    rib_depth: PositiveFloat
    """Below the topping."""
    rib_width: PositiveFloat
    """At the bottom, the narrowest."""
    rib_width_top: PositiveFloat
    """Under the topping."""
    spacing: PositiveFloat
    """Centre to centre."""
    rib_width_2: PositiveFloat | None = None
    """Of the ribs across, for a waffle slab; None = as the others, like ``spacing_2``."""
    spacing_2: PositiveFloat | None = None
    structural_filler: bool = False
    """Permanent blocks of concrete or clay at least as strong as the joists (9.8.2)."""
    ribs_along: Literal["x", "y"] = "x"

    @property
    def depth(self) -> float:
        """Topping and rib."""
        return self.topping + self.rib_depth

    @property
    def across(self) -> tuple[float, float] | None:
        """``(width at the bottom, spacing)`` of the ribs across; None when there are none."""
        if self.kind != "waffle":
            return None
        return self.rib_width_2 or self.rib_width, self.spacing_2 or self.spacing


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


__all__ = ["RibbedKind", "RibbedSlab", "SlabColumnSpec", "SlabDesign", "SlabStripSpec"]
