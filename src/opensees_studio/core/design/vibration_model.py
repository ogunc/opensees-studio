"""What a project saves about its floor bays checked for walking (AISC DG11 Chapter 4).

``CompositeSettings.floor_bays`` lists them; a bay names the slab
(``CompositeDeck``) it carries, its beams (an AISC shape or an open-web joist
given by its properties) and its girders (an AISC shape, or none when the beams
sit on walls). Lengths, forces and loads per area are in the project's units; a
``None`` takes the Design Guide's recommendation for the occupancy (Tables 3-1
and 4-1, 4 psf of superimposed dead load).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat

from opensees_studio.core._base import omit_when_default

Occupancy = Literal["paper_office", "electronic_office", "residence", "assembly", "mall"]


class FloorBay(BaseModel):
    """One bay of a floor: slab, beams or joists, girders, occupancy and damping."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default(
        "ribs_along_beams",
        "beam_kind",
        "beam_shape",
        "joist_area",
        "joist_i_chords",
        "joist_depth",
        "joist_yc",
        "joist_weight",
        "joist_round_rod",
        "girder_shape",
        "girder_span",
        "girder_on_seats",
        "seat_height",
        "occupancy",
        "live",
        "superimposed",
        "damping",
        "beam_edge",
        "girder_edge",
        "beam_factor",
        "girder_factor",
        "girder_midspan_load",
    )

    name: str = Field(..., min_length=1)
    deck: str = Field(..., min_length=1, description="Name of the CompositeDeck it carries.")
    ribs_along_beams: bool = Field(
        default=False, description="The deck ribs run along the beams (and across the girders)."
    )
    beam_kind: Literal["rolled", "joist"] = "rolled"
    beam_shape: str = Field(default="", description="AISC shape of a rolled beam.")
    beam_span: PositiveFloat
    beam_spacing: PositiveFloat
    joist_area: float = Field(default=0.0, ge=0.0, description="Area of the chords.")
    joist_i_chords: float = Field(default=0.0, ge=0.0, description="Ichords of the chord areas.")
    joist_depth: float = Field(default=0.0, ge=0.0, description="Nominal depth D.")
    joist_yc: float = Field(
        default=0.0, ge=0.0, description="Chord centroid to the top of the joist."
    )
    joist_weight: float = Field(default=0.0, ge=0.0, description="Self weight per length.")
    joist_round_rod: bool = Field(default=False, description="Round rod web (Eq. 3-9b).")
    girder_shape: str = Field(default="", description="AISC shape; empty: beams on walls.")
    girder_span: float = Field(default=0.0, ge=0.0)
    girder_on_seats: bool = Field(
        default=False, description="Joists on seats on the girder (Cg 1.6, Eq. 3-11)."
    )
    seat_height: float = Field(default=0.0, ge=0.0, description="Joist seat, steel to deck.")
    occupancy: Occupancy = "paper_office"
    live: float | None = Field(default=None, ge=0.0, description="None = Table 3-1.")
    superimposed: float | None = Field(default=None, ge=0.0, description="None = 4 psf.")
    damping: PositiveFloat = Field(default=0.03, le=0.2, description="Table 4-2, summed.")
    floor_width: PositiveFloat
    floor_length: PositiveFloat
    beam_edge: bool = Field(default=False, description="Beams along a free edge (Cj = 1.0).")
    girder_edge: bool = Field(default=False, description="Edge girder: Bg = 2/3 Lj.")
    beam_factor: float = Field(
        default=1.0, ge=1.0, le=1.5, description="Continuity: 1.5 shear-connected, 1.3 chords."
    )
    girder_factor: float = Field(default=1.0, ge=1.0, le=1.5)
    girder_midspan_load: bool = Field(
        default=False, description="The girder carries one beam at mid-span (Δg × 4/π)."
    )


__all__ = ["FloorBay", "Occupancy"]
