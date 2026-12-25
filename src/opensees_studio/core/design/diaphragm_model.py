"""What a project saves about its steel deck diaphragms (Design → Deck Diaphragms).

``DesignSettings.diaphragms`` is ``None`` until the user opens the dialog, so a
project that never used it saves byte-identical. Lengths are in the project's
units, stresses too, except where a field says otherwise.

A diaphragm (``DeckDiaphragm``) is the floor of one storey of the model, loaded
along X or Y, spanning as a simple beam between two lines of resistance (the
vertical frames): what the model cannot tell is that span, the depth across the
load, the length of the collector that drags the diaphragm shear into a frame,
and the deck and its fasteners. The storey force and weight come from the
model (the equivalent lateral force case along that direction and the mass of
the level).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, PositiveFloat, PositiveInt

from opensees_studio.core._base import omit_when_default

Gauge = Literal["22", "20", "18", "16"]
PatternName = Literal["36/9", "36/7", "36/5", "36/4"]
SupportFastener = Literal["weld_5/8", "weld_3/4", "screw_#12", "screw_#14"]
SidelapFastener = Literal["weld_5/8", "screw_#10", "screw_#12", "button_punch", "none"]


class DeckDiaphragm(BaseModel):
    """One floor diaphragm along one direction and its deck."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default(
        "name",
        "collector",
        "profile",
        "gauge",
        "spans",
        "end_pattern",
        "interior_pattern",
        "support",
        "sidelap",
        "sidelaps_per_span",
        "edge_per_span",
        "fu",
    )

    storey_id: PositiveInt
    direction: Literal["X", "Y"] = "X"
    name: str = ""
    span: PositiveFloat = Field(description="Span L between the two lines of resistance.")
    depth: PositiveFloat = Field(description="Depth D of the diaphragm across the load.")
    collector: NonNegativeFloat = Field(
        default=0.0,
        description=(
            "Length of diaphragm edge whose shear a collector drags into the frame "
            "(ASCE 7 12.10.2.1); 0 = no collector."
        ),
    )
    profile: Literal["WR"] = "WR"
    gauge: Gauge = "20"
    deck_span: PositiveFloat = Field(description="Span Lv of the deck between its supports.")
    spans: PositiveInt = Field(default=3, description="Spans of one deck sheet.")
    end_pattern: PatternName = "36/7"
    interior_pattern: PatternName = "36/4"
    support: SupportFastener = "weld_5/8"
    sidelap: SidelapFastener = "screw_#10"
    sidelaps_per_span: NonNegativeFloat = Field(
        default=4.0, description="Sidelap connectors per deck span, between the supports."
    )
    edge_per_span: NonNegativeFloat | None = Field(
        default=None,
        description="Edge connectors to the perimeter member per deck span; None = as sidelaps.",
    )
    fu: PositiveFloat | None = Field(
        default=None, description="Tensile strength of the deck steel; None = 45 ksi."
    )


class DiaphragmSettings(BaseModel):
    """The deck diaphragms of a project and the seismic data of their forces."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default("ie", "case_x", "case_y")

    diaphragms: list[DeckDiaphragm] = Field(default_factory=list)
    ie: PositiveFloat = Field(default=1.0, description="Importance factor Ie.")
    case_x: str = Field(default="", description="ELF case along X; '' = find (EQ X).")
    case_y: str = Field(default="", description="ELF case along Y; '' = find (EQ Y).")


__all__ = ["DeckDiaphragm", "DiaphragmSettings"]
