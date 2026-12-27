"""What Design → Girder Bridge (AASHTO LRFD) needs of a girder bridge the wizard made.

Define → Create Girder Bridge writes it in the design settings: the girder
lines and their influence line cases, the deck the girders act with, and the
cases of the permanent loads acting on the steel (DC1) and on the long-term
composite section (DC2, DW). Kept apart from the check
(:mod:`core.design.aashto_girder`), as the settings import this model and the
project imports the settings. Lengths and stresses in project units.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, PositiveFloat, PositiveInt


class GirderLine(BaseModel):
    """The modelled girder: its members from the first bearing on (it stands for
    every girder of the cross-section, interior and exterior)."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    elements: list[PositiveInt]
    influence_case: PositiveInt | None = None


class GirderBridgeDesign(BaseModel):
    """The deck, the girders and the permanent load cases of a girder bridge."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    lines: list[GirderLine] = Field(default_factory=list)
    spans: list[PositiveFloat] = Field(default_factory=list)
    girders: PositiveInt
    """Girders in the cross-section."""
    spacing: PositiveFloat
    overhang: NonNegativeFloat
    """Deck edge beyond the centre of an exterior girder."""
    de: float
    """Exterior web to the inside face of the barrier (positive inboard)."""
    slab: PositiveFloat
    """Structural deck thickness (without the integral wearing surface)."""
    haunch: NonNegativeFloat
    """From the top of the steel to the bottom of the deck."""
    fc: PositiveFloat
    modular_ratio: PositiveFloat = 8.0
    rebar_top: NonNegativeFloat = 0.0
    """Longitudinal bars of the top layer, area per width of deck."""
    rebar_top_depth: NonNegativeFloat = 0.0
    """From the top of the structural deck to the centre of the top layer."""
    rebar_bottom: NonNegativeFloat = 0.0
    rebar_bottom_depth: NonNegativeFloat = 0.0
    rebar_fy: PositiveFloat
    bracing: PositiveFloat
    """Spacing of the cross-frames: the unbraced length of the bottom flange."""
    dc1_cases: list[PositiveInt] = Field(default_factory=list)
    dc2_cases: list[PositiveInt] = Field(default_factory=list)
    dw_cases: list[PositiveInt] = Field(default_factory=list)
